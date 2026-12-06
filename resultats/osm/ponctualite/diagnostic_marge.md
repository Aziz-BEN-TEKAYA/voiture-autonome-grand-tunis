Gain par rapport à « Dijkstra recalcul (trafic actuel) » (positif = plus rapide), 400 trajets de test par scénario.

| scenario   | categorie                   |   n |   temps_ref_min |   gain_fixe_% |   gain_ANN_% |   gain_oracle_t+5_% |   gain_oracle_% |   gain_oracle_min |   oracle_gagne_>1min_% |   oracle_gain_p90_min |
|:-----------|:----------------------------|----:|----------------:|--------------:|-------------:|--------------------:|----------------:|------------------:|-----------------------:|----------------------:|
| normal     | tous                        | 400 |           17.47 |         -0.28 |        -0.01 |                0.07 |            0.99 |              0.17 |                   7.25 |                  0.57 |
| normal     | pointe                      | 321 |           17.97 |         -0.35 |        -0.02 |                0.08 |            1.02 |              0.18 |                   7.17 |                  0.57 |
| normal     | creuse                      |  79 |           15.46 |          0.05 |         0    |                0    |            0.88 |              0.14 |                   7.59 |                  0.39 |
| normal     | court (< 8 km)              | 156 |           11.78 |         -0.23 |         0    |                0.04 |            1.03 |              0.12 |                   5.13 |                  0.47 |
| normal     | long (>= 8 km)              | 244 |           21.11 |         -0.3  |        -0.02 |                0.07 |            0.98 |              0.21 |                   8.61 |                  0.73 |
| normal     | incident sur le chemin      |  36 |           22.47 |         -0.91 |         0.08 |                0.6  |            2.45 |              0.55 |                  16.67 |                  1.82 |
| normal     | sans incident sur le chemin | 364 |           16.98 |         -0.2  |        -0.02 |               -0    |            0.8  |              0.14 |                   6.32 |                  0.51 |
| normal     | pointe + incident           |  33 |           22.46 |         -0.99 |         0.08 |                0.66 |            2.47 |              0.56 |                  15.15 |                  2.01 |
| perturbe   | tous                        | 400 |           19.88 |         -1.63 |         0.03 |                0.09 |            0.95 |              0.19 |                   6.75 |                  0.75 |
| perturbe   | pointe                      | 321 |           20.9  |         -1.92 |         0.04 |                0.11 |            0.94 |              0.2  |                   6.85 |                  0.75 |
| perturbe   | creuse                      |  79 |           15.73 |         -0.02 |         0    |                0    |            1    |              0.16 |                   6.33 |                  0.53 |
| perturbe   | court (< 8 km)              | 156 |           13.18 |         -0.83 |         0.18 |                0.17 |            1.25 |              0.16 |                   5.77 |                  0.57 |
| perturbe   | long (>= 8 km)              | 244 |           24.16 |         -1.9  |        -0.02 |                0.07 |            0.84 |              0.2  |                   7.38 |                  0.9  |
| perturbe   | incident sur le chemin      | 144 |           22.66 |         -3.32 |         0.03 |                0.14 |            1.14 |              0.26 |                   9.72 |                  0.99 |
| perturbe   | sans incident sur le chemin | 256 |           18.31 |         -0.45 |         0.04 |                0.06 |            0.81 |              0.15 |                   5.08 |                  0.56 |
| perturbe   | pointe + incident           | 130 |           23.23 |         -3.58 |         0.03 |                0.15 |            1.09 |              0.25 |                  10    |                  1.01 |
