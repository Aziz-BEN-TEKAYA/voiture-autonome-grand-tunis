"""Évaluation de l'objectif ponctualité et du poids du risque λ en entrée (réseau OSM).

Sur les mêmes trajets de test que experiences.comparer (400, graine 1234), chaque trajet reçoit :
  - un profil de risque λ tiré parmi config.PROFILS (0,2 / 0,5 / 1,5 min par point) ;
  - deux heures limites : départ + facteur x temps estimé au départ (Dijkstra sur le trafic actuel), avec un
    facteur tiré dans la plage « souple » (1,0-1,3) et dans la plage « serrée » (0,95-1,10).
Les heures limites sont les mêmes pour toutes les méthodes. Seul l'agent « ponctualité » les voit ; les autres
méthodes roulent une fois et sont jugées sur les deux plages.

Méthodes : Dijkstra recalculé (trafic actuel, prédictions ANN), oracle (futur connu), a priori seul (f = 0 :
Dijkstra sur prédictions ANN + λ x risque de la manoeuvre immédiate), D3QN résiduel actuel (entraîné avec
λ = 0,5, λ du profil dans l'a priori comme dans l'appli), D3QN résiduel avec λ en entrée, D3QN résiduel
ponctualité (3 graines chacun).
Mesures : taux d'arrivée à l'heure, retard moyen, temps moyen, 90e centile du temps, risque, coût du profil
(temps + λ x risque). Tests de Wilcoxon appariés par trajet (moyenne des 3 graines).

Usage : python -m experiences.evaluer_ponctualite [--source osm] [--rapide] [--scenarios normal perturbe] [--n 400]
Sorties : <résultats>/ponctualite/evaluation_detail.csv, evaluation_resume.csv/.md, evaluation_tests.json
"""
import argparse
import json
import time

import numpy as np
import pandas as pd
from scipy import stats

import config
from simulateur.reseau import creer_reseau
from simulateur.env import TrafficEnv
from prediction.ann import PredicteurANN
from agents.commun import executer_episode
from agents.baselines import DijkstraRecalcul, OracleDependantDuTemps
from agents.dqn import AgentDQN
from experiences.comparer import scenarios

REF = "Dijkstra recalcul (trafic actuel)"
APRIORI = "A priori seul (f = 0)"                     # Dijkstra temps + λ x risque de toutes les manoeuvres
APRIORI_MYOPE = "A priori myope (f = 0)"             # λ x risque de la seule manoeuvre immédiate (ancien)
ACTUEL = "D3QN résiduel avec ANN"
LAMBDA = "D3QN résiduel avec ANN (λ en entrée)"
PONCT = "D3QN résiduel avec ANN (ponctualité)"
ORDRE = [REF, "Dijkstra recalcul (prédictions ANN)", APRIORI_MYOPE, APRIORI, ACTUEL, LAMBDA, PONCT, "Oracle (futur connu)"]


def tirages(n, graine=4321):
    """λ et facteurs d'heure limite de chaque trajet (indépendants des méthodes)."""
    rng = np.random.default_rng(graine)
    lambdas = np.array(sorted(config.PROFILS.values()))[rng.integers(len(config.PROFILS), size=n)]
    plages = config.PONCTUALITE["limites_eval"]
    facteurs = {nom: rng.uniform(*plage, size=n) for nom, plage in plages.items()}
    return lambdas, facteurs


def agent_apriori(env, complet=True, nom=APRIORI):
    """D3QN résiduel non entraîné : la dernière couche de f est nulle, donc argmax Q = argmax a priori."""
    return AgentDQN(env.dim_etat_pour(True, True, False), nb_actions=env.nb_actions, utilise_ann=True, double=True,
                    dueling=True, residuel=True, nom=nom, options_env={"entree_lambda": True, "apriori_risque": complet})


