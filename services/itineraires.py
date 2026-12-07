"""Calcul et notation des itinéraires réels (cœur de POST /api/itineraires et POST /api/suivi).

Pour un trajet origine -> destination à une heure de départ :
  (a) jusqu'à 3 itinéraires TomTom avec trafic (repli : OpenRouteService, sans trafic) ; chaque tracé est
      rattaché aux tronçons OSM puis noté :
        - durée prévue dans 5 / 15 / 30 min = durée TomTom actuelle x évolution prévue par notre modèle
          (ANN appliqué au « jumeau numérique » : journées simulées du même jour de la semaine) ;
        - probabilité de bouchon = P(temps réellement passé > 1,2 x temps estimé au départ), sur ces journées ;
        - risque : manoeuvres (instructions TomTom + feux / stops OSM), km de grands axes, bouchons et
          incidents TomTom sur le trajet, pluie (Open-Meteo) ; liste des raisons ;
  (b) l'« Itinéraire IA » : le D3QN résiduel (avec ANN) conduit sur le graphe OSM ; son a priori Dijkstra utilise
      le poids du risque du profil choisi. Son trafic réel est estimé par Traffic Flow (3 points).
Le profil (rapide / équilibré / sûr) fixe le poids du risque lambda = 0,2 / 0,5 / 1,5 min par point (config.PROFILS),
passé à l'environnement de l'agent (et à son état s'il a été entraîné avec λ en entrée) sans modifier config ;
l'itinéraire recommandé minimise durée prévue + lambda x risque.
"""
import datetime as dt
import logging
import threading

import numpy as np

import config
from agents.baselines import DijkstraRecalcul, _temps_parcours
from agents.commun import executer_episode
from services import meteo, ors, tomtom
from services.correspondance import Correspondance
from services.quota import QuotaDepasse
from simulateur.env import TrafficEnv

TUNIS = dt.timezone(dt.timedelta(hours=1))
HORIZONS = (5, 15, 30)
RR = config.RISQUE_ROUTE

# Codes de manoeuvre TomTom (instructionsType=coded) -> (catégorie, texte)
MANOEUVRES_TOMTOM = {
    "TURN_LEFT": ("gauche", "Tournez à gauche"), "SHARP_LEFT": ("gauche", "Tournez franchement à gauche"),
    "BEAR_LEFT": ("leger", "Serrez à gauche"), "KEEP_LEFT": ("leger", "Restez à gauche"),
    "TURN_RIGHT": ("droite", "Tournez à droite"), "SHARP_RIGHT": ("droite", "Tournez franchement à droite"),
    "BEAR_RIGHT": ("leger", "Serrez à droite"), "KEEP_RIGHT": ("leger", "Restez à droite"),
    "MAKE_UTURN": ("demi_tour", "Faites demi-tour"), "TRY_MAKE_UTURN": ("demi_tour", "Faites demi-tour"),
    "ROUNDABOUT_BACK": ("demi_tour", "Au rond-point, faites demi-tour"),
    "ROUNDABOUT_CROSS": ("rond_point", "Au rond-point, continuez tout droit"),
    "ROUNDABOUT_RIGHT": ("rond_point", "Au rond-point, prenez à droite"),
    "ROUNDABOUT_LEFT": ("rond_point", "Au rond-point, prenez à gauche"),
    "STRAIGHT": (None, "Continuez tout droit"), "FOLLOW": (None, "Suivez la route"),
    "DEPART": (None, "Départ"), "ARRIVE": (None, "Vous êtes arrivé"), "ARRIVE_LEFT": (None, "Arrivée à gauche"),
    "ARRIVE_RIGHT": (None, "Arrivée à droite"), "ENTER_MOTORWAY": (None, "Prenez l'autoroute"),
    "ENTER_FREEWAY": (None, "Prenez la voie rapide"), "ENTER_HIGHWAY": (None, "Prenez la voie rapide"),
    "TAKE_EXIT": (None, "Prenez la sortie"), "MOTORWAY_EXIT_LEFT": (None, "Sortez à gauche"),
    "MOTORWAY_EXIT_RIGHT": (None, "Sortez à droite"), "SWITCH_PARALLEL_ROAD": (None, "Prenez la contre-allée"),
    "SWITCH_MAIN_ROAD": (None, "Rejoignez la route principale"), "ENTRANCE_RAMP": (None, "Prenez la bretelle"),
}
# Types d'étape ORS -> catégorie (0 gauche, 1 droite, 2 franc gauche, 3 franc droite, 4 léger gauche,
# 5 léger droite, 6 tout droit, 7 rond-point, 8 sortie de rond-point, 9 demi-tour, 10 arrivée, 11 départ)
TYPES_ORS = {0: "gauche", 1: "droite", 2: "gauche", 3: "droite", 4: "leger", 5: "leger", 7: "rond_point", 9: "demi_tour"}


