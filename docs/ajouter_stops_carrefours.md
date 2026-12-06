# Ajouter des stops, des feux et des carrefours à un simulateur de trafic

Ce guide explique comment nous avons modélisé les carrefours dans notre simulateur (projet de guidage d'itinéraire,
Grand Tunis), pour que tu puisses faire la même chose dans le tien. Il suppose seulement :

- un réseau en graphe : les carrefours sont des nœuds, les tronçons de route sont des arcs orientés ;
- un temps de parcours par tronçon qui dépend du trafic (par exemple la fonction BPR) ;
- une simulation qui avance dans le temps (minute par minute, ou véhicule par véhicule).

## 1. Le principe

On ne simule pas chaque voiture qui freine et redémarre. On ajoute **un temps d'attente au bout de chaque tronçon**,
qui dépend du type de carrefour où il arrive et du trafic du moment :

```
temps d'un tronçon = temps de parcours (selon le trafic) + attente au carrefour d'arrivée
```

C'est simple à coder, rapide à calculer, et cela suffit pour que les feux et les stops pèsent sur le choix
d'itinéraire.

## 2. Donner un type à chaque carrefour

| Type | Où le mettre | Ce qui se passe |
|---|---|---|
| Feu | croisement de deux grandes routes | on attend si le feu est rouge |
| Stop | petite route qui débouche sur une plus grande | arrêt complet, puis attente d'un trou dans le trafic |
| Cédez-le-passage | idem, moins strict (aussi pour l'entrée d'un rond-point) | comme le stop, avec un arrêt plus court |
| Aucun | simple virage (2 routes seulement) | pas d'attente |

Deux façons de choisir le type :

- **Données OpenStreetMap.** Les nœuds portent déjà `highway=traffic_signals` (feu), `highway=stop` et
  `highway=give_way` (cédez). Attention : après une simplification du graphe, ces nœuds ne tombent pas toujours
  exactement sur un carrefour. Nous rattachons chaque panneau au carrefour le plus proche, à moins de 30 m.
- **Règle**, si les données manquent ou si le réseau est inventé :
  - feu là où deux routes principales se croisent ;
  - stop (ou cédez) partout ailleurs ;
  - rien quand le nœud n'a que 2 voisins (c'est un coude de la route, pas un carrefour).

Sur une grille synthétique, nous avons mis des feux sur la ligne et la colonne du milieu (les axes principaux),
des stops ailleurs, et rien dans les 4 coins.

## 3. Dire qui est prioritaire

À un stop ou un cédez, une route passe sans s'arrêter et l'autre attend. Règle simple :

