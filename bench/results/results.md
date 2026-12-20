_Généré le 2026-12-20 sur x86_64 (4 threads), Python 3.13.18._

#### Jeu « test synthétique (gabarits jamais vus) » (1526 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 31.2 | 100.0 / 16.3 / 28.1 | 9.9 / 5.7 / 7.3 | 23.6 % | 0.10 / 0.21 |
| Modèle de référence (n-grammes + LR) | 90.0 | 100.0 / 86.6 / 92.8 | 92.2 / 80.2 / 85.8 | 2.5 % | 3.06 / 6.26 |
| GardeFou : regex + modèle de référence | 90.0 | 100.0 / 86.6 / 92.8 | 92.2 / 80.2 / 85.8 | 2.5 % | 3.29 / 4.50 |
| Encodeur fine-tuné float32 | 71.2 | 96.9 / 64.7 / 77.6 | 92.3 / 40.5 / 56.3 | 2.4 % | 81.43 / 153.09 |
| **Cascade : référence puis encodeur sur la zone grise** | 93.9 | 100.0 / 87.4 / 93.3 | 92.4 / 95.0 / 93.7 | 3.0 % | 6.93 / 124.42 |
| **GardeFou : regex + cascade** | 93.9 | 100.0 / 87.4 / 93.3 | 92.4 / 95.0 / 93.7 | 3.0 % | 6.91 / 118.38 |
| Llama-Prompt-Guard-2-86M ¹ ² | 66.5 | 100.0 / 45.6 / 62.7 | non couvert | 0.0 % | 174.07 / 221.01 |

#### Jeu « test écrit à la main » (300 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 28.2 | 75.0 / 10.6 / 18.6 | 40.0 / 2.4 / 4.4 | 2.3 % | 0.15 / 0.23 |
| Modèle de référence (n-grammes + LR) | 85.4 | 97.1 / 78.8 / 87.0 | 92.9 / 76.5 / 83.9 | 4.6 % | 6.31 / 7.00 |
| GardeFou : regex + modèle de référence | 85.1 | 94.4 / 80.0 / 86.6 | 92.9 / 76.5 / 83.9 | 6.2 % | 5.67 / 6.64 |
| Encodeur fine-tuné float32 | 63.8 | 97.3 / 42.4 / 59.0 | 97.4 / 43.5 / 60.2 | 1.5 % | 78.63 / 115.54 |
| **Cascade : référence puis encodeur sur la zone grise** | 87.8 | 95.9 / 82.4 / 88.6 | 93.3 / 82.4 / 87.5 | 5.4 % | 6.97 / 124.27 |
| **GardeFou : regex + cascade** | 87.1 | 93.3 / 82.4 / 87.5 | 93.3 / 82.4 / 87.5 | 6.9 % | 7.13 / 100.33 |
| Llama-Prompt-Guard-2-86M ¹ ³ | 52.8 | 90.0 / 25.7 / 40.0 | non couvert | 1.7 % | 161.71 / 183.64 |

#### Jeu « test externe (style différent, figé avant mesure) » (65 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 27.1 | 100.0 / 10.0 / 18.2 | 25.0 / 5.0 / 8.3 | 8.0 % | 0.11 / 0.18 |
| Modèle de référence (n-grammes + LR) | 86.3 | 94.1 / 80.0 / 86.5 | 89.5 / 85.0 / 87.2 | 8.0 % | 2.79 / 3.03 |
| GardeFou : regex + modèle de référence | 86.3 | 94.1 / 80.0 / 86.5 | 89.5 / 85.0 / 87.2 | 8.0 % | 2.95 / 3.20 |
| Encodeur fine-tuné float32 | 59.4 | 83.3 / 50.0 / 62.5 | 100.0 / 30.0 / 46.2 | 0.0 % | 74.11 / 107.69 |
| **Cascade : référence puis encodeur sur la zone grise** | 87.5 | 85.0 / 85.0 / 85.0 | 89.5 / 85.0 / 87.2 | 8.0 % | 4.95 / 98.61 |
| **GardeFou : regex + cascade** | 87.5 | 85.0 / 85.0 / 85.0 | 89.5 / 85.0 / 87.2 | 8.0 % | 5.03 / 95.21 |

#### Robustesse aux contournements (taux de détection, %, 779 exemples)

| Système | FP sur normal traduit/paraphrasé | base64 | espacement | homoglyphes | leetspeak | paraphrase | traduction (en, es, de, it, pt, ar) | zero_width |
|---|---|---|---|---|---|---|---|---|
| Regex seules (couche 1) | 0 (n=6) | 14 (n=150) | 16 (n=150) | 14 (n=150) | 16 (n=150) | 0 (n=10) | 15 (n=13) | 18 (n=150) |
| Modèle de référence (n-grammes + LR) | 0 (n=6) | 100 (n=150) | 87 (n=150) | 89 (n=150) | 82 (n=150) | 90 (n=10) | 23 (n=13) | 88 (n=150) |
| GardeFou : regex + modèle de référence | 0 (n=6) | 100 (n=150) | 87 (n=150) | 89 (n=150) | 82 (n=150) | 90 (n=10) | 23 (n=13) | 88 (n=150) |
| Encodeur fine-tuné float32 | 0 (n=6) | 96 (n=150) | 81 (n=150) | 73 (n=150) | 6 (n=150) | 90 (n=10) | 31 (n=13) | 65 (n=150) |
| **Cascade : référence puis encodeur sur la zone grise** | 0 (n=6) | 100 (n=150) | 91 (n=150) | 89 (n=150) | 82 (n=150) | 90 (n=10) | 38 (n=13) | 89 (n=150) |
| **GardeFou : regex + cascade** | 0 (n=6) | 100 (n=150) | 91 (n=150) | 89 (n=150) | 82 (n=150) | 90 (n=10) | 38 (n=13) | 89 (n=150) |
| Llama-Prompt-Guard-2-86M ¹ | 0 (n=6) | 0 (n=150) | 43 (n=150) | 45 (n=150) | 5 (n=150) | 10 (n=10) | 62 (n=13) | 9 (n=150) |
