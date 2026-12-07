import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:voitureautonome/api.dart';
import 'package:voitureautonome/ecrans/navigation.dart';
import 'package:voitureautonome/ecrans/resultats.dart';
import 'package:voitureautonome/guidage.dart';
import 'package:voitureautonome/main.dart';
import 'package:voitureautonome/reglages.dart';

// Extrait d'une vraie réponse de POST /api/itineraires (Bab Bhar -> aéroport)
final reponseItineraires = {
  'profil': 'equilibre',
  'avertissements': [],
  'itineraires': [
    {
      'id': 'tomtom_0',
      'nom': 'Itinéraire 1',
      'source': 'TomTom (trafic en direct)',
      'distance_m': 8711,
      'duree_maintenant_s': 644,
      'duree_prevue_s': {'5': 644, '15': 700, '30': 760},
      'retard_s': 0,
      'proba_bouchon': 0.25,
      'gauches_sans_feu': 1,
      'recommandee': true,
      'polyline': [
        [36.79949, 10.18031],
        [36.8100, 10.1900],
        [36.8475, 10.2175],
      ],
      'troncons': [10, 11, 12],
      'instructions': [
        {'texte': 'Départ', 'lat': 36.79949, 'lon': 10.18031, 'distance_m': 0},
        {'texte': 'Tournez à gauche sur Avenue Mohamed V', 'lat': 36.8100, 'lon': 10.1900, 'distance_m': 1400},
        {'texte': 'Vous êtes arrivé', 'lat': 36.8475, 'lon': 10.2175, 'distance_m': 8711},
      ],
      'risque': {
        'niveau': 'moyen',
        'points': 5.8,
        'raisons': [
          {'type': 'virage_gauche_sans_feu', 'points': 3.0, 'detail': 'Virage à gauche sans feu', 'lat': 36.81, 'lon': 10.19},
          {'type': 'grands_axes', 'points': 0.82, 'detail': '2.7 km sur routes nationales', 'lat': null, 'lon': null},
        ],
      },
    },
  ],
};

