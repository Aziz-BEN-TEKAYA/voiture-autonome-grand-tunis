// Écran 3 : suivi en route. Position GPS sur la carte, prochaine instruction, re-vérification toutes les
// 3 minutes (/api/suivi) avec alerte si un bouchon est prévu ; ou ouverture d'une appli de navigation.
// Saturation : la carte colore les portions denses / saturées / bloquées de la suite du trajet, mises à jour à
// chaque vérification. Chemin dynamique : à chaque vérification (et sur le bouton « actualiser »), le serveur cherche
// un autre chemin depuis la position actuelle ; s'il fait gagner au moins 3 min, l'appli le propose et bascule
// automatiquement dessus au bout de 10 s si le conducteur ne répond pas (il peut garder son trajet).
// Mode démo (demo: true) : une voiture virtuelle suit le tracé à la place du GPS (voir simulation.dart) ; l'heure du
// trafic avance avec elle (heure simulée envoyée au serveur), on voit donc le trafic évoluer pendant le trajet.
import 'dart:async';

import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api.dart';
import '../guidage.dart';
import '../position.dart';
import '../reglages.dart';
import '../simulation.dart';
import 'resultats.dart' show LegendeTrafic, attributionOsm, coucheOsm, polylignesTrafic;

const periodeVerification = Duration(minutes: 3);
const delaiBasculeAuto = 10; // secondes avant de prendre automatiquement le chemin plus rapide

IconData iconeInstruction(String? texte) {
  final t = (texte ?? '').toLowerCase();
  if (t.contains('arriv')) return Icons.flag;
  if (t.contains('rond-point')) return Icons.roundabout_right;
  if (t.contains('demi-tour')) return Icons.u_turn_left;
  if (t.contains('légèrement à gauche') || t.contains('serrez à gauche')) return Icons.turn_slight_left;
  if (t.contains('légèrement à droite') || t.contains('serrez à droite')) return Icons.turn_slight_right;
  if (t.contains('gauche')) return Icons.turn_left;
  if (t.contains('droite')) return Icons.turn_right;
  return Icons.straight;
}

class NavigationEcran extends StatefulWidget {
  const NavigationEcran({
    super.key,
    required this.reglages,
    required this.itineraire,
    required this.couleur,
    required this.arrivee,
    this.demo = false,
    this.profil = 'equilibre',
    this.heureDepart,
  });
  final Reglages reglages;
  final Itineraire itineraire;
  final Color couleur;
  final Lieu arrivee;
  final bool demo; // voiture virtuelle au lieu du GPS
  final String profil; // profil de conduite, réutilisé pour chercher un chemin alternatif
  final DateTime? heureDepart; // démo heure de pointe : heure de départ imposée (sinon maintenant)

  @override
  State<NavigationEcran> createState() => _NavigationEcranState();
}

class _NavigationEcranState extends State<NavigationEcran> {
  final _carte = MapController();
  late Itineraire _it = widget.itineraire; // remplacé si le conducteur accepte un chemin alternatif
  late Guidage _guidage = Guidage(_it.points, _it.instructions);
  double? _gainRefuse; // alternative refusée : on ne la repropose que si le gain augmente nettement
  bool _dialogueOuvert = false;
  String? _derniereAlerte;
  StreamSubscription<LatLng>? _abonnement;
  Timer? _minuteur;
  LatLng? _position;
  EtatGuidage? _etat;
  bool _suivre = true;
  String? _erreurGps;
  Suivi? _dernierSuivi;
  DateTime? _heureSuivi;
  bool _verification = false;
  SimulateurTrajet? _simulation;
  late List<PortionTrafic> _trafic = _it.trafic; // saturation affichée (suite du trajet)
  late final DateTime _heureDepart = widget.heureDepart ?? DateTime.now();
  final _chronoTrajet = Stopwatch()..start();
  double _secondesSimuleesAvant = 0; // démo : temps simulé sur les tracés précédents (avant un changement de chemin)
  List<int>? _accident; // démo : null = pas d'accident ; [] = à placer ; sinon tronçons bloqués (renvoyés au serveur)
  Itineraire? _altProposee; // chemin proposé, dessiné en pointillés verts pendant la proposition
  final List<List<LatLng>> _anciensTraces = []; // tracés abandonnés, gardés en gris pour voir le changement
  int _nbChangements = 0;
  double _minutesGagnees = 0;

