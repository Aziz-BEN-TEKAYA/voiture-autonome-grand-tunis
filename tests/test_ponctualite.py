"""Tests du poids du risque λ en entrée et du mode ponctualité (environnement OSM, sans ANN ni appel externe)."""
import numpy as np
import pytest

import config
from simulateur.reseau_osm import chemin_cache

pytestmark = pytest.mark.skipif(not chemin_cache().exists(), reason="graphe OSM absent (python -m simulateur.reseau_osm)")


@pytest.fixture(scope="module")
def env():
    config.choisir_source("osm")
    config.choisir_scenario("normal")
    from simulateur.reseau import creer_reseau
    from simulateur.env import TrafficEnv
    return TrafficEnv(creer_reseau("osm"), predicteur=None, jours=[500])


@pytest.fixture(scope="module")
def od(env):
    return env.tirer_od(np.random.default_rng(3))


def test_etat_inchange_sans_option(env):
    """Les anciens modèles (sans option) doivent garder exactement la même taille d'état."""
    env.configurer()
    assert env.dim_etat_pour(True) == 8 + env.nb_actions * 10
    assert env.dim_etat_pour(True, True, True) == 8 + 3 + env.nb_actions * 10


def test_lambda_passe_sans_modifier_config(env, od):
    from agents.commun import executer_episode
    from agents.dqn import AgentDQN
    avant = config.SECURITE["poids_min"]
    ag = AgentDQN(env.dim_etat_pour(False, True, False), nb_actions=env.nb_actions, utilise_ann=False, double=True,
                  dueling=True, residuel=True, options_env={"entree_lambda": True})
    r = executer_episode(env, ag, *od, 8.0, 500, poids_risque=1.5)
    assert config.SECURITE["poids_min"] == avant
    assert r["poids_risque"] == 1.5
    s = env.reset(*od, 8.0, 500, poids_risque=0.2)
    assert s[8] == pytest.approx(0.2 / max(config.PROFILS.values()))
    assert len(s) == env.dim_etat


def test_lambda_change_l_a_priori(env, od):
    """L'a priori compte λ x risque : un λ plus grand ne peut que rendre l'a priori plus négatif."""
    env.configurer(entree_lambda=True)
    env.reset(*od, 8.0, 500, poids_risque=0.2)
    p_faible = env.prior.copy()
    env.reset(*od, 8.0, 500, poids_risque=1.5)
    assert np.all(env.prior <= p_faible + 1e-9)


def test_heure_limite_et_recompense(env, od):
    from agents.commun import executer_episode
    from agents.baselines import DijkstraRecalcul
    r = executer_episode(env, DijkstraRecalcul("actuel"), *od, 8.0, 500, facteur_limite=1.2)
    assert r["heure_limite"] == pytest.approx(1.2 * r["temps_estime_depart"])
    assert r["a_l_heure"] == (r["temps"] <= r["heure_limite"])
    # Mode ponctualité : état avec 2 variables de plus, bonus si l'on arrive avant une limite très large
    env.configurer(entree_lambda=True, ponctualite=True)
    s = env.reset(*od, 8.0, 500, poids_risque=0.5, facteur_limite=5.0)
    assert len(s) == env.dim_etat and 0 <= s[9] <= 1 and s[10] == pytest.approx(1.0)
    total, fini = 0.0, False
    pol = DijkstraRecalcul("actuel")
    while not fini:
        _, rec, fini, info = env.step(pol.choisir(env, None))
        total += rec
    assert info["arrive"]
    P = config.PONCTUALITE
    revisites = len(env.chemin) - len(set(env.chemin))
    attendu = (-P["poids_temps"] * info["temps_total"] - 0.5 * env.risque_total + config.ENV["bonus_arrivee"]
               + P["bonus_heure"] - config.ENV["penalite_revisite"] * revisites)
    assert total == pytest.approx(attendu, abs=1e-6)
    env.configurer()


def test_apriori_risque_complet_arrive(env, od):
    """Avec λ = 1,5, l'a priori qui compte le risque de toutes les manoeuvres mène à destination
    (l'a priori myope, qui ne compte que la manoeuvre immédiate, peut tourner en rond)."""
    from agents.commun import executer_episode
    from agents.dqn import AgentDQN
    ag = AgentDQN(env.dim_etat_pour(False, True, False), nb_actions=env.nb_actions, utilise_ann=False, double=True,
                  dueling=True, residuel=True, options_env={"entree_lambda": True, "apriori_risque": True})
    r = executer_episode(env, ag, *od, 8.0, 500, poids_risque=1.5)
    assert r["arrive"] and len(r["chemin"]) == len(set(r["chemin"]))
    env.configurer()