class ErreurItineraire(Exception):
    pass


def lire_depart(valeur):
    """None / "maintenant" / ISO 8601 -> datetime à Tunis (jamais dans le passé)."""
    maintenant = dt.datetime.now(TUNIS)
    if not valeur or valeur == "maintenant":
        return maintenant, True
    d = dt.datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    d = d.replace(tzinfo=TUNIS) if d.tzinfo is None else d.astimezone(TUNIS)
    return (maintenant, True) if d <= maintenant + dt.timedelta(minutes=1) else (d, False)


def lire_heure_limite(valeur, depart):
    """Heure d'arrivée souhaitée : None / "HH:MM" / ISO 8601 -> datetime à Tunis (ou None).
    "HH:MM" est pris le jour du départ ; s'il tombe plus de 6 h avant le départ, c'est le lendemain
    (départ 23 h 30, arriver avant 00 h 30). Une heure un peu avant le départ reste le même jour : déjà en retard."""
    if not valeur:
        return None
    texte = str(valeur).strip()
    try:
        if len(texte) <= 5 and ":" in texte:
            h, m = (int(x) for x in texte.split(":"))
            limite = depart.replace(hour=h, minute=m, second=0, microsecond=0)
            if limite < depart - dt.timedelta(hours=6):
                limite += dt.timedelta(days=1)
            return limite
        d = dt.datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        raise ErreurItineraire(f"heure d'arrivée invalide : {texte} (attendu HH:MM ou ISO 8601)") from None
    return d.replace(tzinfo=TUNIS) if d.tzinfo is None else d.astimezone(TUNIS)


def ponctualite(depart, duree_s, limite):
    """Arrivée prévue et retard par rapport à l'heure limite (retard_min = 0 si à l'heure)."""
    if duree_s is None:
        return {"arrivee_prevue": None, "a_l_heure": None, "retard_min": None}
    arrivee = depart + dt.timedelta(seconds=duree_s)
    res = {"arrivee_prevue": arrivee.isoformat(timespec="minutes"), "a_l_heure": None, "retard_min": None}
    if limite is not None:
        retard = (arrivee - limite).total_seconds() / 60
        res["a_l_heure"] = retard <= 0
        res["retard_min"] = 0 if retard <= 0 else int(np.ceil(retard))
        res["marge_min"] = int(np.floor(-retard)) if retard <= 0 else 0
    return res


