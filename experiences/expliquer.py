"""IA explicable (XAI) : pourquoi l'ANN prédit ce qu'il prédit, et pourquoi l'agent choisit une route.

ANN (prédiction du temps à t+5) :
  - importance par permutation : hausse de l'erreur absolue moyenne (MAE) quand on mélange une variable d'entrée
    entre les exemples (méthode indépendante du modèle), sur tous les cas et sur les situations qui évoluent ;
    le rapport actuel qui sert de base à la reconstruction du temps n'est pas mélangé ;
  - valeurs SHAP (shap.DeepExplainer) : contribution de chaque variable à chaque prédiction, par rapport à une
    prédiction de référence ; importance globale = moyenne des |SHAP|, et sens de l'effet.
Agent D3QN résiduel (Q = 0,1 x a priori + f) :
  - décomposition de chaque décision : part de l'a priori Dijkstra et part de la correction apprise f ;
    part des décisions où f change le choix de l'a priori ;
  - importance par permutation des groupes de variables d'état : part des décisions qui changent quand on mélange
    un groupe de variables entre les états rencontrés (l'a priori, calculé par Dijkstra, reste fixe) ;
  - un exemple de décision expliquée, option par option.

Usage : python -m experiences.expliquer [--source osm] [--rapide] [--agent CHEMIN.pt]
Sorties : <résultats>/xai/ (xai_ann.csv, xai_agent.json, figures PNG)
"""
import argparse
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch

import config
from simulateur.reseau import creer_reseau
from simulateur.env import TrafficEnv
from simulateur.demande import generer_journee
from simulateur.historique import table_journee
from prediction.ann import PredicteurANN, construire_variables, NOMS_VARIABLES
from agents.dqn import AgentDQN
from experiences.comparer import scenarios

NOMS_LISIBLES = {"sin_heure": "heure (sin)", "cos_heure": "heure (cos)", "weekend": "week-end",
                 "taux_volume": "volume / capacité", "ratio_t": "temps / temps libre actuel",
                 "delta_1": "variation du temps sur 1 min", "delta_5": "variation du temps sur 5 min",
                 "axe": "axe principal", "sens_centre": "sens vers le centre",
                 "aval_max": "congestion en aval", "aval_delta_4": "variation de la congestion en aval (4 min)"}
# Variables de chaque route sortante dans l'état de l'agent (ordre de simulateur/env.py, avec ANN)
VARIABLES_ACTION = ["valide", "mène à la destination", "carrefour déjà visité", "temps actuel du tronçon",
                    "temps restant (vitesse libre)", "temps restant (trafic actuel)", "temps prédit ANN du tronçon",
                    "temps restant (prédictions ANN)", "ralentissement du virage", "risque de la manoeuvre"]


# ------------------------------------------------------------------ ANN
def donnees_ann(R, jours, n, rng):
    """Exemples (X, temps libre, temps actuel, temps à t+5) tirés de journées de test jamais vues."""
    tables = []
    for g in jours:
        j = generer_journee(R, g)
        sel = np.sort(rng.choice(R.nb_troncons, int(0.25 * R.nb_troncons), replace=False))
        tables.append(table_journee(R, j, 0, pas=5, troncons=sel))
    df = pd.concat(tables, ignore_index=True)
    df = df.iloc[rng.choice(len(df), min(n, len(df)), replace=False)].reset_index(drop=True)
    X = construire_variables(R, df.troncon.values, df.minute.values, df.jour_semaine.values, df.volume.values,
                             df.temps_actuel.values, df.temps_t_moins_1.values, df.temps_t_moins_5.values,
                             df.ratio_aval_max.values, df.ratio_aval_max_t_moins_4.values)
    return X, df.troncon.values, df.temps_actuel.values, df.temps_t_plus_5.values


