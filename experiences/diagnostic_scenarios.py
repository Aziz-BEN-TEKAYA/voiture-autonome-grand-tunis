"""Diagnostic (sans RL) : où reste-t-il de la marge pour un agent qui anticipe ?

On compare, sur les mêmes trajets de test, des Dijkstra qui recalculent à chaque carrefour sur :
  - le trafic actuel (la référence, type GPS) ;
  - les prédictions de l'ANN ;
  - les vrais temps à t+5 (plafond d'une prédiction parfaite à 5 min) ;
et l'oracle dépendant du temps (futur entièrement connu : plafond absolu).
Le gain de chaque méthode sur le recalcul « trafic actuel » est ventilé par catégorie de situation :
  - heure : pointe (fenêtres config.ENV["fenetres_pointe"]) / creuse ;
  - scénario : normal / perturbé (incidents x3,5, coupures soudaines, pointes +25 %) ;
  - trajet : court (< SEUIL_LONG_M à vol d'oiseau) / long ;
  - incident : un incident est actif sur le plus court chemin du départ (trafic actuel) pendant le trajet, ou non.
Si l'oracle ne gagne rien dans une catégorie, aucun agent ne pourra y gagner sur le temps moyen.

Usage : python -m experiences.diagnostic_scenarios [nb_scenarios] [--source grille|osm] [--rapide]
                                                  [--scenarios normal perturbe] [--sortie DOSSIER]
Sorties (par défaut <résultats>/ponctualite/) : diagnostic_detail.csv, diagnostic_marge.csv / .md
"""
import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

import config
from simulateur.reseau import creer_reseau
from simulateur.env import TrafficEnv
from prediction.ann import PredicteurANN
from agents.commun import executer_episode
from agents.baselines import DijkstraTraficActuel, DijkstraRecalcul, OracleDependantDuTemps
from experiences.comparer import scenarios

SEUIL_LONG_M = 8000          # trajets « longs » : plus de 8 km à vol d'oiseau (OD tirées entre 3 et 15 km)
REF = "Dijkstra recalcul (trafic actuel)"


def est_pointe(heure):
    return any(a <= heure <= b for a, b in config.ENV["fenetres_pointe"])


def incident_sur_chemin(env, o, d, heure, jour, duree_min):
    """Vrai si un incident (ou une coupure) est actif sur le plus court chemin du départ (trafic actuel)
    à un moment du trajet [départ, départ + durée]."""
    R, j = env.reseau, env.journee(jour)
    m0 = min(int(heure * 60), j.nb_minutes - 1)
    if hasattr(R, "plus_court_chemin_virages"):
        chemin = R.plus_court_chemin_virages(j.temps[m0], o, d)
    else:
        chemin = R.plus_court_chemin(j.temps[m0], o, d)
    if not chemin:
        return False
    m1 = min(m0 + int(np.ceil(duree_min)) + 1, j.nb_minutes)
    return bool(j.incident[m0:m1][:, chemin].any())


def mesurer(env, specs, nom_scenario):
    pols = [DijkstraTraficActuel(), DijkstraRecalcul("actuel"), DijkstraRecalcul("predit"),
            DijkstraRecalcul("oracle"), OracleDependantDuTemps()]
    lignes = []
    t0 = time.time()
    for k, (o, d, h, jr) in enumerate(specs):   # specs triés par journée : chaque journée générée une fois
        temps = {p.nom: executer_episode(env, p, o, d, h, jr) for p in pols}
        ref = temps[REF]["temps"]
        base = {"scenario": nom_scenario, "trajet": k, "origine": o, "destination": d, "heure": h, "jour": jr,
                "distance_km": env.reseau.distance_m(o, d) / 1000 if env.osm else np.nan,
                "pointe": est_pointe(h), "incident_chemin": incident_sur_chemin(env, o, d, h, jr, ref)}
        for nom, r in temps.items():
            lignes.append(dict(base, methode=nom, temps=r["temps"], arrive=r["arrive"], risque=r["risque"],
                               temps_ref=ref))
        if (k + 1) % 50 == 0:
            print(f"  [{nom_scenario}] {k + 1}/{len(specs)} trajets ({time.time() - t0:.0f} s)", flush=True)
    return lignes


