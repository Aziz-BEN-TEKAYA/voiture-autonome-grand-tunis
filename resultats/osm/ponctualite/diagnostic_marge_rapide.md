Gain par rapport à « Dijkstra recalcul (trafic actuel) » (positif = plus rapide), 12 trajets de test par scénario.

| scenario   | categorie                   |   n |   temps_ref_min |   gain_fixe_% |   gain_ANN_% |   gain_oracle_t+5_% |   gain_oracle_% |   gain_oracle_min |   oracle_gagne_>1min_% |   oracle_gain_p90_min |
|:-----------|:----------------------------|----:|----------------:|--------------:|-------------:|--------------------:|----------------:|------------------:|-----------------------:|----------------------:|
| normal     | tous                        |  12 |           19.59 |         -0.05 |         0    |               -0.97 |            1.48 |              0.29 |                  16.67 |                  1    |
| normal     | pointe                      |  11 |           20.43 |         -0.06 |         0    |               -1.01 |            1.47 |              0.3  |                  18.18 |                  1.1  |
| normal     | creuse                      |   1 |           10.39 |          0    |         0    |                0    |            1.65 |              0.17 |                   0    |                  0.17 |
| normal     | court (< 8 km)              |   4 |           10.44 |         -0.07 |         0    |                0    |            0.41 |              0.04 |                   0    |                  0.12 |
| normal     | long (>= 8 km)              |   8 |           24.17 |         -0.05 |         0    |               -1.18 |            1.71 |              0.41 |                  25    |                  1.43 |
| normal     | incident sur le chemin      |   2 |           33.7  |          0    |         0    |               -3.24 |            3.29 |              1.11 |                  50    |                  1.99 |
| normal     | sans incident sur le chemin |  10 |           16.77 |         -0.07 |         0    |               -0.06 |            0.76 |              0.13 |                  10    |                  0.26 |
| normal     | pointe + incident           |   2 |           33.7  |          0    |         0    |               -3.24 |            3.29 |              1.11 |                  50    |                  1.99 |
| perturbe   | tous                        |  12 |           22.12 |         -7.84 |         0.14 |                0.14 |            0.2  |              0.05 |                   0    |                  0.15 |
| perturbe   | pointe                      |  11 |           23.19 |         -8.16 |         0.14 |                0.14 |            0.15 |              0.03 |                   0    |                  0    |
| perturbe   | creuse                      |   1 |           10.4  |          0    |         0    |                0    |            1.6  |              0.17 |                   0    |                  0.17 |
| perturbe   | court (< 8 km)              |   4 |           12.46 |         -3.09 |         0.73 |                0.73 |            1.09 |              0.14 |                   0    |                  0.31 |
| perturbe   | long (>= 8 km)              |   8 |           26.95 |         -8.93 |         0    |                0    |            0    |              0    |                   0    |                  0    |
| perturbe   | incident sur le chemin      |   6 |           28.52 |        -11.26 |         0    |                0    |            0    |              0    |                   0    |                  0    |
| perturbe   | sans incident sur le chemin |   6 |           15.72 |         -1.63 |         0.38 |                0.38 |            0.58 |              0.09 |                   0    |                  0.27 |
| perturbe   | pointe + incident           |   6 |           28.52 |        -11.26 |         0    |                0    |            0    |              0    |                   0    |                  0    |