def charger_agents(rapide):
    """(politique, graine) des trois familles d'agents, si les modèles existent."""
    graines = config.RAPIDE["graines"] if rapide else config.EVALUATION["graines"]
    P = config.DOSSIER_RESULTATS / "ponctualite" / "modeles"
    suff = "_rapide" if rapide else ""
    out = []
    for g in graines:
        for chemin in (config.DOSSIER_MODELES / f"d3qnr_ann_g{g}.pt", P / f"d3qnr_ann_lambda{suff}_g{g}.pt",
                       P / f"d3qnr_ann_ponct{suff}_g{g}.pt"):
            if chemin.exists():
                out.append((AgentDQN.charger(chemin), g))
            else:
                print("modèle absent :", chemin)
    return out


def evaluer_scenario(env, specs, nom_sc, agents, lambdas, facteurs):
    plages = list(facteurs)
    fixes = [(DijkstraRecalcul("actuel"), None), (DijkstraRecalcul("predit"), None), (OracleDependantDuTemps(), None),
             (agent_apriori(env), None), (agent_apriori(env, False, APRIORI_MYOPE), None)] + [(a, g) for a, g in agents if not a.options_env["ponctualite"]]
    ponct = [(a, g) for a, g in agents if a.options_env["ponctualite"]]
    lignes, t0 = [], time.time()
    for k, (o, d, h, jr) in enumerate(specs):
        lam = float(lambdas[k])

        def ligne(r, pol, g, plage):
            est = r["temps_estime_depart"]
            base = {"scenario": nom_sc, "trajet": k, "methode": pol.nom, "graine": g, "plage": plage,
                    "heure": h, "jour": jr, "lambda": lam, "temps": r["temps"], "arrive": r["arrive"],
                    "risque": r["risque"], "cout_profil": r["temps"] + lam * r["risque"], "temps_estime": est}
            return base

        for pol, g in fixes:   # une seule course, jugée sur toutes les plages d'heures limites
            r = executer_episode(env, pol, o, d, h, jr, poids_risque=lam)
            for plage in plages:
                lim = facteurs[plage][k] * r["temps_estime_depart"]
                l = ligne(r, pol, g, plage)
                l.update(limite=lim, a_l_heure=bool(r["arrive"] and r["temps"] <= lim + 1e-9),
                         retard=max(0.0, r["temps"] - lim) if r["arrive"] else np.nan)
                lignes.append(l)
        for pol, g in ponct:   # l'agent ponctualité voit l'heure limite : une course par plage
            for plage in plages:
                r = executer_episode(env, pol, o, d, h, jr, poids_risque=lam, facteur_limite=float(facteurs[plage][k]))
                l = ligne(r, pol, g, plage)
                l.update(limite=r["heure_limite"], a_l_heure=r["a_l_heure"],
                         retard=r["retard"] if r["arrive"] else np.nan)
                lignes.append(l)
        if (k + 1) % 25 == 0:
            print(f"  [{nom_sc}] {k + 1}/{len(specs)} trajets ({time.time() - t0:.0f} s)", flush=True)
    return lignes


def resumer(df):
    def res(d):
        arr = d[d.arrive]
        return pd.Series({"a_l_heure_%": 100 * d.a_l_heure.mean(), "retard_moyen_min": d.retard.fillna(30).mean(),
                          "temps_moyen": arr.temps.mean(), "temps_p90": arr.temps.quantile(0.9),
                          "risque_moyen": d.risque.mean(), "cout_profil": d.cout_profil.mean(),
                          "taux_arrivee_%": 100 * d.arrive.mean()})
    out = df.groupby(["scenario", "plage", "methode"], sort=False).apply(res, include_groups=False).reset_index()
    out["ordre"] = out.methode.map({m: i for i, m in enumerate(ORDRE)}).fillna(99)
    return out.sort_values(["scenario", "plage", "ordre"]).drop(columns="ordre")


