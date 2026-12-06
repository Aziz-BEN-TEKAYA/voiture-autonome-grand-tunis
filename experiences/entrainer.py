"""Entraînement des agents qui combinent ANN + RL, pour plusieurs graines.

Usage : python -m experiences.entrainer [--source grille|osm] [--rapide] [--graines 0 1 2] [--episodes 3000]
                                       [--agents dqn_ann d3qn_ann d3qnr_ann]
                                       [--scenario normal|mixte|perturbe] [--init d3qnr_ann] [--suffixe perturbe]
Affinage : --init <préfixe> part des poids de <préfixe>_g<graine>.pt ; --suffixe nomme la sortie
<agent>_<suffixe>_g<graine>.pt (les modèles existants ne sont pas écrasés). --scenario mixte : une journée
d'entraînement sur deux perturbée (incidents x3,5, coupures soudaines, pointes +25 %).
--rapide : 1 graine, quelques dizaines d'épisodes (vérification que tout tourne, pas un vrai entraînement).
(les agents sans ANN, qlearning dqn d3qnr, restent disponibles avec --agents)
Modèles -> resultats/modeles/, courbes de récompense -> resultats/courbes_<agent>_g<graine>.json
Nouveaux agents (sorties dans <résultats>/ponctualite/, les modèles actuels ne sont pas touchés) :
  d3qnr_ann_lambda : poids du risque λ en entrée, tiré parmi les profils (0,2 / 0,5 / 1,5) à chaque épisode,
                     a priori Dijkstra sur temps + λ x risque de toutes les manoeuvres (apriori_risque)
  d3qnr_ann_ponct  : λ en entrée + heure limite d'arrivée (temps restant dans l'état, récompense ponctualité)
"""
import argparse
import json
import time

import config
from simulateur.reseau import creer_reseau
from simulateur.env import TrafficEnv
from prediction.ann import PredicteurANN
from agents.qlearning import QLearning
from agents.dqn import AgentDQN, creer_dqn

AGENTS = {
    "qlearning": None,
    "dqn": dict(utilise_ann=False, d3qn=False),
    "dqn_ann": dict(utilise_ann=True, d3qn=False),
    "d3qn_ann": dict(utilise_ann=True, d3qn=True),
    "d3qnr": dict(utilise_ann=False, d3qn=True, residuel=True),
    "d3qnr_ann": dict(utilise_ann=True, d3qn=True, residuel=True),
    "d3qnr_ann_lambda": dict(utilise_ann=True, d3qn=True, residuel=True, entree_lambda=True, apriori_risque=True,
                             nom="D3QN résiduel avec ANN (λ en entrée)"),
    "d3qnr_ann_ponct": dict(utilise_ann=True, d3qn=True, residuel=True, entree_lambda=True, ponctualite=True,
                            apriori_risque=True,
                            nom="D3QN résiduel avec ANN (ponctualité)"),
}
NOUVEAUX = ["d3qnr_ann_lambda", "d3qnr_ann_ponct"]   # écrits dans <résultats>/ponctualite/


AGENTS_ANN_RL = ["dqn_ann", "d3qn_ann", "d3qnr_ann"]   # solutions retenues : ANN + RL


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graines", type=int, nargs="+", default=config.EVALUATION["graines"])
    ap.add_argument("--episodes", type=int, default=None)
    ap.add_argument("--agents", nargs="+", default=AGENTS_ANN_RL)
    ap.add_argument("--source", choices=["grille", "osm"], default=config.RESEAU["source"])
    ap.add_argument("--rapide", action="store_true")
    ap.add_argument("--scenario", choices=list(config.SCENARIOS), default="normal")
    ap.add_argument("--init", default=None, help="préfixe du modèle de départ (affinage)")
    ap.add_argument("--suffixe", default=None, help="suffixe du nom des modèles produits")
    ap.add_argument("--cache-journees", type=int, default=None, help="journées gardées en mémoire (défaut config)")
    args = ap.parse_args()
    config.choisir_source(args.source)
    config.choisir_scenario(args.scenario)
    if args.rapide:
        args.graines, args.episodes = config.RAPIDE["graines"], config.RAPIDE["episodes"]
    if args.source == "osm" and "qlearning" in args.agents:
        raise SystemExit("Q-learning tabulaire impossible sur le réseau réel (table N x N x 24 x K trop grande)")

    reseau = creer_reseau()
    ann = PredicteurANN.charger(config.DOSSIER_MODELES / "ann.pt")
    config.DOSSIER_MODELES.mkdir(parents=True, exist_ok=True)
    if args.cache_journees:   # moins de mémoire (une journée sert de toute façon à 20 épisodes d'affilée)
        config.ENV["cache_journees"] = args.cache_journees
    for g in args.graines:
        for nom in args.agents:
            dossier = config.DOSSIER_RESULTATS / "ponctualite" if nom in NOUVEAUX else config.DOSSIER_RESULTATS
            dossier_modeles = dossier / "modeles"
            dossier_modeles.mkdir(parents=True, exist_ok=True)
            sortie_rapide = "_rapide" if args.rapide else ""   # --rapide n'écrase pas un vrai modèle
            env = TrafficEnv(reseau, predicteur=ann, graine=g)
            t0 = time.time()
            sortie = (f"{nom}_{args.suffixe}" if args.suffixe else nom) + (sortie_rapide if nom in NOUVEAUX else "")
            print(f"\n=== {sortie} | graine {g} | scénario {args.scenario} ===")
            if nom == "qlearning":
                ag = QLearning(reseau.nb_noeuds, graine=g)
                courbe = ag.entrainer(env, episodes=args.episodes and args.episodes * 6,
                                      callback=lambda ep, r: print(f"  ep {ep:6d}  récompense moy {r:7.2f}"))
                ag.sauvegarder(config.DOSSIER_MODELES / f"qlearning_g{g}.npy")
            else:
                ag = creer_dqn(env, graine=g, **AGENTS[nom])
                if args.init:
                    depart = AgentDQN.charger(dossier_modeles / f"{args.init}_g{g}.pt")
                    assert depart.dim_etat == ag.dim_etat and depart.residuel == ag.residuel, "modèle de départ incompatible"
                    ag.q.load_state_dict(depart.q.state_dict())
                    ag.q_cible.load_state_dict(depart.q.state_dict())
                courbe = ag.entrainer(env, episodes=args.episodes, callback=lambda ep, r, arr, eps: print(
                    f"  ep {ep:5d}  récompense moy {r:7.2f}  arrivée {arr:5.1%}  eps {eps:.3f}"))
                print(f"  {len(courbe)} épisodes, récompense moyenne des 20 derniers : {sum(courbe[-20:]) / len(courbe[-20:]):.2f}")
                ag.sauvegarder(dossier_modeles / f"{sortie}_g{g}.pt")
            with open(dossier / f"courbes_{sortie}_g{g}.json", "w") as f:
                json.dump(courbe, f)
            print(f"  terminé en {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