- la route **de meilleure classe** est prioritaire (autoroute > nationale > primaire > secondaire > rue) ;
- les tronçons **alignés** avec elle (moins de 30° d'écart de direction) sont prioritaires aussi : c'est la même
  route qui continue de l'autre côté du carrefour ;
- tous les autres tronçons qui arrivent au carrefour doivent céder.

Sur une grille où toutes les rues se valent, on peut alterner en damier : `(ligne + colonne) % 2` décide si c'est
la rue horizontale ou la verticale qui est prioritaire.

## 4. Calculer l'attente

### Au stop (et au cédez)

L'attente dépend de la charge de la route prioritaire, mesurée par le rapport volume / capacité (v/c) :

```
attente_stop = min(arrêt + 30 × (v/c)², 60)      en secondes
arrêt = 6 s pour un stop, 3 s pour un cédez-le-passage
```

| Route prioritaire | v/c | Attente au stop |
|---|---:|---:|
| vide | 0 | 6 s |
| moyennement chargée | 0,5 | 13,5 s |
| chargée | 0,9 | 30 s |
| saturée | 1,5 (plafond) | 60 s (maximum) |

Comme v/c change au cours de la journée, l'attente est plus longue en heure de pointe. La voiture qui arrive par
la route prioritaire n'attend pas.

### Au feu

Un cycle fixe de 90 s. La route principale reçoit 55 % du vert, l'autre 45 %. Chaque feu a un décalage aléatoire
dans le cycle (sinon tous les feux seraient synchronisés).

```
position = (heure_en_secondes - décalage) % 90
attente_feu = 0                         si position < durée du vert de cette route
            = (90 - position) + 3       sinon (3 s pour redémarrer)
```

Si ton algorithme d'itinéraire (Dijkstra, agent RL, etc.) a besoin d'un coût fixe, utilise l'**attente moyenne**
au feu, qui ne dépend pas de l'instant d'arrivée :

```
attente_moyenne_feu = rouge² / (2 × cycle) + 3 × rouge / cycle      (rouge = cycle - vert, en secondes)
```

Dans notre projet, l'agent ne voit que cette moyenne, alors que la voiture subit l'attente réelle (selon la phase
du cycle). Cette différence reproduit une incertitude qui existe aussi dans la réalité.

## 5. Le code (Python, à adapter)

```python
import random

CYCLE = 90            # durée d'un cycle de feu, en secondes
ARRET = {"stop": 6, "cedez": 3}
ATTENTE_MAX = 60


class Carrefour:
    def __init__(self, type_, prioritaires=(), vert=None):
        self.type = type_                        # "feu", "stop", "cedez" ou "aucun"
        self.prioritaires = set(prioritaires)    # tronçons qui arrivent par la route prioritaire
        self.vert = vert or {}                   # feu : {tronçon: durée du vert en secondes}
        self.decalage = random.uniform(0, CYCLE)


def attente(carrefour, troncon_arrivee, heure_s, vc_prioritaire):
    """Secondes perdues en arrivant au carrefour par troncon_arrivee, à l'instant heure_s.
    vc_prioritaire : volume / capacité de la route prioritaire à cet instant."""
    if carrefour.type == "feu":
        pos = (heure_s - carrefour.decalage) % CYCLE
        vert = carrefour.vert.get(troncon_arrivee, CYCLE / 2)
        return 0.0 if pos < vert else (CYCLE - pos) + 3
    if carrefour.type in ARRET:
        if troncon_arrivee in carrefour.prioritaires:
            return 0.0
        return min(ARRET[carrefour.type] + 30 * min(vc_prioritaire, 1.5) ** 2, ATTENTE_MAX)
    return 0.0
```

Construction d'un feu à un croisement de deux routes (A = route principale, B = route secondaire) :

```python
vert = {}
for t in troncons_arrivant_par_A:
    vert[t] = 0.55 * CYCLE
for t in troncons_arrivant_par_B:
    vert[t] = 0.45 * CYCLE
feu = Carrefour("feu", vert=vert)
```

Attention : avec un seul décalage, les deux routes seraient vertes en même temps. Il faut que le vert de B commence
quand celui de A finit. Pour B, utilise `position = (heure_s - decalage - vert_A) % CYCLE`, ou stocke un début de
vert par tronçon, comme nous le faisons.

Dans la boucle de simulation, quand une voiture arrive au bout d'un tronçon :

```python
heure_s += temps_parcours(troncon, heure_s)
c = carrefours[noeud_arrivee]
vc = max(volume[t] / capacite[t] for t in c.prioritaires) if c.prioritaires else 0.0
heure_s += attente(c, troncon, heure_s, vc)
```

## 6. Facultatif : les virages et le risque

Nous comptons aussi le temps perdu pour tourner et un niveau de danger par manœuvre. C'est utile si ton algorithme
doit choisir des trajets plus sûrs, pas seulement plus rapides.

| Manœuvre | Temps perdu | Points de risque |
|---|---:|---:|
| Tout droit | 0 s | 0 |
| À droite | 4 s | 1 |
| À gauche à un feu | 7 s | 1 (protégé par le feu) |
| À gauche sans feu | 7 s | 3 (on coupe le flux d'en face) |
| En plus : repartir d'un stop | | +1 |

Le type de virage se déduit de l'angle entre la direction d'arrivée et celle de départ : moins de 30° = tout droit,
plus de 150° = demi-tour, sinon droite ou gauche selon le signe de l'angle (attention au sens de circulation).
Dans la récompense ou le coût, un point de risque vaut λ minutes : nous prenons λ = 0,2, 0,5 ou 1,5 selon le
profil (rapide, équilibré, sûr).

Si tu ajoutes le risque au coût d'un Dijkstra ou d'un agent, compte-le pour **toutes** les manœuvres jusqu'à
l'arrivée, pas seulement pour la prochaine. Sinon, avec un λ élevé, le véhicule repousse indéfiniment un virage à
gauche et tourne en rond : nous avons eu ce bug.

## 7. Les ronds-points

Nous ne les avons pas modélisés à part : un petit rond-point est fusionné en un seul carrefour de type
« cédez-le-passage ». Pour faire mieux :

- repérer les routes de l'anneau (dans OSM : `junction=roundabout`, à garder lors du téléchargement) ;
- rendre l'anneau prioritaire et faire céder les entrées (même formule que le cédez, avec le v/c de l'anneau) ;
- limiter la vitesse sur l'anneau (environ 30 km/h) ;
- ne pas compter de « virage à gauche sans feu » à l'intérieur, mais 1 point de risque à l'entrée.

## 8. Régler les valeurs

Les nombres de ce guide (6 s, 3 s, 30, 60 s, cycle de 90 s, 55 % du vert) sont nos réglages, pas des valeurs
universelles. Pour qu'ils collent à la réalité :

1. choisir une vingtaine de trajets réels ;
2. récupérer leurs temps de trajet (TomTom Routing, Google Maps) à une heure donnée, avec et sans trafic ;
3. comparer avec le simulateur, d'abord sans trafic (cela règle les vitesses et les attentes aux carrefours),
   puis en heure de pointe (cela règle la demande) ;
4. ajuster jusqu'à obtenir un rapport simulé / réel proche de 1 et une bonne corrélation entre trajets.

Après calage, nous obtenons un rapport simulé / TomTom de 1,00 et une corrélation de 0,86 sur 20 trajets.
Sans trafic, les feux, les stops et les virages ajoutent environ 12 % au temps de trajet (congestion de 1,12
à 3 h du matin).