def tableau(df):
    """Une ligne par (scénario, catégorie) : n, temps de référence, gains en % et en minutes."""
    df = df.copy()
    df["gain"] = df.temps_ref - df.temps
    df["long"] = df.distance_km >= SEUIL_LONG_M / 1000
    cats = {"tous": lambda x: pd.Series(True, index=x.index),
            "pointe": lambda x: x.pointe, "creuse": lambda x: ~x.pointe,
            "court (< 8 km)": lambda x: ~x.long, "long (>= 8 km)": lambda x: x.long,
            "incident sur le chemin": lambda x: x.incident_chemin,
            "sans incident sur le chemin": lambda x: ~x.incident_chemin,
            "pointe + incident": lambda x: x.pointe & x.incident_chemin}
    noms = {"Dijkstra trafic actuel": "fixe", "Dijkstra recalcul (prédictions ANN)": "ANN",
            "Dijkstra recalcul (oracle t+5)": "oracle_t+5", "Oracle (futur connu)": "oracle"}
    lignes = []
    for sc, dsc in df.groupby("scenario", sort=False):
        for cat, f in cats.items():
            dref = dsc[dsc.methode == REF]
            sel = dref.trajet[f(dref).values]
            if len(sel) == 0:
                continue
            ligne = {"scenario": sc, "categorie": cat, "n": len(sel), "temps_ref_min": dref.temps[f(dref).values].mean()}
            for m, court in noms.items():
                g = dsc[(dsc.methode == m) & dsc.trajet.isin(sel)].gain
                ligne[f"gain_{court}_%"] = 100 * g.mean() / ligne["temps_ref_min"]
                ligne[f"gain_{court}_min"] = g.mean()
            go = dsc[(dsc.methode == "Oracle (futur connu)") & dsc.trajet.isin(sel)].gain
            ligne["oracle_gagne_>1min_%"] = 100 * (go > 1).mean()
            ligne["oracle_gain_p90_min"] = go.quantile(0.9)
            lignes.append(ligne)
    return pd.DataFrame(lignes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("n", type=int, nargs="?", default=config.EVALUATION["episodes_test"])
    ap.add_argument("--source", choices=["grille", "osm"], default=config.RESEAU["source"])
    ap.add_argument("--rapide", action="store_true", help="quelques trajets (vérification)")
    ap.add_argument("--scenarios", nargs="+", choices=["normal", "perturbe"], default=["normal", "perturbe"])
    ap.add_argument("--sortie", default=None)
    args = ap.parse_args()
    config.choisir_source(args.source)
    n = config.RAPIDE["episodes_test"] if args.rapide else args.n
    sortie = Path(args.sortie) if args.sortie else config.DOSSIER_RESULTATS / "ponctualite"
    sortie.mkdir(parents=True, exist_ok=True)
    R = creer_reseau()
    ann = PredicteurANN.charger(config.DOSSIER_MODELES / "ann.pt")
    lignes = []
    for sc in args.scenarios:
        config.choisir_scenario(sc)
        env = TrafficEnv(R, predicteur=ann, jours=config.ENV["jours_test"])   # nouvel env : cache vide
        specs = scenarios(env, n)
        print(f"scénario {sc} : {n} trajets")
        lignes += mesurer(env, specs, sc)
    config.choisir_scenario("normal")
    df = pd.DataFrame(lignes)
    suffixe = "_rapide" if args.rapide else ""
    df.to_csv(sortie / f"diagnostic_detail{suffixe}.csv", index=False)
    tab = tableau(df)
    tab.to_csv(sortie / f"diagnostic_marge{suffixe}.csv", index=False)
    colonnes = ["scenario", "categorie", "n", "temps_ref_min", "gain_fixe_%", "gain_ANN_%", "gain_oracle_t+5_%",
                "gain_oracle_%", "gain_oracle_min", "oracle_gagne_>1min_%", "oracle_gain_p90_min"]
    with open(sortie / f"diagnostic_marge{suffixe}.md", "w", encoding="utf-8") as f:
        f.write(f"Gain par rapport à « {REF} » (positif = plus rapide), {n} trajets de test par scénario.\n\n")
        f.write(tab[colonnes].round(2).to_markdown(index=False))
        f.write("\n")
    print(tab[colonnes].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