  /// Heure du trafic à envoyer au serveur : en démo, départ + distance parcourue / vitesse ; avec une heure de départ
  /// imposée (démo heure de pointe) en GPS, départ + temps écoulé ; sinon null (le serveur prend maintenant).
  DateTime? get _heureSimulee {
    final sim = _simulation;
    if (sim != null) {
      final s = _secondesSimuleesAvant + sim.parcouru / sim.vitesseMS;
      return _heureDepart.add(Duration(seconds: s.round()));
    }
    return widget.heureDepart?.add(_chronoTrajet.elapsed);
  }

  /// Démo : accident simulé devant la voiture ; la vérification suivante le signale et cherche un autre chemin.
  void _simulerAccident() {
    setState(() {
      _accident = [];
      _gainRefuse = null;
      _derniereAlerte = null;
    });
    _verifier(alternative: true);
  }

  @override
  void initState() {
    super.initState();
    if (widget.demo) {
      _demarrerDemo();
    } else {
      _demarrerGps();
    }
    _programmerVerification();
  }

  @override
  void dispose() {
    _abonnement?.cancel();
    _minuteur?.cancel();
    _simulation?.arreter();
    super.dispose();
  }

  /// En démo, la re-vérification suit le temps simulé : toutes les 3 min de trajet, donc 36 s réelles en x5.
  void _programmerVerification() {
    _minuteur?.cancel();
    final facteur = _simulation?.acceleration ?? 1;
    _minuteur = Timer.periodic(periodeVerification ~/ facteur, (_) => _verifier(alternative: true));
  }

