400 trajets de test par scénario ; agents : moyenne des graines. Retard : minutes après l'heure limite (0 si à l'heure, 30 si non arrivé).

| scenario   | plage   | methode                              |   a_l_heure_% |   retard_moyen_min |   temps_moyen |   temps_p90 |   risque_moyen |   cout_profil |   taux_arrivee_% |
|:-----------|:--------|:-------------------------------------|--------------:|-------------------:|--------------:|------------:|---------------:|--------------:|-----------------:|
| normal     | serree  | Dijkstra recalcul (trafic actuel)    |        66.25  |              0.324 |        17.473 |      25.976 |          8.99  |        24.066 |          100     |
| normal     | serree  | Dijkstra recalcul (prédictions ANN)  |        66.25  |              0.323 |        17.475 |      25.976 |          8.995 |        24.088 |          100     |
| normal     | serree  | A priori myope (f = 0)               |        50.75  |              1.978 |        18.26  |      28.073 |         11.558 |        31.022 |           96.5   |
| normal     | serree  | A priori seul (f = 0)                |        49.25  |              0.833 |        18.215 |      27.461 |          6.672 |        22.563 |          100     |
| normal     | serree  | D3QN résiduel avec ANN               |        50.5   |              1.351 |        18.66  |      28.2   |          9.558 |        25.962 |           99.917 |
| normal     | serree  | D3QN résiduel avec ANN (λ en entrée) |        49.167 |              0.891 |        18.244 |      27.573 |          6.901 |        22.749 |           99.917 |
| normal     | serree  | D3QN résiduel avec ANN (ponctualité) |        50.417 |              0.804 |        18.18  |      27.093 |          7.165 |        22.866 |          100     |
| normal     | serree  | Oracle (futur connu)                 |        70.5   |              0.243 |        17.299 |      25.805 |          9.33  |        24.075 |          100     |
| normal     | souple  | Dijkstra recalcul (trafic actuel)    |        95.25  |              0.094 |        17.473 |      25.976 |          8.99  |        24.066 |          100     |
| normal     | souple  | Dijkstra recalcul (prédictions ANN)  |        95.5   |              0.094 |        17.475 |      25.976 |          8.995 |        24.088 |          100     |
| normal     | souple  | A priori myope (f = 0)               |        81.5   |              1.532 |        18.26  |      28.073 |         11.558 |        31.022 |           96.5   |
| normal     | souple  | A priori seul (f = 0)                |        85.25  |              0.314 |        18.215 |      27.461 |          6.672 |        22.563 |          100     |
| normal     | souple  | D3QN résiduel avec ANN               |        80.583 |              0.84  |        18.66  |      28.2   |          9.558 |        25.962 |           99.917 |
| normal     | souple  | D3QN résiduel avec ANN (λ en entrée) |        84.333 |              0.363 |        18.244 |      27.573 |          6.901 |        22.749 |           99.917 |
| normal     | souple  | D3QN résiduel avec ANN (ponctualité) |        85.167 |              0.296 |        18.177 |      27.237 |          7.017 |        22.757 |          100     |
| normal     | souple  | Oracle (futur connu)                 |        97     |              0.066 |        17.299 |      25.805 |          9.33  |        24.075 |          100     |
