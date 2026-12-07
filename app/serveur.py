"""Serveur de l'API d'itinéraires sur le réseau réel du Grand Tunis (voir app/api_osm.py pour les routes).

Usage : python -m app.serveur [--hote 0.0.0.0] [--port 5000] [--sans-modeles]   puis http://localhost:5000/api/sante
"""
import argparse
import threading

from flask import Flask

import config

app = Flask(__name__, static_folder=None)


def initialiser_osm(modeles=True):
    from app.api_osm import charger_service, creer_blueprint
    service = charger_service(modeles)
    app.register_blueprint(creer_blueprint(service))
    threading.Thread(target=service.prechauffer, daemon=True).start()   # journées simulées du jour
    return service


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["osm"], default="osm", help="réseau réel du Grand Tunis (seule source servie)")
    ap.add_argument("--hote", default="127.0.0.1", help="0.0.0.0 pour être joignable depuis le réseau local")
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--sans-modeles", action="store_true", help="sans ANN ni agent entraînés (repli GPS)")
    args = ap.parse_args()
    config.choisir_source("osm")
    initialiser_osm(not args.sans_modeles)
    app.run(host=args.hote, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