  void _demarrerDemo() {
    final it = _it;
    final sim = SimulateurTrajet(it.points, vitesseMS: vitesseMoyenne(it.distanceM, it.dureeMaintenantS));
    _simulation = sim;
    _abonnement = sim.flux.listen(_nouvellePosition);
    // Départ après le premier affichage : la carte doit exister avant qu'on la déplace
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && identical(_simulation, sim)) sim.demarrer();
    });
  }

  void _changerAcceleration(int a) {
    setState(() => _simulation!.acceleration = a);
    _programmerVerification();
  }

  void _pause() => setState(() => _simulation!.enPause = !_simulation!.enPause);

  void _recommencer() {
    _simulation?.arreter();
    _abonnement?.cancel();
    final a = _simulation?.acceleration ?? 5;
    setState(() {
      _position = null;
      _etat = null;
      _dernierSuivi = null;
      _heureSuivi = null;
      _it = widget.itineraire; // on repart du trajet choisi au départ
      _trafic = _it.trafic;
      _secondesSimuleesAvant = 0;
      _gainRefuse = null;
      _accident = null;
      _derniereAlerte = null;
      _anciensTraces.clear();
      _nbChangements = 0;
      _minutesGagnees = 0;
    });
    _guidage = Guidage(_it.points, _it.instructions);
    _demarrerDemo();
    _simulation!.acceleration = a;
    _programmerVerification();
  }

  Future<void> _demarrerGps() async {
    try {
      await verifierAutorisation();
      _abonnement = fluxPosition().listen(_nouvellePosition, onError: (Object e) {
        if (mounted) setState(() => _erreurGps = 'GPS indisponible : $e');
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _erreurGps = e.message);
    }
  }

  void _nouvellePosition(LatLng p) {
    final premiere = _position == null;
    setState(() {
      _position = p;
      _erreurGps = null;
      _etat = _guidage.mettreAJour(p);
    });
    if (_suivre) _carte.move(p, premiere ? 17 : _carte.camera.zoom);
    if (premiere) _verifier();
    if (_simulation != null && _simulation!.termine) _minuteur?.cancel(); // arrivé : plus de re-vérification
  }

  Future<void> _verifier({bool alternative = false}) async {
    final p = _position;
    if (p == null || _verification || _it.troncons.isEmpty) return;
    if (_etat?.arrive == true) return;
    setState(() => _verification = true);
    try {
      final troncons = _it.troncons;
      final s = await widget.reglages.api.suivi(troncons, p,
          destination: widget.arrivee.position,
          profil: widget.profil,
          alternative: alternative,
          heure: _heureSimulee,
          incidentSimule: _accident == null ? null : (_accident!.isEmpty ? true : _accident));
      if (!mounted || !identical(troncons, _it.troncons)) return; // chemin changé entre-temps : réponse périmée
      if (_accident != null && s.incidentSimule.isNotEmpty) _accident = s.incidentSimule; // accident placé : il reste là
      setState(() {
        _dernierSuivi = s;
        _heureSuivi = DateTime.now();
        _trafic = s.trafic;
      });
      final alt = s.alternative;
      if (alt != null && (_gainRefuse == null || alt.gainMin >= _gainRefuse! + 2)) {
        _proposerAlternative(alt, s.alerte ? s.messages.join('\n') : null);
      } else if (s.alerte && s.messages.join('\n') != _derniereAlerte) {
        _derniereAlerte = s.messages.join('\n'); // même alerte qu'à la vérification précédente : pas de nouveau dialogue
        _alerte(_derniereAlerte!);
      }
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Re-vérification impossible : ${e.message}')));
      }
    } finally {
      if (mounted) setState(() => _verification = false);
    }
  }

  /// Le conducteur décide : garder son trajet ou prendre le chemin alternatif (qui part de sa position actuelle).
  Future<void> _proposerAlternative(Alternative alt, String? alerte) async {
    if (_dialogueOuvert) return;
    _dialogueOuvert = true;
    // Démo : la voiture s'arrête pendant la proposition, le temps de comparer les deux chemins
    final sim = _simulation;
    final etaitEnPause = sim?.enPause ?? false;
    if (sim != null) sim.enPause = true;
    // La carte montre le trajet actuel et le chemin proposé (pointillés verts)
    setState(() {
      _altProposee = alt.itineraire;
      _suivre = false;
    });
    _cadrerSur([...alt.itineraire.points, ..._resteDuTrajet()]);
    final accepte = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      barrierColor: Colors.black12, // carte visible derrière
      builder: (c) => DialogueAlternative(alt: alt, alerte: alerte),
    );
    _dialogueOuvert = false;
    if (!mounted) return;
    setState(() {
      _altProposee = null;
      _suivre = true;
    });
    if (accepte == true) {
      _nbChangements++;
      _minutesGagnees += alt.gainMin;
      _changerItineraire(alt.itineraire);
    } else {
      _gainRefuse = alt.gainMin;
      if (sim != null && identical(sim, _simulation)) setState(() => sim.enPause = etaitEnPause);
    }
    if (_position != null) _carte.move(_position!, 16);
  }

  /// Points du tracé actuel encore devant la voiture (pour cadrer la carte sur la suite du trajet).
  List<LatLng> _resteDuTrajet() {
    final p = _position;
    if (p == null) return _it.points;
    const d = Distance();
    var iMin = 0;
    var dMin = double.infinity;
    for (var i = 0; i < _it.points.length; i++) {
      final di = d.as(LengthUnit.Meter, p, _it.points[i]);
      if (di < dMin) {
        dMin = di;
        iMin = i;
      }
    }
    return _it.points.sublist(iMin);
  }

  void _cadrerSur(List<LatLng> pts) {
    if (pts.length < 2) return;
    try {
      _carte.fitCamera(CameraFit.bounds(
          bounds: LatLngBounds.fromPoints(pts), padding: const EdgeInsets.fromLTRB(40, 60, 40, 320)));
    } catch (_) {
      // carte pas encore affichée
    }
  }

  void _changerItineraire(Itineraire nouveau) {
    if (nouveau.points.length < 2) return;
    setState(() {
      _anciensTraces.add(_resteDuTrajet());
      _it = nouveau;
      _trafic = nouveau.trafic;
      _guidage = Guidage(nouveau.points, nouveau.instructions);
      _gainRefuse = null;
      if (_position != null) _etat = _guidage.mettreAJour(_position!);
    });
    if (_simulation != null) {
      // Démo : la voiture virtuelle repart sur le nouveau tracé, qui commence à sa position actuelle
      final a = _simulation!.acceleration;
      _secondesSimuleesAvant += _simulation!.parcouru / _simulation!.vitesseMS;
      _simulation!.arreter();
      _abonnement?.cancel();
      _demarrerDemo();
      _simulation!.acceleration = a;
      _programmerVerification();
    }
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
        duration: const Duration(seconds: 5),
        content: Text('Nouveau chemin (${nouveau.nom}) : suivez les instructions')));
  }

  void _alerte(String message) {
    showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        icon: const Icon(Icons.traffic, color: Color(0xFFC62828), size: 36),
        title: const Text('Bouchon prévu sur votre route'),
        content: Text(message),
        actions: [
          TextButton(onPressed: () => Navigator.of(c).pop(), child: const Text('Continuer')),
          FilledButton(
            onPressed: () {
              Navigator.of(c).pop();
              Navigator.of(context).pop(); // retour aux itinéraires pour en choisir un autre
            },
            child: const Text('Voir les itinéraires'),
          ),
        ],
      ),
    );
  }

  Future<void> _appliExterne() async {
    final d = widget.arrivee.position;
    final google = Uri.parse('google.navigation:q=${d.latitude},${d.longitude}&mode=d');
    final geo = Uri.parse('geo:${d.latitude},${d.longitude}?q=${d.latitude},${d.longitude}(${Uri.encodeComponent(widget.arrivee.nom)})');
    for (final u in [google, geo]) {
      try {
        if (await launchUrl(u, mode: LaunchMode.externalApplication)) return;
      } catch (_) {
        // on essaie le suivant
      }
    }
    if (mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Aucune application de navigation trouvée sur le téléphone')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final it = _it;
    final e = _etat;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.demo ? '${it.nom} (démo)' : it.nom),
        actions: [
          if (!widget.demo)
            IconButton(
              tooltip: 'Ouvrir dans une appli de navigation',
              icon: const Icon(Icons.open_in_new),
              onPressed: _appliExterne,
            ),
        ],
      ),
      body: Column(children: [
        // Bandeau d'instruction
        Material(
          color: widget.couleur,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
            child: Row(children: [
              Icon(iconeInstruction(e?.arrive == true ? 'arrivé' : e?.prochaine?.texte), color: Colors.white, size: 36),
              const SizedBox(width: 12),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(
                    _texteInstruction(e),
                    style: theme.textTheme.titleMedium?.copyWith(color: Colors.white, fontWeight: FontWeight.bold),
                  ),
                  if (e?.distanceProchaine != null && !e!.arrive)
                    Text('dans ${formatDistance(e.distanceProchaine!)}',
                        style: theme.textTheme.bodyMedium?.copyWith(color: Colors.white)),
                ]),
              ),
            ]),
          ),
        ),
        if (_erreurGps != null)
          MaterialBanner(
            content: Text(_erreurGps!),
            leading: const Icon(Icons.gps_off),
            actions: [TextButton(onPressed: _demarrerGps, child: const Text('Réessayer'))],
          ),
        if (e != null && e.horsTrace && !e.arrive)
          MaterialBanner(
            content: Text('Vous êtes à ${formatDistance(e.ecart)} du trajet prévu.'),
            leading: const Icon(Icons.wrong_location),
            actions: [TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Recalculer'))],
          ),
        Expanded(
          child: Stack(children: [
            FlutterMap(
              mapController: _carte,
              options: MapOptions(
                initialCenter: it.points.first,
                initialZoom: 15,
                onPositionChanged: (camera, geste) {
                  if (geste && _suivre) setState(() => _suivre = false);
                },
              ),
              children: [
                coucheOsm(),
                // Tracés abandonnés après un changement de chemin (gris)
                PolylineLayer(polylines: [
                  for (final t in _anciensTraces)
                    if (t.length >= 2) Polyline(points: t, strokeWidth: 5, color: Colors.grey.withValues(alpha: 0.7)),
                ]),
                PolylineLayer(polylines: [
                  Polyline(points: it.points, strokeWidth: 7, color: widget.couleur, borderStrokeWidth: 2, borderColor: Colors.white),
                ]),
                PolylineLayer(polylines: polylignesTrafic(_trafic)),
                // Chemin proposé (pendant la proposition) : pointillés verts
                if (_altProposee != null)
                  PolylineLayer(polylines: [
                    Polyline(
                      points: _altProposee!.points,
                      strokeWidth: 7,
                      color: const Color(0xFF2E7D32),
                      pattern: StrokePattern.dashed(segments: const [14, 8]),
                    ),
                  ]),
                MarkerLayer(markers: [
                  Marker(point: widget.arrivee.position, width: 40, height: 40, alignment: Alignment.topCenter,
                      child: const Icon(Icons.place, color: Color(0xFFC62828), size: 40)),
                  if (_position != null)
                    Marker(
                      point: _position!,
                      width: 26,
                      height: 26,
                      child: Container(
                        decoration: BoxDecoration(
                          color: const Color(0xFF1A73E8),
                          shape: BoxShape.circle,
                          border: Border.all(color: Colors.white, width: 3),
                          boxShadow: const [BoxShadow(blurRadius: 4, color: Colors.black26)],
                        ),
                      ),
                    ),
                ]),
                attributionOsm(),
              ],
            ),
            Positioned(top: 10, right: 10, child: LegendeTrafic(couleurFluide: widget.couleur)),
            if (!_suivre)
              Positioned(
                right: 16,
                bottom: 16,
                child: FloatingActionButton.small(
                  tooltip: 'Recentrer',
                  onPressed: () {
                    setState(() => _suivre = true);
                    if (_position != null) _carte.move(_position!, 17);
                  },
                  child: const Icon(Icons.my_location),
                ),
              ),
          ]),
        ),
        if (_simulation != null) _barreDemo(theme),
        // Pied : restant + état de la re-vérification
        Material(
          elevation: 8,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 14),
            child: Row(children: [
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                  Text(
                    e == null ? 'En attente du GPS…' : 'Reste ${formatDistance(e.restant)}'
                        '${_dernierSuivi?.minutesRestantes != null ? ' · ~${_dernierSuivi!.minutesRestantes!.round()} min' : ''}',
                    style: theme.textTheme.titleMedium,
                  ),
                  Text(
                    _heureSuivi == null
                        ? 'Trafic re-vérifié toutes les 3 min${widget.demo ? ' de trajet' : ''}'
                        : 'Trafic vérifié à ${_heureSuivi!.hour.toString().padLeft(2, '0')}:'
                            '${_heureSuivi!.minute.toString().padLeft(2, '0')}'
                            '${_dernierSuivi!.alerte ? ' : bouchon prévu' : ' : rien à signaler'}'
                            '${_dernierSuivi!.probaBouchon != null ? ' · bouchon ${(_dernierSuivi!.probaBouchon! * 100).round()} %' : ''}',
                    style: theme.textTheme.bodySmall,
                  ),
                  if (_nbChangements > 0)
                    Text(
                      'Chemin changé $_nbChangements fois (−${formatDuree((_minutesGagnees * 60).round())})',
                      key: const Key('changements_chemin'),
                      style: theme.textTheme.bodySmall?.copyWith(color: const Color(0xFF2E7D32), fontWeight: FontWeight.bold),
                    ),
                ]),
              ),
              IconButton.filledTonal(
                tooltip: 'Vérifier le trafic et chercher un chemin plus rapide',
                onPressed: _verification ? null : () => _verifier(alternative: true),
                icon: _verification
                    ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.refresh),
              ),
            ]),
          ),
        ),
      ]),
    );
  }

  /// Commandes du mode démo : pause, recommencer, accélération.
  Widget _barreDemo(ThemeData theme) {
    final sim = _simulation!;
    return Material(
      color: theme.colorScheme.secondaryContainer,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
        child: Row(children: [
          const Icon(Icons.directions_car, size: 20),
          const SizedBox(width: 6),
          Expanded(child: Text('Simulation', style: theme.textTheme.labelLarge)),
          IconButton(
            key: const Key('demo_pause'),
            tooltip: sim.enPause ? 'Reprendre' : 'Pause',
            onPressed: sim.termine ? null : _pause,
            icon: Icon(sim.enPause ? Icons.play_arrow : Icons.pause),
          ),
          IconButton(tooltip: 'Recommencer', onPressed: _recommencer, icon: const Icon(Icons.replay)),
          IconButton(
            key: const Key('demo_accident'),
            tooltip: 'Simuler un accident devant la voiture',
            onPressed: _accident != null || _verification || sim.termine ? null : _simulerAccident,
            icon: const Icon(Icons.car_crash),
            color: const Color(0xFFC62828),
          ),
          SegmentedButton<int>(
            showSelectedIcon: false,
            style: const ButtonStyle(visualDensity: VisualDensity.compact),
            segments: [for (final a in accelerations) ButtonSegment(value: a, label: Text('x$a'))],
            selected: {sim.acceleration},
            onSelectionChanged: (s) => _changerAcceleration(s.first),
          ),
        ]),
      ),
    );
  }

  String _texteInstruction(EtatGuidage? e) {
    if (e == null) return 'Rejoignez le point de départ';
    if (e.arrive) return 'Vous êtes arrivé';
    return e.prochaine?.texte ?? 'Continuez tout droit jusqu\'à l\'arrivée';
  }
}

