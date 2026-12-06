12 trajets de test par scénario ; agents : moyenne des graines. Retard : minutes après l'heure limite (0 si à l'heure, 30 si non arrivé).

| scenario   | plage   | methode                              |   a_l_heure_% |   retard_moyen_min |   temps_moyen |   temps_p90 |   risque_moyen |   cout_profil |   taux_arrivee_% |
|:-----------|:--------|:-------------------------------------|--------------:|-------------------:|--------------:|------------:|---------------:|--------------:|-----------------:|
| normal     | serree  | Dijkstra recalcul (trafic actuel)    |        50     |              0.63  |        19.591 |      28.789 |          9     |        28.408 |          100     |
| normal     | serree  | Dijkstra recalcul (prédictions ANN)  |        50     |              0.63  |        19.591 |      28.789 |          9     |        28.408 |          100     |
| normal     | serree  | A priori seul (f = 0)                |        41.667 |              3.659 |        18.432 |      24.646 |         11.083 |        36.528 |           91.667 |
| normal     | serree  | D3QN résiduel avec ANN               |        41.667 |              3.895 |        22.9   |      33.199 |         12.333 |        36.608 |          100     |
| normal     | serree  | D3QN résiduel avec ANN (λ en entrée) |        41.667 |              1.642 |        20.645 |      30.504 |          9.833 |        29.52  |          100     |
| normal     | serree  | D3QN résiduel avec ANN (ponctualité) |        41.667 |              5.463 |        17.708 |      25.258 |         28.333 |        53.992 |           83.333 |
| normal     | serree  | Oracle (futur connu)                 |        50     |              0.34  |        19.301 |      27.803 |          9.25  |        28.493 |          100     |
| normal     | souple  | Dijkstra recalcul (trafic actuel)    |        83.333 |              0.554 |        19.591 |      28.789 |          9     |        28.408 |          100     |
| normal     | souple  | Dijkstra recalcul (prédictions ANN)  |        83.333 |              0.554 |        19.591 |      28.789 |          9     |        28.408 |          100     |
| normal     | souple  | A priori seul (f = 0)                |        75     |              2.991 |        18.432 |      24.646 |         11.083 |        36.528 |           91.667 |
| normal     | souple  | D3QN résiduel avec ANN               |        75     |              3.424 |        22.9   |      33.199 |         12.333 |        36.608 |          100     |
| normal     | souple  | D3QN résiduel avec ANN (λ en entrée) |        83.333 |              1.463 |        20.645 |      30.504 |          9.833 |        29.52  |          100     |
| normal     | souple  | D3QN résiduel avec ANN (ponctualité) |        75     |              5.187 |        17.708 |      25.258 |         28.333 |        53.992 |           83.333 |
| normal     | souple  | Oracle (futur connu)                 |        91.667 |              0.309 |        19.301 |      27.803 |          9.25  |        28.493 |          100     |
| perturbe   | serree  | Dijkstra recalcul (trafic actuel)    |        58.333 |              0.181 |        22.121 |      30.425 |          9.5   |        31.305 |          100     |
| perturbe   | serree  | Dijkstra recalcul (prédictions ANN)  |        58.333 |              0.181 |        22.091 |      30.425 |          9.5   |        31.274 |          100     |
| perturbe   | serree  | A priori seul (f = 0)                |        50     |              4.028 |        21.288 |      27.206 |         11.333 |        40.238 |           91.667 |
| perturbe   | serree  | D3QN résiduel avec ANN               |        50     |              0.607 |        22.646 |      30.425 |          8.25  |        29.955 |          100     |
| perturbe   | serree  | D3QN résiduel avec ANN (λ en entrée) |        58.333 |              0.556 |        22.666 |      30.425 |         10.167 |        32.524 |          100     |
| perturbe   | serree  | D3QN résiduel avec ANN (ponctualité) |        41.667 |              5.282 |        25.486 |      30.782 |         28     |        48.508 |           91.667 |
| perturbe   | serree  | Oracle (futur connu)                 |        58.333 |              0.167 |        22.076 |      30.425 |         11.083 |        33.018 |          100     |
| perturbe   | souple  | Dijkstra recalcul (trafic actuel)    |        91.667 |              0.252 |        22.121 |      30.425 |          9.5   |        31.305 |          100     |
| perturbe   | souple  | Dijkstra recalcul (prédictions ANN)  |        91.667 |              0.252 |        22.091 |      30.425 |          9.5   |        31.274 |          100     |
| perturbe   | souple  | A priori seul (f = 0)                |        83.333 |              3.426 |        21.288 |      27.206 |         11.333 |        40.238 |           91.667 |
| perturbe   | souple  | D3QN résiduel avec ANN               |        91.667 |              0.377 |        22.646 |      30.425 |          8.25  |        29.955 |          100     |
| perturbe   | souple  | D3QN résiduel avec ANN (λ en entrée) |        91.667 |              0.627 |        22.666 |      30.425 |         10.167 |        32.524 |          100     |
| perturbe   | souple  | D3QN résiduel avec ANN (ponctualité) |        75     |              5.287 |        25.486 |      30.782 |         28.333 |        48.45  |           91.667 |
| perturbe   | souple  | Oracle (futur connu)                 |        91.667 |              0.252 |        22.076 |      30.425 |         11.083 |        33.018 |          100     |