def importance_permutation_ann(ann, R, X, e, y, evol, rng, repetitions=5):
    """Le temps prédit vaut t_libre x (rapport actuel + variation prédite par le réseau). On ne mélange que l'entrée
    du réseau : le rapport actuel de la reconstruction reste le vrai (sinon il écraserait toutes les autres)."""
    tl, ratio = R.t_libre[e], X[:, NOMS_VARIABLES.index("ratio_t")]

    def predire(Xp):
        return tl * np.maximum(ratio + ann.predire_ratio(Xp), 1.0)
    base = np.abs(predire(X) - y)
    lignes = []
    for k, nom in enumerate(NOMS_VARIABLES):
        hausses, hausses_evol = [], []
        for _ in range(repetitions):
            Xp = X.copy()
            Xp[:, k] = Xp[rng.permutation(len(Xp)), k]
            err = np.abs(predire(Xp) - y)
            hausses.append(err.mean() - base.mean())
            hausses_evol.append(err[evol].mean() - base[evol].mean())
        lignes.append({"variable": nom, "nom": NOMS_LISIBLES[nom],
                       "hausse_MAE_min": float(np.mean(hausses)), "hausse_MAE_evol_min": float(np.mean(hausses_evol))})
    return pd.DataFrame(lignes), float(base.mean()), float(base[evol].mean())


def shap_ann(ann, X, rng, n_fond=300, n_expl=1500):
    """Valeurs SHAP (sur la variation prédite du rapport temps / temps libre) avec shap.DeepExplainer."""
    import shap
    Xn = ann._norm(X).astype(np.float32)
    fond = torch.from_numpy(Xn[rng.choice(len(Xn), n_fond, replace=False)])
    idx = rng.choice(len(Xn), min(n_expl, len(Xn)), replace=False)
    ann.modele.eval()

    class Sortie2D(torch.nn.Module):   # DeepExplainer attend une sortie (N, 1), le MLP renvoie (N,)
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, x):
            return self.m(x).reshape(-1, 1)
    expl = shap.DeepExplainer(Sortie2D(ann.modele), fond)
    sv = expl.shap_values(torch.from_numpy(Xn[idx]), check_additivity=False)
    sv = np.asarray(sv).reshape(len(idx), -1)
    return sv, X[idx]


# ------------------------------------------------------------------ agent
def collecter_decisions(env, agent, specs, lambdas):
    """États, a priori, masques et choix de l'agent à chaque carrefour des trajets de test."""
    S, P, M, A = [], [], [], []
    env.utiliser_ann = agent.utilise_ann
    env.configurer(**agent.options_env)
    for (o, d, h, jr), lam in zip(specs, lambdas):
        s = env.reset(o, d, h, jr, poids_risque=float(lam))
        fini = False
        while not fini:
            a = agent.choisir(env, s)
            S.append(s.copy()), P.append(env.prior.copy()), M.append(env.masque().copy()), A.append(a)
            s, _, fini, _ = env.step(a)
    return np.array(S), np.array(P), np.array(M), np.array(A)


def groupes_etat(dim, K, entree_lambda, ponctualite):
    """Indices de l'état par groupe de variables (mêmes positions que TrafficEnv.etat)."""
    g = {"position et destination": [0, 1, 2, 3, 4, 5], "heure": [6, 7]}
    i = 8
    if entree_lambda:
        g["poids du risque λ"] = [i]
        i += 1
    if ponctualite:
        g["temps avant l'heure limite"] = [i, i + 1]
        i += 2
    nv = len(VARIABLES_ACTION)
    for k, nom in enumerate(VARIABLES_ACTION):
        g[nom] = [i + a * nv + k for a in range(K)]
    assert i + K * nv == dim, (i, K, nv, dim)
    return g


def q_valeurs(agent, S, P):
    with torch.no_grad():
        f = agent.q(torch.from_numpy(S.astype(np.float32))).numpy()
    return f, f + agent.echelle * P