class ServiceItineraires:
    def __init__(self, reseau, predicteur=None, agent=None):
        self.R = reseau
        self.ann = predicteur
        self.agent = agent if (agent is None or predicteur is not None or not agent.utilise_ann) else None
        self.env = TrafficEnv(reseau, predicteur=predicteur, jours=[config.API["graine_scenarios"]])
        self.corr = Correspondance(reseau)
        self.verrou = threading.RLock()

    # ------------------------------------------------------------ jumeau numérique
    def graines(self, depart):
        g0, n = config.API["graine_scenarios"], config.API["scenarios_ann"]
        return [g0 + 7 * i + depart.weekday() for i in range(n)]        # graine % 7 = jour de la semaine

    def journees(self, depart):
        with self.verrou:
            return [self.env.journee(g) for g in self.graines(depart)]

    def prechauffer(self):
        """Génère les journées du jour (quelques secondes chacune) pour que la première requête soit rapide."""
        self.journees(dt.datetime.now(TUNIS))

    @staticmethod
    def _minute(depart):
        return depart.hour * 60 + depart.minute

    def prevoir(self, troncons, depart, fractions=None):
        """Statistiques du modèle sur une suite de tronçons : temps maintenant, ratios prévus, proba bouchon.
        fractions : part parcourue de chaque tronçon (premier et dernier tronçons souvent partiels)."""
        if not troncons:
            return None
        m0 = self._minute(depart)
        t = np.asarray(troncons)
        w = np.ones(len(t)) if fractions is None else np.asarray(fractions, dtype=float)
        js = self.journees(depart)
        T = js[0].nb_minutes - 1
        with self.verrou:
            maintenant = np.array([float((j.temps[min(m0, T), t] * w).sum()) for j in js])
            prevu = {h: np.array([float((j.predictions[min(m0 + h - config.HORIZON_PRED, T), t] * w).sum()) for j in js])
                     for h in HORIZONS}
            # Saturation de chaque tronçon maintenant (moyenne des journées simulées), pour la carte
            saturation = np.mean([j.route[min(m0, T), t] / self.R.t_libre[t] for j in js], axis=0)
            # Bouchon : on parcourt le trajet minute par minute ; chaque tronçon est pris à l'heure où on y entre
            seuil_sat = RR["seuils_saturation"][1]
            echant = []
            for j in js:
                for decalage in (0, 5, 10):
                    m = min(m0 + decalage, T)
                    reel, perte = 0.0, 0.0
                    for e, we in zip(t, w):
                        e = int(e)
                        route = float(j.route[min(int(m + reel), T), e])
                        if route >= seuil_sat * self.R.t_libre[e]:
                            perte += we * (route - self.R.t_libre[e])
                        reel += we * _temps_parcours(self.R, j, e, m + reel)
                    echant.append(perte >= RR["bouchon_perte_min"])
        return {"maintenant_min": float(maintenant.mean()),
                "ratio": {h: float(prevu[h].mean() / maintenant.mean()) for h in HORIZONS},
                "proba_bouchon": float(np.mean(echant)),
                "saturation": saturation,
                "libre_min": float((self.R.t_libre[t] * w).sum())}

    def trafic_carte(self, troncons, saturation, points=None, sections=()):
        """Portions encombrées à colorer sur la carte : [{niveau 1..3, ratio, source, points}].
        Modèle : tronçons OSM consécutifs de même niveau fusionnés. TomTom (trafic en direct) : sections TRAFFIC
        de l'itinéraire, dessinées par-dessus. Les portions fluides (niveau 0) ne sont pas envoyées."""
        s1, s2, s3 = RR["seuils_saturation"]
        out = []
        for e, r in zip(troncons, saturation):
            niveau = 0 if r < s1 else 1 if r < s2 else 2 if r < s3 else 3
            if niveau == 0:
                continue
            geo = [[round(la, 6), round(lo, 6)] for la, lo in self.R.geometries[int(e)]]
            prec = out[-1] if out else None
            if prec and prec["niveau"] == niveau and prec["_fin"] == int(self.R.u[e]):
                prec["points"] += geo[1:]
                prec["ratio"] = max(prec["ratio"], round(float(r), 2))
            else:
                out.append({"niveau": niveau, "ratio": round(float(r), 2), "source": "modele", "points": geo})
            out[-1]["_fin"] = int(self.R.v[e])
        for x in out:
            x.pop("_fin")
        for s in sections:
            if s.get("simpleCategory") not in ("JAM", "ROAD_CLOSURE") or not points:
                continue
            i, k = s.get("startPointIndex", 0), s.get("endPointIndex", 0)
            if k <= i or i >= len(points):
                continue
            mag = s.get("magnitudeOfDelay", 0) or 0
            niveau = 3 if s.get("simpleCategory") == "ROAD_CLOSURE" or mag == 3 else 2 if mag in (2, 4) else 1
            out.append({"niveau": niveau, "ratio": None, "source": "tomtom",
                        "points": [[round(la, 6), round(lo, 6)] for la, lo in points[i:k + 1]]})
        return out

    # ------------------------------------------------------------ risque
    def _controle_proche(self, lat, lon):
        n, d = self.R.noeud_proche(lat, lon)
        return self.R.controle[n]["type"] if d <= RR["rayon_carrefour_m"] else "aucun_osm"

    def evaluer_risque(self, troncons, points, instructions=None, sections=(), incidents=(), pluie=None, fractions=None):
        ps = config.SECURITE
        fr = dict(zip(range(len(troncons)), fractions or [1.0] * len(troncons)))
        raisons, manoeuvre_pts, gauches_sans_feu = [], 0.0, 0

        def ajouter(typ, pts, detail, lat=None, lon=None, manoeuvre=False):
            nonlocal manoeuvre_pts
            raisons.append({"type": typ, "points": round(float(pts), 2), "detail": detail, "lat": lat, "lon": lon})
            if manoeuvre:
                manoeuvre_pts += pts

        if instructions is not None:          # tracé TomTom / ORS : manoeuvres données par les instructions
            for ins in instructions:
                cat = ins.get("categorie")
                if cat not in ("gauche", "droite", "demi_tour", "rond_point"):
                    continue
                ctrl = self._controle_proche(ins["lat"], ins["lon"])
                if cat == "droite":
                    ajouter("virage_droite", ps["droite"], "Virage à droite", ins["lat"], ins["lon"], True)
                elif cat == "gauche" and ctrl == "feu":
                    ajouter("virage_gauche_feu", ps["gauche_feu"], "Virage à gauche au feu", ins["lat"], ins["lon"], True)
                elif cat == "gauche":
                    gauches_sans_feu += 1
                    ajouter("virage_gauche_sans_feu", ps["gauche_sans_feu"],
                            "Virage à gauche sans feu : on coupe le flux d'en face", ins["lat"], ins["lon"], True)
                elif cat == "demi_tour":
                    ajouter("demi_tour", RR["demi_tour"], "Demi-tour", ins["lat"], ins["lon"], True)
                else:
                    ajouter("rond_point", RR["rond_point"], "Entrée de rond-point (céder le passage)",
                            ins["lat"], ins["lon"], True)
                if ctrl == "stop" and cat != "rond_point":
                    ajouter("sortie_stop", ps["sortie_stop"], "Redémarrage à un stop", ins["lat"], ins["lon"], True)
        else:                                 # itinéraire IA : manoeuvres sur la géométrie OSM
            for a, b in zip(troncons, troncons[1:]):
                if self.R.v[a] != self.R.u[b]:
                    continue
                typ, _, r = self.R.manoeuvre(a, b)
                if r <= 0:
                    continue
                lat, lon = self.R.coords[int(self.R.v[a])]
                sans_feu = typ in ("à gauche", "demi-tour") and self.R.controle[int(self.R.v[a])]["type"] != "feu"
                gauches_sans_feu += sans_feu
                detail = f"Virage {typ}" + (" sans feu : on coupe le flux d'en face" if sans_feu else "")
                if self.R.type_arrivee[a] == 2:
                    detail += " (après un stop / cédez-le-passage)"
                ajouter("virage" if not sans_feu else "virage_gauche_sans_feu", r, detail, lat, lon, True)

        km_axe = sum(self.R.longueur[e] * fr[i] for i, e in enumerate(troncons)
                     if self.R.troncons[e]["classe"] in RR["classes_axe"]) / 1000
        if km_axe > 0:
            ajouter("grands_axes", RR["axe_par_km"] * km_axe, f"{km_axe:.1f} km sur routes nationales / primaires")

        for s in sections:
            cat, mag = s.get("simpleCategory"), s.get("magnitudeOfDelay", 0) or 0
            i = min(s.get("startPointIndex", 0), len(points) - 1)
            lat, lon = points[i]
            if cat == "JAM":
                grave = mag >= 3
                ajouter("bouchon", RR["bouchon_grave"] if grave else RR["bouchon"],
                        f"Bouchon signalé (+{s.get('delayInSeconds', 0) // 60} min)", lat, lon)
            elif cat == "ROAD_WORK":
                ajouter("travaux", RR["travaux"], "Travaux sur la chaussée", lat, lon)
            elif cat == "ROAD_CLOSURE":
                ajouter("fermeture", RR["bouchon_grave"], "Route fermée sur une partie du trajet", lat, lon)

        for inc in incidents:
            try:
                d = self.corr.distance_au_trace(points, inc["geometry"])
            except (KeyError, ValueError, TypeError):
                continue
            if d > RR["distance_incident_m"]:
                continue
            p = inc.get("properties", {})
            accident = p.get("iconCategory") == 1
            ev = (p.get("events") or [{}])[0].get("description", "incident")
            lieu = " ".join(x for x in (p.get("from"), p.get("to")) if x)
            lo, la = (inc["geometry"]["coordinates"] if inc["geometry"]["type"] == "Point"
                      else inc["geometry"]["coordinates"][0])
            ajouter("accident" if accident else "incident", RR["accident"] if accident else RR["incident"],
                    f"{ev}{' (' + lieu + ')' if lieu else ''}", la, lo)

        if pluie is not None and pluie >= RR["pluie_mm_h"] and manoeuvre_pts > 0:
            ajouter("pluie", manoeuvre_pts * (RR["facteur_pluie"] - 1),
                    f"Pluie ({pluie:.1f} mm/h) : chaussée glissante, manoeuvres plus risquées")

        total = sum(r["points"] for r in raisons)
        km = max(sum(self.R.longueur[e] * fr[i] for i, e in enumerate(troncons)) / 1000, distance_trace(points) / 1000, 0.1)
        par10 = 10 * total / km
        s1, s2 = RR["seuils_par_10km"]
        niveau = "faible" if par10 < s1 else "moyen" if par10 < s2 else "eleve"
        raisons.sort(key=lambda r: -r["points"])
        return {"points": round(total, 1), "par_10km": round(par10, 2), "niveau": niveau, "raisons": raisons,
                "gauches_sans_feu": int(gauches_sans_feu)}

    # ------------------------------------------------------------ itinéraires externes
    def _tomtom(self, o, d, depart, est_maintenant):
        rep = tomtom.calculer_itineraire(o, d, None if est_maintenant else depart, alternatives=2)
        out = []
        for k, r in enumerate(rep.get("routes", [])[:3]):
            pts = [(p["latitude"], p["longitude"]) for leg in r["legs"] for p in leg["points"]]
            s = r["summary"]
            instr = []
            for ins in r.get("guidance", {}).get("instructions", []):
                cat, texte = MANOEUVRES_TOMTOM.get(ins.get("maneuver"), (None, "Continuez"))
                rue = ins.get("street") or " ".join(ins.get("roadNumbers", []))
                instr.append({"categorie": cat, "texte": texte + (f" sur {rue}" if rue and cat else ""),
                              "lat": ins["point"]["latitude"], "lon": ins["point"]["longitude"],
                              "distance_m": ins.get("routeOffsetInMeters", 0), "manoeuvre": ins.get("maneuver")})
            out.append({"id": f"tomtom_{k}", "nom": f"Itinéraire {k + 1}", "source": "Trafic en direct",
                        "points": pts, "distance_m": s["lengthInMeters"], "duree_trafic_s": s["travelTimeInSeconds"],
                        "retard_s": s.get("trafficDelayInSeconds", 0),
                        "duree_libre_s": s.get("noTrafficTravelTimeInSeconds"), "instructions": instr,
                        "sections": [x for x in r.get("sections", []) if x.get("sectionType") == "TRAFFIC"]})
        return out

    def _ors(self, o, d):
        out = []
        for k, r in enumerate(ors.itineraires(o, d)[:3]):
            instr = [{"categorie": TYPES_ORS.get(i["type_ors"]), "texte": i["texte"], "lat": i["lat"], "lon": i["lon"],
                      "distance_m": None, "manoeuvre": i["type_ors"]} for i in r["instructions"]]
            out.append({"id": f"ors_{k}", "nom": f"Itinéraire {k + 1}", "source": "Sans trafic en direct",
                        "points": r["points"], "distance_m": r["distance_m"], "duree_trafic_s": None, "retard_s": None,
                        "duree_libre_s": r["duree_s"], "instructions": instr, "sections": []})
        return out

    # ------------------------------------------------------------ itinéraire IA
    def _politique_ia(self):
        if self.agent is not None:
            return self.agent, "trafic prévu et risque"
        # Libellés affichés dans l'appli : pas de nom de modèle (D3QN, ANN, Dijkstra) côté utilisateur
        return DijkstraRecalcul("predit" if self.ann is not None else "actuel"), "calcul de secours sur le trafic prévu"

    def itineraire_ia(self, o, d, depart, profil, est_maintenant=True):
        pol, methode = self._politique_ia()
        g = self.graines(depart)[0]
        with self.verrou:
            r = executer_episode(self.env, pol, o, d, self._minute(depart) / 60, g,
                                 poids_risque=config.PROFILS[profil])
        t = r["troncons"]
        pts = []
        for e in t:
            geo = self.R.geometries[e]
            pts += geo if not pts else geo[1:]
        instr = [{"categorie": None, "texte": "Départ", "lat": pts[0][0], "lon": pts[0][1], "distance_m": 0,
                  "manoeuvre": "DEPART"}]
        cumul = 0.0
        for a, b in zip(t, t[1:]):
            cumul += self.R.longueur[a]
            typ = self.R.manoeuvre(a, b)[0]
            if typ in ("à gauche", "à droite", "demi-tour"):
                nom = self.R.troncons[b]["nom"] or self.R.troncons[b]["ref"]
                lat, lon = self.R.coords[int(self.R.v[a])]
                texte = {"à gauche": "Tournez à gauche", "à droite": "Tournez à droite", "demi-tour": "Faites demi-tour"}[typ]
                instr.append({"categorie": None, "texte": texte + (f" sur {nom}" if nom else ""), "lat": lat, "lon": lon,
                              "distance_m": round(cumul), "manoeuvre": typ})
        instr.append({"categorie": None, "texte": "Vous êtes arrivé", "lat": pts[-1][0], "lon": pts[-1][1],
                      "distance_m": round(cumul + self.R.longueur[t[-1]]), "manoeuvre": "ARRIVE"})
        # Durée réelle du tracé IA : TomTom sur le tracé imposé (1 appel), sinon Traffic Flow, sinon recalage
        duree_trafic, retard, source = None, None, None
        try:
            s = tomtom.temps_trace_impose(pts, None if est_maintenant else depart)
            duree_trafic, retard, source = s["travelTimeInSeconds"], s.get("trafficDelayInSeconds"), "TomTom (tracé IA imposé)"
        except (QuotaDepasse, tomtom.ErreurTomTom, KeyError, IndexError):
            duree_trafic = self._trafic_flux(t, pts)
            source = "TomTom Traffic Flow" if duree_trafic else None
        return {"id": "ia", "nom": "Itinéraire IA", "source": f"Notre IA ({methode})", "points": pts,
                "distance_m": float(self.R.longueur[t].sum()), "duree_trafic_s": duree_trafic, "retard_s": retard,
                "source_duree": source,
                "duree_libre_s": float(self.R.t_libre[t].sum() * 60), "instructions": instr, "sections": [],
                "troncons": t, "arrive": r["arrive"]}

    def _trafic_flux(self, troncons, pts):
        """Durée avec le trafic réel estimée par Traffic Flow Segment Data en quelques points du tracé :
        temps libre x (temps actuel / temps fluide) moyen + attentes aux carrefours. None si indisponible."""
        n = config.API["points_flux_ia"]
        if getattr(self, "flux_desactive", False):
            return None
        rapports, echecs = [], 0
        for k in range(n):
            lat, lon = pts[int((k + 0.5) / n * (len(pts) - 1))]
            try:
                f = tomtom.flux_segment(lat, lon)
            except QuotaDepasse:
                return None
            except tomtom.ErreurTomTom:      # point non couvert par TomTom : on passe au suivant
                echecs += 1
                continue
            if f.get("currentTravelTime") and f.get("freeFlowTravelTime"):
                rapports.append(f["currentTravelTime"] / f["freeFlowTravelTime"])
        if echecs == n:
            # Aucun point couvert (constaté en Tunisie, même sur l'autoroute A1 : « Point too far from nearest
            # existing segment ») : inutile de dépenser 3 appels par requête pendant le reste de la session
            self.flux_desactive = True
        if not rapports:
            return None
        t = np.asarray(troncons)
        return float((self.R.t_libre[t].sum() * np.mean(rapports) + self.R.delai_fixe[t].sum()) * 60)

    # ------------------------------------------------------------ point d'entrée
    def calculer(self, origine, destination, depart=None, profil="equilibre", arrivee_avant=None):
        if profil not in config.PROFILS:
            raise ErreurItineraire(f"profil inconnu : {profil} (rapide, equilibre, sur)")
        depart, est_maintenant = lire_depart(depart)
        limite = lire_heure_limite(arrivee_avant, depart)
        o, do = self.R.noeud_proche(*origine)
        d, dd = self.R.noeud_proche(*destination)
        if max(do, dd) > config.API["distance_max_accroche_m"]:
            raise ErreurItineraire("origine ou destination hors du Grand Tunis")
        if o == d:
            raise ErreurItineraire("origine et destination trop proches")
        avertissements = []
        try:
            routes = self._tomtom(origine, destination, depart, est_maintenant)
        except (QuotaDepasse, tomtom.ErreurTomTom) as exc:
            # Messages affichés dans l'appli : sans nom de fournisseur ; le détail technique va dans la console du serveur
            logging.warning("TomTom indisponible : %s", exc)
            avertissements.append("Trafic en direct indisponible : itinéraires calculés sans trafic")
            try:
                routes = self._ors(origine, destination)
            except (QuotaDepasse, ors.ErreurORS) as exc2:
                logging.warning("OpenRouteService indisponible : %s", exc2)
                avertissements.append("Service d'itinéraires indisponible")
                routes = []
        try:
            incidents = tomtom.incidents()
        except (QuotaDepasse, tomtom.ErreurTomTom) as exc:
            incidents = []
            logging.warning("Incidents TomTom indisponibles : %s", exc)
            avertissements.append("Incidents de circulation indisponibles")
        pluie = meteo.pluie_mm_h(depart)
        for r in routes:
            r["troncons"], r["couverture_osm"] = self.corr.troncons(r["points"])
            r["fractions"] = self.corr.fractions(r["points"], r["troncons"])
        try:
            ia = self.itineraire_ia(o, d, depart, profil, est_maintenant)
            ia["couverture_osm"] = 1.0
            routes.append(ia)
        except Exception as exc:   # l'IA ne doit jamais empêcher de répondre avec les itinéraires TomTom
            avertissements.append(f"itinéraire IA indisponible ({type(exc).__name__})")
        if not routes:
            raise ErreurItineraire("aucun itinéraire disponible (" + " ; ".join(avertissements) + ")")

        stats_par_route = {r["id"]: self.prevoir(r["troncons"], depart, r.get("fractions")) for r in routes}
        # Ancrage : rapport (durée TomTom réelle / durée du modèle) observé sur les itinéraires TomTom de la même
        # requête ; sert à mettre au niveau réel une durée qui n'a pas de mesure TomTom (itinéraire IA sans flux)
        ancres = [r["duree_trafic_s"] / (s["maintenant_min"] * 60) for r in routes
                  if r["duree_trafic_s"] and (s := stats_par_route[r["id"]]) and r["couverture_osm"] > 0.8]
        ancre = float(np.median(ancres)) if ancres else None
        for r in routes:
            stats = stats_par_route[r["id"]]
            base = r["duree_trafic_s"]
            r["source_duree"] = r.get("source_duree") or ("TomTom" if base else None)
            if base is None and stats and ancre is not None:
                base = stats["maintenant_min"] * 60 * ancre
                r["source_duree"] = "modèle recalé sur TomTom"
            elif base is None and stats:   # pas de TomTom du tout : congestion du modèle x temps libre ORS
                base = (r["duree_libre_s"] or stats["libre_min"] * 60) * stats["maintenant_min"] / max(stats["libre_min"], 1e-6)
                r["source_duree"] = "modèle (sans trafic réel)"
            r["duree_prevue_s"] = {str(h): round(base * stats["ratio"][h]) if stats else None for h in HORIZONS}
            r["duree_maintenant_s"] = round(base) if base else None
            proba = stats["proba_bouchon"] if stats else None
            if est_maintenant:   # bouchon signalé en direct sur le tracé : on y sera dans quelques minutes
                for s in r["sections"]:
                    if s.get("simpleCategory") == "JAM":
                        p = RR["proba_bouchon_signale"].get(s.get("magnitudeOfDelay", 0) or 0, 0.0)
                        proba = max(proba or 0.0, p)
            r["proba_bouchon"] = round(proba, 2) if proba is not None else None
            r["trafic"] = self.trafic_carte(r["troncons"], stats["saturation"], r["points"], r["sections"]) if stats \
                else self.trafic_carte([], [], r["points"], r["sections"])
            r["risque"] = self.evaluer_risque(r["troncons"], r["points"],
                                              None if r["id"] == "ia" else r["instructions"],
                                              r["sections"], incidents, pluie, r.get("fractions"))
            r["gauches_sans_feu"] = r["risque"]["gauches_sans_feu"]
            duree = r["duree_prevue_s"]["5"] or r["duree_maintenant_s"] or 0
            r["cout_profil"] = round(duree / 60 + config.PROFILS[profil] * r["risque"]["points"], 2)
            # Ponctualité : arrivée = départ + durée prévue par l'ANN (horizon 5 min), comparée à l'heure limite
            r.update(ponctualite(depart, duree or None, limite))
            r["polyline"] = [[round(la, 6), round(lo, 6)] for la, lo in r.pop("points")]
            r.pop("sections")
            r.pop("fractions", None)
        meilleur = min(routes, key=lambda r: r["cout_profil"])
        for r in routes:
            r["recommandee"] = r is meilleur
        return {"depart": depart.isoformat(timespec="minutes"), "profil": profil,
                "arrivee_avant": limite.isoformat(timespec="minutes") if limite else None,
                "poids_risque_min": config.PROFILS[profil], "pluie_mm_h": pluie, "itineraires": routes,
                "avertissements": avertissements,
                "explication": ("Durée prévue = durée actuelle (trafic en direct) x évolution prévue par notre modèle de trafic ;"
                                "recommandé = minimum de durée + poids x points de risque.")}

    def troncons_accident_simule(self, reste, demande):
        """Démo : tronçons bloqués par un accident simulé. demande = True : on en place un devant la voiture
        (à 30 % de la suite du trajet) ; liste : accident déjà placé, on garde ceux encore sur la suite du trajet."""
        if not demande:
            return []
        if isinstance(demande, (list, tuple)):
            sur_trajet = set(reste)
            return [int(e) for e in demande if int(e) in sur_trajet]
        debut, part = config.API["demo_accident_part"]
        n = len(reste)
        if n < 4:
            return []
        i0 = max(1, int(n * debut))
        return [int(e) for e in reste[i0:i0 + max(2, int(n * part))]]

    def suivre(self, troncons, position, depart=None, destination=None, profil="equilibre", chercher_alternative=False,
               incident_simule=None):
        """Re-vérification en route (appli, toutes les 3 min) : bouchon prévu sur la partie restante ?
        N'appelle TomTom que pour les incidents (1 appel / 10 min grâce au cache).
        Si destination est donnée, cherche aussi un chemin alternatif depuis la position actuelle, mais seulement
        quand un bouchon / incident est signalé ou que l'appli le demande (chercher_alternative) : chaque recherche
        recalcule les itinéraires (appels TomTom), on ne la fait donc pas à chaque vérification."""
        depart, _ = lire_depart(depart)
        if not troncons:
            raise ErreurItineraire("aucun tronçon à suivre")
        n, _ = self.R.noeud_proche(*position)
        idx = next((i for i, e in enumerate(troncons) if int(self.R.u[e]) == n or int(self.R.v[e]) == n), 0)
        reste = [int(e) for e in troncons[idx:]]
        stats = self.prevoir(reste, depart)
        alertes = []
        bloques = self.troncons_accident_simule(reste, incident_simule)
        if bloques:
            km = float(self.R.longueur[bloques].sum()) / 1000
            alertes.append(f"Accident simulé (démo) sur votre route : circulation bloquée sur {km:.1f} km "
                           f"(+{config.API['demo_accident_retard_min']} min)")
            stats["saturation"] = stats["saturation"].copy()
            stats["saturation"][[reste.index(e) for e in bloques]] = 5.0     # niveau « bloqué » sur la carte
        if stats["ratio"][15] > RR["seuil_bouchon"] or stats["proba_bouchon"] >= 0.5:
            alertes.append(f"Bouchon prévu sur la suite du trajet (x{stats['ratio'][15]:.2f} dans 15 min, "
                           f"probabilité {stats['proba_bouchon']:.0%})")
        try:
            pts = [p for e in reste for p in self.R.geometries[e]]
            for inc in tomtom.incidents():
                if self.corr.distance_au_trace(pts, inc["geometry"]) <= RR["distance_incident_m"]:
                    desc = ((inc.get("properties", {}).get("events") or [{}])[0]).get("description", "incident")
                    alertes.append(f"Incident sur votre route : {desc}")
        except (QuotaDepasse, tomtom.ErreurTomTom):
            pass
        alternative = None
        if destination is not None and (alertes or chercher_alternative):
            alternative = self.alternative(position, destination, reste, stats, depart, profil, bloques)
        return {"troncons_restants": len(reste), "minutes_restantes": round(stats["maintenant_min"], 1),
                "ratio_15min": round(stats["ratio"][15], 2), "proba_bouchon": round(stats["proba_bouchon"], 2),
                "trafic": self.trafic_carte(reste, stats["saturation"]), "incident_simule": bloques,
                "alerte": bool(alertes), "messages": alertes, "alternative": alternative}

    def alternative(self, position, destination, reste, stats_reste, depart, profil="equilibre", bloques=()):
        """Meilleur autre chemin depuis la position actuelle, s'il vaut la peine d'en changer.
        Les deux durées (suite du trajet actuel et alternative) viennent du même modèle de trafic, horizon 5 min,
        pour que la comparaison soit juste. Renvoie None si rien ne fait gagner assez de temps."""
        A = config.API
        try:
            res = self.calculer(position, destination, depart.isoformat(), profil)
        except ErreurItineraire:          # presque arrivé, hors zone, aucun itinéraire...
            return None
        retard = config.API["demo_accident_retard_min"]
        bloques = set(bloques)
        t_reste = stats_reste["maintenant_min"] * stats_reste["ratio"][5] + (retard if bloques & set(reste) else 0)
        actuel = set(reste)
        meilleur, t_meilleur = None, None
        for r in res["itineraires"]:
            if not r["troncons"]:
                continue
            communs = len(set(r["troncons"]) & actuel) / len(set(r["troncons"]))
            if communs > A["alternative_recouvrement_max"]:
                continue                  # c'est le trajet actuel (ou presque)
            s = self.prevoir(r["troncons"], depart)
            t = s["maintenant_min"] * s["ratio"][5] + (retard if bloques & set(r["troncons"]) else 0)
            if t_meilleur is None or t < t_meilleur:
                meilleur, t_meilleur = r, t
        if meilleur is None:
            return None
        gain = t_reste - t_meilleur
        if gain < A["alternative_gain_min"] or gain < A["alternative_gain_relatif"] * t_reste:
            return None
        return {"gain_min": round(gain, 1), "minutes": round(t_meilleur, 1), "minutes_actuel": round(t_reste, 1),
                "itineraire": meilleur}


def distance_trace(points):
    if len(points) < 2:
        return 0.0
    a = np.radians(np.asarray(points))
    dlat, dlon = np.diff(a[:, 0]), np.diff(a[:, 1])
    h = np.sin(dlat / 2) ** 2 + np.cos(a[:-1, 0]) * np.cos(a[1:, 0]) * np.sin(dlon / 2) ** 2
    return float(6_371_000 * 2 * np.arcsin(np.sqrt(h)).sum())