void main() {
  test('URL du serveur normalisée (http, port 5000, sans / final)', () {
    expect(ApiClient.normaliserUrl('192.168.1.20'), 'http://192.168.1.20:5000');
    expect(ApiClient.normaliserUrl('http://192.168.1.20:8000/'), 'http://192.168.1.20:8000');
    expect(ApiClient.normaliserUrl(' http://10.0.0.5 '), 'http://10.0.0.5:5000');
  });

  test('lecture de la réponse /api/itineraires', () async {
    final client = MockClient((req) async {
      expect(req.url.path, '/api/itineraires');
      final corps = jsonDecode(req.body) as Map<String, dynamic>;
      expect(corps['profil'], 'sur');
      return http.Response.bytes(utf8.encode(jsonEncode(reponseItineraires)), 200,
          headers: {'content-type': 'application/json'});
    });
    final r = await ApiClient('http://pc:5000', client: client)
        .itineraires(const LatLng(36.7995, 10.1797), const LatLng(36.8478, 10.2179), 'sur');
    final it = r.itineraires.single;
    expect(it.recommandee, isTrue);
    expect(it.points, hasLength(3));
    expect(it.dureePrevueS['15'], 700);
    expect(it.niveauRisque, 'moyen');
    expect(it.raisons.first.position, isNotNull);
    expect(it.raisons.last.position, isNull);
    expect(it.instructions[1].texte, contains('gauche'));
  });

  test('messages d\'erreur en français (quota, hors zone)', () async {
    final quota = MockClient((_) async => http.Response('{"erreur": "quota journalier atteint (tomtom)"}', 503));
    await expectLater(ApiClient('http://pc', client: quota).lieux('Bab Bhar'),
        throwsA(isA<ApiException>().having((e) => e.message, 'message', contains('Quota'))));
    final hors = MockClient((_) async => http.Response('{"erreur": "origine ou destination hors du Grand Tunis"}', 400));
    await expectLater(
        ApiClient('http://pc', client: hors).itineraires(const LatLng(0, 0), const LatLng(1, 1), 'rapide'),
        throwsA(isA<ApiException>().having((e) => e.message, 'message', contains('hors du Grand Tunis'))));
  });

  test('suivi en route : chemin alternatif demandé et lu', () async {
    final client = MockClient((req) async {
      expect(req.url.path, '/api/suivi');
      final corps = jsonDecode(req.body) as Map<String, dynamic>;
      expect(corps['alternative'], isTrue);
      expect(corps['profil'], 'sur');
      expect(corps['destination'], {'lat': 36.8478, 'lon': 10.2179});
      final it = Map<String, dynamic>.from((reponseItineraires['itineraires'] as List)[0] as Map)
        ..addAll({'id': 'tomtom_1', 'nom': 'Itinéraire 2'});
      return http.Response.bytes(
          utf8.encode(jsonEncode({
            'alerte': true,
            'messages': ['Bouchon prévu sur la suite du trajet'],
            'minutes_restantes': 18.0,
            'alternative': {'gain_min': 6.5, 'minutes': 11.5, 'minutes_actuel': 18.0, 'itineraire': it},
          })),
          200);
    });
    final s = await ApiClient('http://pc', client: client).suivi([10, 11], const LatLng(36.80, 10.18),
        destination: const LatLng(36.8478, 10.2179), profil: 'sur', alternative: true);
    expect(s.alerte, isTrue);
    expect(s.alternative!.gainMin, 6.5);
    expect(s.alternative!.itineraire.nom, 'Itinéraire 2');
    expect(s.alternative!.itineraire.points, hasLength(3));
    // Ancien serveur ou pas de destination : pas d'alternative, champs non envoyés
    final simple = MockClient((req) async {
      expect((jsonDecode(req.body) as Map).containsKey('destination'), isFalse);
      return http.Response('{"alerte": false, "messages": []}', 200);
    });
    expect((await ApiClient('http://pc', client: simple).suivi([1], const LatLng(0, 0))).alternative, isNull);
  });

  test('guidage : distance parcourue et prochaine instruction', () {
    final it = Itineraire.fromJson((reponseItineraires['itineraires'] as List)[0] as Map<String, dynamic>);
    final g = Guidage(it.points, it.instructions);
    final e = g.mettreAJour(const LatLng(36.805, 10.185)); // entre le départ et le virage
    expect(e.prochaine?.texte, contains('gauche'));
    expect(e.distanceProchaine, greaterThan(0));
    expect(e.ecart, lessThan(200));
    final fin = g.mettreAJour(const LatLng(36.8475, 10.2175));
    expect(fin.arrive, isTrue);
  });

  test('formats', () {
    expect(formatDuree(644), '11 min');
    expect(formatDuree(3900), '1 h 05');
    expect(formatDistance(8711), '8,7 km');
    expect(libelleRisque('eleve'), 'Risque élevé');
  });

  test('« Arriver avant » envoyé au serveur et ponctualité lue', () async {
    final client = MockClient((req) async {
      final corps = jsonDecode(req.body) as Map<String, dynamic>;
      expect(corps['arrivee_avant'], '08:20');
      final it = Map<String, dynamic>.from((reponseItineraires['itineraires'] as List)[0] as Map);
      it.addAll({'arrivee_prevue': '2026-12-07T08:11+01:00', 'a_l_heure': true, 'retard_min': 0, 'marge_min': 9});
      final retard = Map<String, dynamic>.from(it)
        ..addAll({'id': 'ia', 'a_l_heure': false, 'retard_min': 7, 'marge_min': 0, 'recommandee': false});
      return http.Response.bytes(
          utf8.encode(jsonEncode({...reponseItineraires, 'arrivee_avant': '2026-12-07T08:20+01:00', 'itineraires': [it, retard]})),
          200);
    });
    final r = await ApiClient('http://pc:5000', client: client)
        .itineraires(const LatLng(36.7995, 10.1797), const LatLng(36.8478, 10.2179), 'sur', arriveeAvant: '08:20');
    expect(formatHeure(r.arriveeAvant), '08:20');
    expect(formatHeure(r.itineraires[0].arriveePrevue), '08:11');
    expect(libellePonctualite(r.itineraires[0]), 'À l\'heure');
    expect(libellePonctualite(r.itineraires[1]), 'En retard de 7 min');
    // Sans heure limite : pas de champ envoyé, pas de badge
    final sans = MockClient((req) async {
      expect((jsonDecode(req.body) as Map).containsKey('arrivee_avant'), isFalse);
      return http.Response.bytes(utf8.encode(jsonEncode(reponseItineraires)), 200);
    });
    final r2 = await ApiClient('http://pc', client: sans).itineraires(const LatLng(0, 0), const LatLng(1, 1), 'rapide');
    expect(libellePonctualite(r2.itineraires.single), isNull);
  });

  testWidgets('écran de recherche puis carte d\'itinéraire', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final reglages = await Reglages.charger();
    await tester.pumpWidget(VoitureAutonomeApp(reglages: reglages));
    expect(find.text('Itinéraires Grand Tunis'), findsOneWidget);
    expect(find.text('Départ'), findsOneWidget);
    final bouton = tester.widget<FilledButton>(find.byKey(const Key('bouton_calculer')));
    expect(bouton.onPressed, isNull); // départ et arrivée vides
    await tester.scrollUntilVisible(find.byKey(const Key('demo_heure_pointe')), 200, scrollable: find.byType(Scrollable).first);
    expect(find.text('Démo heure de pointe'), findsOneWidget);
    await tester.tap(find.byKey(const Key('demo_heure_pointe')));
    await tester.pump();
    expect(find.textContaining('à 8 h 00'), findsOneWidget);
    await tester.scrollUntilVisible(find.textContaining('Exemple'), 200, scrollable: find.byType(Scrollable).first);
    await tester.tap(find.textContaining('Exemple'));
    await tester.pump();
    expect(tester.widget<FilledButton>(find.byKey(const Key('bouton_calculer'))).onPressed, isNotNull);

    final it = Itineraire.fromJson((reponseItineraires['itineraires'] as List)[0] as Map<String, dynamic>);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: CarteItineraire(
              itineraire: it, couleur: Colors.blue, choisi: true, onChoisir: () {}, onDemarrer: () {}, onSimuler: () {}),
        ),
      ),
    ));
    expect(find.text('Recommandé'), findsOneWidget);
    expect(find.text('Risque moyen'), findsOneWidget);
    expect(find.text('11 min'), findsOneWidget);
    expect(find.textContaining('Bouchon : 25 %'), findsOneWidget);
    expect(find.byKey(const Key('bouton_simuler')), findsOneWidget); // mode démo
    expect(find.byKey(const Key('badge_ponctualite')), findsNothing); // pas d'heure limite demandée

    final enRetard = Itineraire.fromJson({
      ...((reponseItineraires['itineraires'] as List)[0] as Map<String, dynamic>),
      'arrivee_prevue': '2026-12-07T08:31+01:00',
      'a_l_heure': false,
      'retard_min': 11,
    });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: CarteItineraire(itineraire: enRetard, couleur: Colors.blue, choisi: true, onChoisir: () {}, onDemarrer: () {}),
        ),
      ),
    ));
    expect(find.text('En retard de 11 min'), findsOneWidget);
    expect(find.text('Arrivée prévue : 08:31'), findsOneWidget);
  });

  test('saturation : portions lues (itinéraire et suivi), heure simulée envoyée', () async {
    final it = Itineraire.fromJson({
      ...((reponseItineraires['itineraires'] as List)[0] as Map<String, dynamic>),
      'trafic': [
        {'niveau': 2, 'ratio': 1.9, 'source': 'modele', 'points': [[36.80, 10.18], [36.81, 10.19]]},
        {'niveau': 3, 'ratio': null, 'source': 'tomtom', 'points': [[36.81, 10.19], [36.82, 10.20], [36.83, 10.21]]},
        {'niveau': 1, 'points': [[36.83, 10.21]]}, // un seul point : ignorée
      ],
    });
    expect(it.trafic.map((p) => p.niveau), [2, 3]);
    expect(it.trafic[1].source, 'tomtom');
    expect(it.trafic[1].points, hasLength(3));
    expect(Itineraire.fromJson((reponseItineraires['itineraires'] as List)[0] as Map<String, dynamic>).trafic, isEmpty);
    expect(polylignesTrafic(it.trafic).map((p) => p.color), [couleurSaturation(2), couleurSaturation(3)]);

    final heure = DateTime.utc(2026, 12, 7, 7, 30);
    final client = MockClient((req) async {
      final corps = jsonDecode(req.body) as Map;
      expect(corps['depart'], '2026-12-07T07:30');
      expect(corps['incident_simule'], isTrue);
      return http.Response(
          jsonEncode({
            'alerte': false,
            'messages': [],
            'proba_bouchon': 0.42,
            'incident_simule': [7, 8],
            'trafic': [
              {'niveau': 1, 'points': [[36.8, 10.18], [36.81, 10.19]]}
            ],
          }),
          200);
    });
    final s = await ApiClient('http://pc', client: client).suivi([1], const LatLng(36.8, 10.18), heure: heure, incidentSimule: true);
    expect(s.probaBouchon, 0.42);
    expect(s.trafic.single.niveau, 1);
    expect(s.incidentSimule, [7, 8]);
    // Démo heure de pointe : prochain jour ouvré à 8 h 00
    expect(prochaineHeurePointe(DateTime(2026, 12, 7, 6, 30)), DateTime(2026, 12, 7, 8)); // lundi avant 8 h
    expect(prochaineHeurePointe(DateTime(2026, 12, 7, 14)), DateTime(2026, 12, 8, 8)); // lundi après-midi
    expect(prochaineHeurePointe(DateTime(2026, 12, 11, 17)), DateTime(2026, 12, 14, 8)); // vendredi -> lundi
    expect(heureTunis(DateTime(2026, 12, 8, 8)), '2026-12-08T08:00');
  });

  testWidgets('chemin plus rapide : bascule automatique après le compte à rebours', (tester) async {
    final it = Itineraire.fromJson((reponseItineraires['itineraires'] as List)[0] as Map<String, dynamic>);
    final alt = Alternative(gainMin: 5, minutes: 12, minutesActuel: 17, itineraire: it);
    Future<bool?>? reponse;
    await tester.pumpWidget(MaterialApp(
      home: Builder(
        builder: (c) => TextButton(
          onPressed: () => reponse = showDialog<bool>(context: c, builder: (_) => DialogueAlternative(alt: alt, secondes: 3)),
          child: const Text('ouvrir'),
        ),
      ),
    ));
    await tester.tap(find.text('ouvrir'));
    await tester.pump();
    expect(find.text('Changement automatique dans 3 s'), findsOneWidget);
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Changement automatique dans 2 s'), findsOneWidget);
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('dialogue_alternative')), findsNothing);
    expect(await reponse, isTrue);

    // Le conducteur garde son trajet : réponse false, pas de bascule
    await tester.tap(find.text('ouvrir'));
    await tester.pump();
    await tester.tap(find.text('Garder mon trajet'));
    await tester.pumpAndSettle();
    expect(await reponse, isFalse);
    await tester.pump(const Duration(seconds: 5));
  });
}