def expliquer_agent(agent, env, specs, lambdas, rng, repetitions=3):
    S, P, M, A = collecter_decisions(env, agent, specs, lambdas)
    f, q = q_valeurs(agent, S, P)
    moins_inf = np.where(M, 0.0, -np.inf)
    choix_q = np.argmax(q + moins_inf, axis=1)
    choix_prior = np.argmax(agent.echelle * P + moins_inf, axis=1)
    plusieurs = M.sum(1) >= 2                         # carrefours où il y a vraiment un choix
    fc = f - np.where(M, f, 0).sum(1, keepdims=True) / np.maximum(M.sum(1, keepdims=True), 1)
    pc = agent.echelle * (P - np.where(M, P, 0).sum(1, keepdims=True) / np.maximum(M.sum(1, keepdims=True), 1))
    res = {"decisions": int(len(A)), "decisions_avec_choix": int(plusieurs.sum()),
           "part_ou_f_change_le_choix_%": float(100 * (choix_q != choix_prior)[plusieurs].mean()),
           "ecart_type_partie_a_priori": float(pc[M & plusieurs[:, None]].std()),
           "ecart_type_partie_correction": float(fc[M & plusieurs[:, None]].std())}
    groupes = groupes_etat(S.shape[1], env.nb_actions, agent.options_env["entree_lambda"],
                           agent.options_env["ponctualite"])
    imp = {}
    for nom, cols in groupes.items():
        changes = []
        for _ in range(repetitions):
            Sp = S.copy()
            perm = rng.permutation(len(S))
            Sp[:, cols] = S[perm][:, cols]
            _, qp = q_valeurs(agent, Sp, P)
            changes.append((np.argmax(qp + moins_inf, axis=1) != choix_q)[plusieurs].mean())
        imp[nom] = float(100 * np.mean(changes))
    res["importance_groupes_%"] = dict(sorted(imp.items(), key=lambda kv: -kv[1]))
    # Exemple : la décision avec choix où la correction f pèse le plus dans l'écart entre les deux meilleures options
    k = int(np.argmax(np.where(plusieurs, np.abs(fc).max(1) * (choix_q != choix_prior), -1)))
    if not (choix_q != choix_prior)[k]:
        k = int(np.flatnonzero(plusieurs)[0])
    res["exemple"] = [{"action": int(a), "a_priori_x0.1": round(float(agent.echelle * P[k, a]), 3),
                       "correction_f": round(float(f[k, a]), 3), "Q": round(float(q[k, a]), 3),
                       "choisie": bool(a == choix_q[k]), "choix_a_priori": bool(a == choix_prior[k])}
                      for a in np.flatnonzero(M[k])]
    return res