def tester(df):
    """Wilcoxon apparié par trajet (moyenne des graines) : agents contre références."""
    tests = {}
    paires = [(REF, PONCT), ("Dijkstra recalcul (prédictions ANN)", PONCT), (ACTUEL, PONCT), (APRIORI, PONCT),
              ("Oracle (futur connu)", PONCT), (REF, ACTUEL), (REF, LAMBDA), (ACTUEL, LAMBDA), (APRIORI, LAMBDA),
              (APRIORI, ACTUEL), (APRIORI_MYOPE, APRIORI), (APRIORI_MYOPE, ACTUEL), (REF, "Oracle (futur connu)")]
    for (sc, plage), d in df.groupby(["scenario", "plage"], sort=False):
        d = d.assign(retard0=d.retard.fillna(30.0), a_l_heure=d.a_l_heure.astype(float),
                     temps_pen=d.temps + np.where(d.arrive, 0.0, 30.0))
        for a, b in paires:
            if a not in set(d.methode) or b not in set(d.methode):
                continue
            ent = {}
            for col in ("a_l_heure", "retard0", "temps_pen", "risque", "cout_profil"):
                piv = d.pivot_table(index="trajet", columns="methode", values=col, aggfunc="mean")
                x, y = piv[a].values, piv[b].values
                diff = y - x
                p = float(stats.wilcoxon(x, y).pvalue) if np.any(np.abs(diff) > 1e-9) else None
                ent[col] = {"a": float(x.mean()), "b": float(y.mean()), "b_moins_a": float(diff.mean()), "p_wilcoxon": p}
            tests[f"{sc} | {plage} | {a} vs {b}"] = ent
    par_graine = (df[df.graine.notna()].groupby(["scenario", "plage", "methode", "graine"]).a_l_heure.mean() * 100)
    tests["a_l_heure_par_graine_%"] = {" | ".join(map(str, k)): round(float(v), 2) for k, v in par_graine.items()}
    return tests


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["grille", "osm"], default="osm")
    ap.add_argument("--rapide", action="store_true")
    ap.add_argument("--scenarios", nargs="+", choices=["normal", "perturbe"], default=["normal", "perturbe"])
    ap.add_argument("--n", type=int, default=config.EVALUATION["episodes_test"])
    ap.add_argument("--suffixe", default="", help="suffixe des fichiers de sortie (ex. _normal pour un scénario seul)")
    ap.add_argument("--fusionner", nargs="+", default=None,
                    help="suffixes de détails déjà calculés à réunir (ex. _normal _perturbe) : pas de simulation")
    args = ap.parse_args()
    config.choisir_source(args.source)
    n = config.RAPIDE["episodes_test"] if args.rapide else args.n
    sortie = config.DOSSIER_RESULTATS / "ponctualite"
    sortie.mkdir(parents=True, exist_ok=True)
    if args.fusionner:
        df = pd.concat([pd.read_csv(sortie / f"evaluation_detail{x}.csv") for x in args.fusionner], ignore_index=True)
        ecrire(df, sortie, "", n)
        return
    R = creer_reseau()
    ann = PredicteurANN.charger(config.DOSSIER_MODELES / "ann.pt")
    config.ENV["cache_journees"] = 2   # trajets triés par journée : 2 journées en mémoire suffisent
    agents = charger_agents(args.rapide)
    lambdas, facteurs = tirages(n)
    lignes = []
    for sc in args.scenarios:
        config.choisir_scenario(sc)
        env = TrafficEnv(R, predicteur=ann, jours=config.ENV["jours_test"])
        specs = scenarios(env, n)
        print(f"scénario {sc} : {n} trajets, {len(agents)} modèles")
        lignes += evaluer_scenario(env, specs, sc, agents, lambdas, facteurs)
    config.choisir_scenario("normal")
    df = pd.DataFrame(lignes)
    ecrire(df, sortie, ("_rapide" if args.rapide else "") + args.suffixe, n)


def ecrire(df, sortie, suff, n):
    df.to_csv(sortie / f"evaluation_detail{suff}.csv", index=False)
    res = resumer(df)
    res.to_csv(sortie / f"evaluation_resume{suff}.csv", index=False)
    with open(sortie / f"evaluation_resume{suff}.md", "w", encoding="utf-8") as f:
        f.write(f"{n} trajets de test par scénario ; agents : moyenne des graines. Retard : minutes après l'heure "
                f"limite (0 si à l'heure, 30 si non arrivé).\n\n")
        f.write(res.round(3).to_markdown(index=False))
        f.write("\n")
    tests = tester(df)
    with open(sortie / f"evaluation_tests{suff}.json", "w", encoding="utf-8") as f:
        json.dump(tests, f, indent=2, ensure_ascii=False)
    print(res.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
