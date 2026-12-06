# Voiture Autonome : itinéraires intelligents dans le Grand Tunis

Un réseau de neurones (ANN) prévoit le temps de parcours de chaque tronçon 5 minutes à l'avance, et un agent
d'apprentissage par renforcement (D3QN résiduel) choisit l'itinéraire sur le vrai réseau routier du Grand Tunis
(OpenStreetMap). Le trafic en direct vient de TomTom. On y accède par une carte web et par une application Android.

![Application Android : itinéraires puis guidage](docs/captures_application.jpg)

## Démarrage rapide (Windows, environ 15 min)

Il faut [Python 3.12](https://www.python.org/downloads/release/python-3126/) (cochez **« Add python.exe to PATH »**
à l'installation) et [Git](https://git-scm.com/download/win).

**1. Récupérer le projet**

```powershell
git clone https://github.com/Garwachi-esprit/voiture-autonome-grand-tunis.git
cd voiture-autonome-grand-tunis
```

**2. Installer** : double-cliquez sur **`installer.bat`**. Il crée l'environnement `.venv`, installe les
dépendances (5 à 10 min la première fois) et ouvre le fichier `.env` dans le Bloc-notes.

**3. Mettre vos clés d'API gratuites dans `.env`** (2 minutes chacune, sans carte bancaire) :

| Clé | Où l'obtenir |
|---|---|
| `TOMTOM_KEY` | [developer.tomtom.com](https://developer.tomtom.com) → *Register* → confirmer l'e-mail → *Dashboard* → *Keys* : copier la clé « My first API key » |
| `ORS_KEY` | [openrouteservice.org/dev](https://openrouteservice.org/dev/#/signup) → créer un compte → *Dashboard* → *Request a token* (type *Standard*) → copier la clé |

Le fichier doit ressembler à ceci, sans espaces ni guillemets :

```
TOMTOM_KEY=votre_cle_tomtom
ORS_KEY=votre_cle_ors
```

Chacun utilise ses propres clés : `.env` n'est jamais envoyé sur GitHub. Ne partagez pas vos clés.

**4. Lancer** : double-cliquez sur **`lancer_serveur.bat`**, attendez la ligne « ANN chargé ; D3QN résiduel chargé »
(30 s à 1 min), puis ouvrez **http://localhost:5000**. Laissez la fenêtre ouverte tant que vous utilisez l'application.

> Linux / macOS : `./installer.sh`, éditer `.env`, puis `./lancer_serveur.sh`.

Les modèles entraînés (`resultats/osm/modeles/`) et le réseau routier (`data/grand_tunis.graphml`) sont inclus dans le
dépôt : vous n'avez rien à entraîner ni à télécharger en plus.

## Application Android

1. Téléchargez **`VoitureAutonome.apk`** dans la page
   [**Releases**](https://github.com/Garwachi-esprit/voiture-autonome-grand-tunis/releases) du dépôt, copiez-le sur le
   téléphone et ouvrez-le. Autorisez « l'installation d'applications inconnues », puis choisissez « Installer quand
   même » si Play Protect avertit (l'APK est signé avec une clé de développement).
2. Le téléphone et le PC doivent être sur **le même Wi-Fi**. Lancez `lancer_serveur.bat` : il affiche l'adresse du PC,
   par exemple `http://192.168.1.57:5000`.
3. Dans l'appli : **⚙ → Serveur**, saisissez cette adresse, **Enregistrer**, puis **Tester la connexion**.
   L'APK pointe par défaut sur le PC de l'auteur, donc cette étape est obligatoire.
4. Si la connexion échoue : quand Windows demande l'autorisation pour Python, cochez « Réseaux privés ». Sinon,
   lancez une fois dans un PowerShell **administrateur** :

   ```powershell
   New-NetFirewallRule -DisplayName "Voiture Autonome (port 5000)" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow -Profile Any
   ```

   Les Wi-Fi publics ou d'école isolent souvent les appareils entre eux. Dans ce cas, utilisez un partage de connexion.

Le test complet en 5 étapes est dans [`mobile/INSTALL_TELEPHONE.md`](mobile/INSTALL_TELEPHONE.md).

## Ce que fait l'application

- **Recherche** de lieux (autocomplétion OpenRouteService) ou bouton « Ma position ».
- **Itinéraires** : 3 trajets TomTom (trafic en direct) et l'itinéraire de notre agent IA. Pour chacun : durée
  maintenant, dans 15 min et dans 30 min (prévision de l'ANN), part de bouchon, risque (virages à gauche sans feu,
  stops…). Le trajet recommandé dépend du profil Rapide / Équilibré / Sûr.
- **Guidage** : suivi GPS sur le tracé, prochaine instruction, trafic revérifié toutes les 3 min (alerte si un
  bouchon se forme), ou ouverture de Google Maps / Waze.
- **Mode démo** : bouton « Simuler » sur chaque itinéraire. Une voiture virtuelle suit le tracé à la vitesse moyenne
  prévue, accélérée x1, x5 ou x10 (pause et « recommencer » possibles), à la place du GPS : on voit le guidage complet
  sans se déplacer. La revérification du trafic suit le temps simulé (toutes les 3 min de trajet).

## Pour aller plus loin

```powershell
.venv\Scripts\activate
python -m pytest                                                          # tests (appels externes simulés)
python -m simulateur.historique --source osm                              # historique de trafic simulé, ~2 min (210 Mo, non versionné)
python -m prediction.ann --source osm                                     # entraîner l'ANN, ~4 min
python -m experiences.entrainer --source osm --agents d3qnr_ann           # agents D3QN résiduels x 3 graines, ~45 min (CPU)
python -m experiences.comparer --source osm                               # comparaison + test de Wilcoxon
python -m experiences.comparer --source osm --scenario perturbe           # même chose en scénario perturbé
python -m experiences.diagnostic_scenarios --source osm                   # marge de gain par type de situation, ~40 min
python -m experiences.entrainer --source osm --agents d3qnr_ann_lambda d3qnr_ann_ponct   # λ en entrée / ponctualité
python -m experiences.evaluer_ponctualite --source osm                    # ponctualité, λ : 400 trajets x 2 scénarios
python -m experiences.expliquer --source osm                              # XAI : permutation + SHAP (ANN), décisions de l'agent
```

Chaque script accepte `--rapide` (quelques trajets ou épisodes) pour vérifier que tout tourne. Les sorties des trois
dernières commandes vont dans `resultats/osm/ponctualite/`.

Recompiler l'APK (avec [Flutter](https://docs.flutter.dev/get-started/install/windows/mobile) 3.50 et le SDK Android) :

```powershell
cd mobile
flutter build apk --release --dart-define=API_URL=http://<adresse-du-PC>:5000
```

## Organisation du code

| Dossier | Rôle |
|---|---|
| `simulateur/` | réseau OSM du Grand Tunis, demande de trafic (pointes, incidents, propagation), environnement RL, historique |
| `prediction/` | ANN PyTorch : temps de chaque tronçon à t+5 min |
| `agents/` | DQN, D3QN, D3QN résiduel, références Dijkstra |
| `experiences/` | entraînement, comparaison, calage et validation TomTom |
| `services/` | clients TomTom et ORS, appariement GPS→tronçons (HMM/Viterbi), cache, quotas journaliers |
| `app/` | serveur Flask (API REST et carte web Leaflet) |
| `mobile/` | application Android Flutter |
| `resultats/osm/` | modèles entraînés, tableaux et figures |

Le détail des choix de modélisation est dans [`RAPPORT.md`](RAPPORT.md) et l'avancement dans [`PLAN.md`](PLAN.md).

## Résultats

- **Calage sur TomTom** (20 trajets, jeudi 8 h) : rapport simulé/TomTom = 1,00 (médiane 1,02), corrélation r = 0,86.
- **ANN** : R² = 0,997 sur le test (modèle naïf : 0,996). Sur les situations qui évoluent : 0,914 contre 0,890.
- **Temps moyen de trajet** (minutes, 400 trajets de test identiques pour toutes les méthodes) :

| Méthode | Normal | Perturbé |
|---|---:|---:|
| Dijkstra distance | 19,48 | 23,51 |
| Dijkstra trafic actuel | 17,52 | 20,20 |
| Dijkstra recalcul (trafic actuel) | 17,47 | 19,88 |
| Dijkstra recalcul (prédictions ANN) | 17,48 | 19,87 |
| **D3QN résiduel + ANN** | 17,84 | 20,25 |
| Oracle (futur connu) | 17,30 | 19,69 |

Bilan honnête : l'agent fait 8 à 14 % mieux que le plus court chemin en distance et reste à environ 2 % de
Dijkstra sur le trafic actuel. Il est un peu derrière un Dijkstra recalculé à chaque carrefour. Ce recalcul est
déjà à environ 1 % de l'oracle, donc il reste peu de marge à gagner sur ce réseau.

## Où le RL peut-il gagner ? Diagnostic, λ en entrée, ponctualité

Résultats complets dans `resultats/osm/ponctualite/` (`diagnostic_marge.md`, `evaluation_resume.md`,
`evaluation_tests.json`). Mêmes 400 trajets de test que ci-dessus, en scénario normal et perturbé, 3 graines.

**1. Diagnostic de marge** (`experiences/diagnostic_scenarios.py`, sans RL). Gain par rapport au Dijkstra recalculé
sur le trafic actuel :

| Catégorie (normal) | Trajets | Dijkstra sur prédictions ANN | Prédiction parfaite à t+5 | Oracle |
|---|---:|---:|---:|---:|
| Tous | 400 | −0,01 % | 0,07 % | 0,99 % (0,17 min) |
| Pointe / creuse | 321 / 79 | −0,02 % / 0 % | 0,08 % / 0 % | 1,02 % / 0,88 % |
| Courts / longs (8 km) | 156 / 244 | 0 % / −0,02 % | 0,04 % / 0,07 % | 1,03 % / 0,98 % |
| Incident sur le plus court chemin | 36 | 0,08 % | 0,60 % | **2,45 % (0,55 min)** |
| Perturbé, tous / avec incident | 400 / 144 | 0,03 % / 0,03 % | 0,09 % / 0,14 % | 0,95 % / 1,14 % |

Même avec le futur connu, on ne gagne qu'environ 1 % sur le temps moyen, et 2,5 % au mieux quand un incident touche
le chemin (9 % des trajets). Aucune catégorie ne laisse de marge à un agent sur le temps moyen.

**2. Poids du risque λ en entrée.** λ (0,2 / 0,5 / 1,5 selon le profil) est tiré à chaque épisode, fait partie de
l'état (λ / 1,5) et est passé à l'environnement à l'inférence (`executer_episode(..., poids_risque=λ)`, sans
modifier `config`). En chemin, nous avons trouvé un défaut de l'a priori : il ne comptait λ × risque que pour la
manoeuvre immédiate. Avec λ = 1,5, l'agent repoussait sans fin un virage à gauche et tournait en rond (a priori
« myope » seul : 96,5 % d'arrivée). Les nouveaux agents utilisent un a priori Dijkstra sur temps + λ × risque de
toutes les manoeuvres (`apriori_risque`). Coût du profil (temps + λ × risque, λ tiré par trajet), scénario normal :

| Méthode | Coût du profil | Temps (min) | Risque | Arrivée |
|---|---:|---:|---:|---:|
| Dijkstra recalcul (trafic actuel, ignore le risque) | 24,07 | 17,47 | 8,99 | 100 % |
| D3QN résiduel actuel (λ = 0,5 à l'entraînement, a priori myope) | 25,96 | 18,66 | 9,56 | 99,9 % |
| A priori corrigé seul (f = 0) | **22,56** | 18,22 | 6,67 | 100 % |
| D3QN résiduel, λ en entrée | 22,75 | 18,24 | 6,90 | 99,9 % |

Contre l'agent actuel : −12 % de coût et −28 % de risque (p < 10⁻³⁵). Contre le Dijkstra recalculé : −5,5 % de
coût (p = 2·10⁻²²), pour +0,8 min. Mais tout ce gain vient de l'a priori corrigé : la correction apprise f_θ fait
légèrement moins bien que l'a priori seul (+0,19 de coût, p = 3·10⁻⁷). Même constat en scénario perturbé.

**3. Objectif ponctualité** (`d3qnr_ann_ponct`). Heure limite = départ + facteur × temps estimé au départ (Dijkstra
sur le trafic actuel) ; dans l'état, le temps restant avant la limite et l'écart avec le temps restant estimé ;
récompense −0,2 / min − λ × risque, +15 si l'on arrive avant la limite, −1 par minute de retard sinon ; a priori
Dijkstra résiduel conservé. L'estimation au départ est très juste (temps réel / estimé : médiane 1,00, 90ᵉ centile
1,03), donc deux plages d'heures limites sont évaluées : souple (facteur 1,0-1,3, comme prévu) et serrée (0,95-1,10).
Mêmes heures limites pour toutes les méthodes.

| Arrivée à l'heure (normal) | Souple | Serrée | Temps moyen | 90ᵉ centile | Risque |
|---|---:|---:|---:|---:|---:|
| Dijkstra recalcul (trafic actuel) | 95,3 % | 66,3 % | 17,47 | 25,98 | 8,99 |
| Dijkstra recalcul (prédictions ANN) | 95,5 % | 66,3 % | 17,48 | 25,98 | 9,00 |
| D3QN résiduel actuel | 80,6 % | 50,5 % | 18,66 | 28,20 | 9,56 |
| A priori corrigé seul (f = 0) | 85,3 % | 49,3 % | 18,22 | 27,46 | 6,67 |
| D3QN résiduel, λ en entrée | 84,3 % | 49,2 % | 18,24 | 27,57 | 6,90 |
| **D3QN résiduel, ponctualité** | 85,2 % | 50,4 % | 18,18 | 27,24 | 7,02 |
| Oracle (futur connu) | 97,0 % | 70,5 % | 17,30 | 25,81 | 9,33 |

En perturbé : 93,3 / 68,3 % pour le Dijkstra recalculé, 85,4 / 53,0 % pour l'agent ponctualité, 85,0 / 51,0 % pour
l'a priori seul. Écart entre graines de l'agent ponctualité : 84,8 à 86,5 % (souple).

**Bilan honnête :** l'objectif ponctualité n'apporte pas de gain mesurable. Face à l'a priori seul, qui a le même
arbitrage temps / risque, l'agent gagne 0 à 2 points d'arrivée à l'heure, sans significativité (p de 0,34 à 0,98),
et prend un peu plus de risque (p < 10⁻¹⁰). Il est moins ponctuel que le Dijkstra recalculé (−10 points en souple,
p = 10⁻¹⁰), parce qu'il évite les manoeuvres risquées que Dijkstra ignore. Même pour λ = 0,2, le Dijkstra reste
devant (95,2 contre 91,5 %). Le seul progrès net de ce travail est l'a priori corrigé (Dijkstra sur temps + λ × risque),
qui améliore nettement l'agent actuel. Ce simulateur est trop prévisible : à 5 minutes, l'ANN n'apporte presque rien
et le temps réel s'écarte peu de l'estimation au départ, ce qui laisse très peu de place à l'apprentissage.

## IA explicable (XAI)

`python -m experiences.expliquer --source osm` écrit dans `resultats/osm/xai/` : `xai_ann.csv`, `xai_ann_shap.csv`,
`xai_agent.json` et trois figures (`--rapide` : essai court, écrit dans `resultats/osm/xai/rapide/`). Le paquet `shap`
est installé par `installer.bat` ; sans lui, seule l'importance par permutation est calculée. `shap` exige numpy 2,
d'où `numpy==2.5.5` dans `requirements.txt`. Dans un Anaconda dont le matplotlib est compilé pour numpy 1.x, ne pas
lancer `pip install shap` sans `--no-deps` : pip monterait numpy et casserait matplotlib.

- **ANN** (40 000 exemples de test). Importance par permutation (on mélange une entrée, sans toucher au rapport
  temps / temps libre qui sert à reconstruire la prédiction) et SHAP DeepExplainer. Les deux méthodes donnent le même
  classement : l'heure, puis la congestion actuelle et le rapport volume / capacité. Une forte congestion actuelle fait
  prédire une baisse (corrélation SHAP −0,39, retour vers la moyenne) ; les variations récentes ont un effet dans le bon
  sens mais faible ; le week-end ne sert pas. D'où un R² à peine supérieur au modèle naïf.
- **Agent** (150 trajets, λ tiré au hasard). Q = a priori + f se lit directement : f change le choix de Dijkstra dans
  3,8 % des carrefours avec choix pour l'agent actuel, 0,85 % pour l'agent λ. En mélangeant des groupes de variables
  de l'état, ce sont les estimations du temps restant et le ralentissement du virage qui pilotent f ; le temps du
  tronçon (actuel ou prédit) ne compte presque pas.

## Quotas gratuits et limites connues

- Quotas gratuits par jour : TomTom 2 500 requêtes, ORS 2 000 itinéraires et 3 000 recherches. Le serveur s'arrête un
  peu avant (2 000 / 1 800 / 2 800, compteur dans `data/quotas_api.sqlite`) et garde en cache pendant 10 min les
  requêtes identiques. Un calcul d'itinéraire coûte quelques requêtes TomTom. Si le quota TomTom est épuisé,
  le serveur passe par ORS.
- TomTom ne publie pas d'incidents de trafic pour la Tunisie : ils sont désactivés (`config.API["incidents_tomtom"]`).
- Sur une connexion Internet lente, un calcul peut prendre près d'une minute, et seul l'itinéraire IA s'affiche
  quand TomTom ne répond pas.
- La zone couverte est le Grand Tunis. Un lieu en dehors donne le message « hors du Grand Tunis ».
