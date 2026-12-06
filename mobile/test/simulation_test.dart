import 'package:flutter_test/flutter_test.dart';
import 'package:latlong2/latlong.dart';

import 'package:voitureautonome/simulation.dart';

void main() {
  // Tracé en L : ~1,1 km vers le nord puis ~0,9 km vers l'est
  const trace = [LatLng(36.80, 10.18), LatLng(36.81, 10.18), LatLng(36.81, 10.19)];

  test('vitesse moyenne : distance / durée, bornée, 40 km/h par défaut', () {
    expect(vitesseMoyenne(10000, 1000), closeTo(10, 1e-9));
    expect(vitesseMoyenne(10000, null), closeTo(40 / 3.6, 1e-9));
    expect(vitesseMoyenne(10000, 10), closeTo(110 / 3.6, 1e-9)); // durée absurde : plafonnée
  });

  test('position le long du tracé', () {
    final s = SimulateurTrajet(trace, vitesseMS: 10);
    expect(s.longueur, greaterThan(1900));
    expect(s.positionA(0), trace.first);
    expect(s.positionA(1e9), trace.last);
    final coude = s.positionA(const Distance().as(LengthUnit.Meter, trace[0], trace[1]));
    expect(coude.latitude, closeTo(36.81, 1e-6));
    expect(coude.longitude, closeTo(10.18, 1e-6));
  });

  test('avancer : accélération, pause, arrêt à l\'arrivée', () {
    final s = SimulateurTrajet(trace, vitesseMS: 10, acceleration: 5);
    s.avancer(const Duration(seconds: 2)); // 10 m/s x 5 x 2 s = 100 m
    expect(s.parcouru, closeTo(100, 1e-6));
    s.enPause = true;
    s.avancer(const Duration(seconds: 10));
    expect(s.parcouru, closeTo(100, 1e-6));
    s.enPause = false;
    s.avancer(const Duration(hours: 1));
    expect(s.termine, isTrue);
    expect(s.position, trace.last);
  });

  test('demarrer : petits pas réguliers (mouvement fluide)', () async {
    final s = SimulateurTrajet(trace, vitesseMS: 10, acceleration: 5); // 50 m/s
    final positions = <LatLng>[];
    final abo = s.flux.listen(positions.add);
    s.demarrer();
    await Future<void>.delayed(const Duration(milliseconds: 600));
    s.arreter();
    await abo.cancel();
    expect(positions.length, greaterThanOrEqualTo(6)); // ~20 positions par seconde
    const d = Distance();
    for (var i = 1; i < positions.length; i++) {
      expect(d.as(LengthUnit.Meter, positions[i - 1], positions[i]), lessThanOrEqualTo(12.6)); // <= 250 ms x 50 m/s
    }
    expect(s.parcouru, inInclusiveRange(15, 45)); // ~0,6 s x 50 m/s = 30 m : vitesse respectée
  });
}
