// Mode démo : une voiture virtuelle avance le long du tracé et remplace le GPS du téléphone.
// Pur Dart (testable sans téléphone) : avancer() fait progresser la voiture, demarrer() l'anime avec un minuteur.
import 'dart:async';

import 'package:latlong2/latlong.dart';

/// Facteurs d'accélération proposés dans l'écran de guidage (x1 = temps réel).
const accelerations = [1, 5, 10];

/// Vitesse moyenne prévue du trajet (m/s) : distance / durée annoncée, bornée ; 40 km/h si la durée manque.
double vitesseMoyenne(double distanceM, int? dureeS) {
  if (dureeS == null || dureeS <= 0 || distanceM <= 0) return 40 / 3.6;
  return (distanceM / dureeS).clamp(10 / 3.6, 110 / 3.6).toDouble();
}

class SimulateurTrajet {
  SimulateurTrajet(this.points, {required this.vitesseMS, this.acceleration = 5, this.pas = const Duration(milliseconds: 50)})
      : assert(points.length >= 2) {
    _cumul = [0];
    for (var i = 1; i < points.length; i++) {
      _cumul.add(_cumul.last + _distance.as(LengthUnit.Meter, points[i - 1], points[i]));
    }
  }

  final List<LatLng> points;
  final double vitesseMS; // vitesse réelle simulée
  int acceleration; // la voiture va `acceleration` fois plus vite que le temps réel
  final Duration pas; // intervalle entre deux positions émises (50 ms : 20 images/s, mouvement fluide)
  bool enPause = false;
  double parcouru = 0; // mètres depuis le départ

  static const Distance _distance = Distance();
  late final List<double> _cumul;
  final _flux = StreamController<LatLng>.broadcast();
  Timer? _minuteur;
  final _chrono = Stopwatch();

  double get longueur => _cumul.last;
  bool get termine => parcouru >= longueur;
  Stream<LatLng> get flux => _flux.stream;
  LatLng get position => positionA(parcouru);

  /// Point du tracé situé à `distance` mètres du départ (interpolation linéaire sur le segment).
  LatLng positionA(double distance) {
    if (distance <= 0) return points.first;
    if (distance >= longueur) return points.last;
    var i = 1;
    while (_cumul[i] < distance) {
      i++;
    }
    final l = _cumul[i] - _cumul[i - 1];
    final t = l == 0 ? 0.0 : (distance - _cumul[i - 1]) / l;
    final a = points[i - 1], b = points[i];
    return LatLng(a.latitude + t * (b.latitude - a.latitude), a.longitude + t * (b.longitude - a.longitude));
  }

  /// Fait avancer la voiture de `duree` (temps de l'appli, multiplié par l'accélération) et renvoie sa position.
  LatLng avancer(Duration duree) {
    if (!enPause && !termine) {
      parcouru = (parcouru + vitesseMS * acceleration * duree.inMilliseconds / 1000).clamp(0.0, longueur).toDouble();
    }
    return position;
  }

  /// Émet la position de départ, puis une nouvelle position à chaque pas jusqu'à l'arrivée.
  /// La voiture avance du temps réellement écoulé depuis le pas précédent (un minuteur n'est jamais tout à
  /// fait régulier) : vitesse constante à l'écran. Écart plafonné à 250 ms (appli mise en arrière-plan).
  void demarrer() {
    _minuteur?.cancel();
    _flux.add(position);
    _chrono
      ..reset()
      ..start();
    _minuteur = Timer.periodic(pas, (_) {
      final ecoule = _chrono.elapsed;
      _chrono
        ..reset()
        ..start();
      if (enPause) return;
      _flux.add(avancer(ecoule > const Duration(milliseconds: 250) ? const Duration(milliseconds: 250) : ecoule));
      if (termine) _minuteur?.cancel();
    });
  }

  void arreter() {
    _minuteur?.cancel();
    _chrono.stop();
    _flux.close();
  }
}
