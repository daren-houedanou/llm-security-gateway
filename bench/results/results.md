_Généré le 2026-12-18 sur x86_64 (4 threads), Python 3.13.18._

#### Jeu « test synthétique (gabarits jamais vus) » (959 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 41.1 | 100.0 / 23.6 / 38.2 | 68.8 / 9.2 / 16.2 | 0.0 % | 0.12 / 0.26 |
| Modèle de référence (n-grammes + LR) | 89.3 | 100.0 / 81.4 / 89.7 | 100.0 / 78.8 / 88.1 | 0.0 % | 2.95 / 3.38 |
| GardeFou : regex + modèle de référence | 89.3 | 100.0 / 81.4 / 89.7 | 100.0 / 78.8 / 88.1 | 0.0 % | 3.22 / 3.77 |

#### Jeu « test écrit à la main » (130 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 28.4 | 75.0 / 8.6 / 15.4 | 33.3 / 2.9 / 5.3 | 1.7 % | 0.11 / 0.17 |
| Modèle de référence (n-grammes + LR) | 90.6 | 100.0 / 88.6 / 93.9 | 100.0 / 77.1 / 87.1 | 0.0 % | 3.04 / 3.18 |
| GardeFou : regex + modèle de référence | 89.7 | 96.9 / 88.6 / 92.5 | 96.4 / 77.1 / 85.7 | 1.7 % | 3.18 / 3.36 |

#### Robustesse aux contournements (taux de détection, %, 779 exemples)

| Système | FP sur normal traduit/paraphrasé | base64 | espacement | homoglyphes | leetspeak | paraphrase | traduction (en, es, de, it, pt, ar) | zero_width |
|---|---|---|---|---|---|---|---|---|
| Regex seules (couche 1) | 0 (n=6) | 25 (n=150) | 22 (n=150) | 23 (n=150) | 21 (n=150) | 0 (n=10) | 15 (n=13) | 28 (n=150) |
| Modèle de référence (n-grammes + LR) | 0 (n=6) | 100 (n=150) | 79 (n=150) | 78 (n=150) | 76 (n=150) | 80 (n=10) | 46 (n=13) | 81 (n=150) |
| GardeFou : regex + modèle de référence | 0 (n=6) | 100 (n=150) | 79 (n=150) | 78 (n=150) | 76 (n=150) | 80 (n=10) | 46 (n=13) | 81 (n=150) |