# ------------------------------------------------------------------ figures
def figures(imp_ann, sv, Xs, res_agent, sortie):
    d = imp_ann.sort_values("hausse_MAE_evol_min")
    fig, ax = plt.subplots(figsize=(8, 4))
    y = np.arange(len(d))
    ax.barh(y + 0.2, d.hausse_MAE_min * 60, height=0.4, color="#9aa0a6", label="tous les cas")
    ax.barh(y - 0.2, d.hausse_MAE_evol_min * 60, height=0.4, color="#1a73e8", label="situations qui évoluent")
    ax.set_yticks(y, d.nom, fontsize=8)
    ax.set_xlabel("hausse de l'erreur absolue moyenne quand la variable est mélangée (secondes)", fontsize=8)
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(sortie / "xai_ann_permutation.png", dpi=150)
    plt.close(fig)

    if sv is not None:
        import shap
        plt.figure()
        shap.summary_plot(sv, Xs, feature_names=[NOMS_LISIBLES[n] for n in NOMS_VARIABLES], show=False,
                          plot_size=(8, 4.2))
        plt.xlabel("valeur SHAP (effet sur la variation prédite du rapport temps / temps libre)", fontsize=8)
        plt.tight_layout()
        plt.savefig(sortie / "xai_ann_shap.png", dpi=150)
        plt.close()

    fig, ax = plt.subplots(figsize=(8, 3.8))
    for i, (nom, r) in enumerate(res_agent.items()):
        imp = r["importance_groupes_%"]
        noms = list(imp)[:8][::-1]
        if i == 0:
            ordre = noms
        vals = [imp.get(n, 0) for n in ordre]
        ax.barh(np.arange(len(ordre)) + (0.2 if i == 0 else -0.2), vals, height=0.4,
                color=["#1a73e8", "#9aa0a6"][i % 2], label=nom)
    ax.set_yticks(np.arange(len(ordre)), ordre, fontsize=8)
    ax.set_xlabel("décisions qui changent quand le groupe de variables est mélangé (%)", fontsize=8)
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(sortie / "xai_agent_permutation.png", dpi=150)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["grille", "osm"], default="osm")
    ap.add_argument("--rapide", action="store_true")
    args = ap.parse_args()
    config.choisir_source(args.source)
    config.choisir_scenario("normal")
    config.ENV["cache_journees"] = 2
    rng = np.random.default_rng(config.GRAINE)
    sortie = config.DOSSIER_RESULTATS / "xai"
    if args.rapide:                      # ne pas écraser les résultats complets utilisés dans le rapport
        sortie = sortie / "rapide"
    sortie.mkdir(parents=True, exist_ok=True)
    R = creer_reseau()
    ann = PredicteurANN.charger(config.DOSSIER_MODELES / "ann.pt")

    # ANN
    n = 4000 if args.rapide else 40000
    X, e, t_act, y = donnees_ann(R, config.ENV["jours_test"][:1 if args.rapide else 2], n, rng)
    evol = np.abs(y - t_act) > 0.05 * R.t_libre[e]
    imp_ann, mae, mae_evol = importance_permutation_ann(ann, R, X, e, y, evol, rng, 2 if args.rapide else 5)
    imp_ann.to_csv(sortie / "xai_ann.csv", index=False)
    print(f"ANN : {len(X)} exemples, MAE {mae * 60:.2f} s ; situations qui évoluent ({evol.mean():.1%}) : {mae_evol * 60:.2f} s")
    print(imp_ann.sort_values("hausse_MAE_evol_min", ascending=False).round(5).to_string(index=False))
    try:
        sv, Xs = shap_ann(ann, X, rng, 100 if args.rapide else 300, 300 if args.rapide else 1500)
        shap_moy = pd.DataFrame({"variable": NOMS_VARIABLES, "moyenne_abs_shap": np.abs(sv).mean(0),
                                 "correlation_valeur_shap": [float(np.corrcoef(Xs[:, k], sv[:, k])[0, 1])
                                                             if Xs[:, k].std() > 0 else 0.0
                                                             for k in range(len(NOMS_VARIABLES))]})
        shap_moy.to_csv(sortie / "xai_ann_shap.csv", index=False)
        print(shap_moy.sort_values("moyenne_abs_shap", ascending=False).round(5).to_string(index=False))
    except Exception as exc:   # shap absent ou incompatible : l'importance par permutation reste disponible
        print("SHAP indisponible :", exc)
        sv, Xs = None, None

    # Agents
    env = TrafficEnv(R, predicteur=ann, jours=config.ENV["jours_test"])
    specs = scenarios(env, 12 if args.rapide else 150)
    lambdas = np.array(sorted(config.PROFILS.values()))[rng.integers(len(config.PROFILS), size=len(specs))]
    P = config.DOSSIER_RESULTATS / "ponctualite" / "modeles"
    candidats = {"D3QN résiduel actuel": config.DOSSIER_MODELES / "d3qnr_ann_g0.pt",
                 "D3QN résiduel, λ en entrée": P / "d3qnr_ann_lambda_g0.pt"}
    res_agent = {}
    for nom, chemin in candidats.items():
        if not chemin.exists():
            print("modèle absent :", chemin)
            continue
        res_agent[nom] = expliquer_agent(AgentDQN.charger(chemin), env, specs, lambdas, rng)
        print(nom, json.dumps(res_agent[nom], ensure_ascii=False, indent=1))
    with open(sortie / "xai_agent.json", "w", encoding="utf-8") as f:
        json.dump({"ann": {"mae_s": mae * 60, "mae_evol_s": mae_evol * 60, "part_evol": float(evol.mean())},
                   "agents": res_agent}, f, indent=2, ensure_ascii=False)
    figures(imp_ann, sv, Xs, res_agent, sortie)


if __name__ == "__main__":
    main()
