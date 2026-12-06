"""Champ « Arriver avant » : lecture de l'heure limite et calcul à l'heure / en retard (sans réseau ni graphe)."""
import datetime as dt

import pytest

from services.itineraires import TUNIS, ErreurItineraire, lire_heure_limite, ponctualite

DEPART = dt.datetime(2026, 12, 7, 8, 0, tzinfo=TUNIS)


def test_sans_heure_limite():
    assert lire_heure_limite(None, DEPART) is None
    assert lire_heure_limite("", DEPART) is None
    p = ponctualite(DEPART, 1500, None)
    assert p["arrivee_prevue"] == "2026-12-07T08:25+01:00" and p["a_l_heure"] is None and p["retard_min"] is None


def test_hhmm_meme_jour_et_lendemain():
    assert lire_heure_limite("08:30", DEPART) == DEPART.replace(minute=30)
    # Un peu avant le départ : même jour (déjà en retard), pas le lendemain
    assert lire_heure_limite("07:50", DEPART).day == 7
    # Départ 23 h 30, arriver avant 00 h 30 : le lendemain
    tard = DEPART.replace(hour=23, minute=30)
    assert lire_heure_limite("00:30", tard) == dt.datetime(2026, 12, 8, 0, 30, tzinfo=TUNIS)


def test_iso_et_invalide():
    assert lire_heure_limite("2026-12-07T09:00", DEPART) == DEPART.replace(hour=9)
    with pytest.raises(ErreurItineraire):
        lire_heure_limite("demain", DEPART)


def test_a_l_heure_et_en_retard():
    limite = DEPART.replace(minute=30)
    ok = ponctualite(DEPART, 25 * 60, limite)
    assert ok["a_l_heure"] is True and ok["retard_min"] == 0 and ok["marge_min"] == 5
    retard = ponctualite(DEPART, 37 * 60 + 10, limite)
    assert retard["a_l_heure"] is False and retard["retard_min"] == 8    # 7 min 10 s arrondi au-dessus
    assert ponctualite(DEPART, None, limite)["a_l_heure"] is None