/// Proposition d'un chemin plus rapide, avec compte à rebours : sans réponse, l'appli bascule dessus (true).
class DialogueAlternative extends StatefulWidget {
  const DialogueAlternative({super.key, required this.alt, this.alerte, this.secondes = delaiBasculeAuto});
  final Alternative alt;
  final String? alerte;
  final int secondes;

  @override
  State<DialogueAlternative> createState() => _DialogueAlternativeState();
}

class _DialogueAlternativeState extends State<DialogueAlternative> {
  late int _reste = widget.secondes;
  Timer? _minuteur;

  @override
  void initState() {
    super.initState();
    _minuteur = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      if (_reste <= 1) {
        _minuteur?.cancel();
        Navigator.of(context).pop(true);
      } else {
        setState(() => _reste--);
      }
    });
  }

  @override
  void dispose() {
    _minuteur?.cancel();
    super.dispose();
  }

  void _repondre(bool oui) {
    _minuteur?.cancel();
    Navigator.of(context).pop(oui);
  }

  @override
  Widget build(BuildContext context) {
    final alt = widget.alt;
    return AlertDialog(
      key: const Key('dialogue_alternative'),
      alignment: Alignment.bottomCenter, // en bas : la carte (deux chemins) reste visible au-dessus
      insetPadding: const EdgeInsets.fromLTRB(16, 24, 16, 16),
      icon: const Icon(Icons.alt_route, color: Color(0xFF1565C0), size: 36),
      title: Text('Chemin plus rapide : ${formatDuree((alt.gainMin * 60).round())} de gagnées'),
      content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (widget.alerte != null) ...[Text(widget.alerte!), const SizedBox(height: 8)],
        Text('Trajet actuel : encore ~${formatDuree((alt.minutesActuel * 60).round())}'),
        Text('Par ${alt.itineraire.nom} : ~${formatDuree((alt.minutes * 60).round())} '
            '(${formatDistance(alt.itineraire.distanceM)}, ${libelleRisque(alt.itineraire.niveauRisque).toLowerCase()})'),
        const SizedBox(height: 6),
        const Row(children: [
          Icon(Icons.more_horiz, color: Color(0xFF2E7D32)),
          SizedBox(width: 6),
          Expanded(child: Text('Nouveau chemin en pointillés verts sur la carte')),
        ]),
        const SizedBox(height: 12),
        LinearProgressIndicator(value: _reste / widget.secondes),
        const SizedBox(height: 4),
        Text('Changement automatique dans $_reste s', key: const Key('compte_a_rebours'),
            style: Theme.of(context).textTheme.bodySmall),
      ]),
      actions: [
        TextButton(onPressed: () => _repondre(false), child: const Text('Garder mon trajet')),
        FilledButton(onPressed: () => _repondre(true), child: const Text('Prendre ce chemin')),
      ],
    );
  }
}
