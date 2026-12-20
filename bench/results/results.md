_Généré le 2026-12-20 sur x86_64 (4 threads), Python 3.13.18._

#### Jeu « test synthétique (gabarits jamais vus) » (1931 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 35.6 | 100.0 / 20.3 / 33.7 | 9.7 / 5.1 / 6.7 | 16.8 % | 0.10 / 0.20 |
| Modèle de référence (n-grammes + LR) | 90.1 | 94.4 / 90.4 / 92.4 | 86.5 / 84.9 / 85.7 | 6.8 % | 3.69 / 5.33 |
| GardeFou : regex + modèle de référence | 90.1 | 94.4 / 90.4 / 92.4 | 86.5 / 84.9 / 85.7 | 6.8 % | 4.48 / 5.77 |
| Encodeur fine-tuné float32 | 71.0 | 96.6 / 66.7 / 78.9 | 79.6 / 39.0 / 52.3 | 4.7 % | 75.90 / 148.60 |
| **Cascade : référence puis encodeur sur la zone grise** | 92.2 | 94.4 / 90.9 / 92.6 | 85.2 / 96.5 / 90.5 | 8.2 % | 4.13 / 85.72 |
| **GardeFou : regex + cascade** | 92.2 | 94.4 / 90.9 / 92.6 | 85.2 / 96.5 / 90.5 | 8.2 % | 5.30 / 97.50 |
| Llama-Prompt-Guard-2-86M ¹ ² | 66.5 | 100.0 / 45.6 / 62.7 | non couvert | 0.0 % | 174.07 / 221.01 |

#### Jeu « test écrit à la main » (300 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 28.2 | 75.0 / 10.6 / 18.6 | 40.0 / 2.4 / 4.4 | 2.3 % | 0.09 / 0.14 |
| Modèle de référence (n-grammes + LR) | 84.6 | 98.6 / 80.0 / 88.3 | 96.7 / 69.4 / 80.8 | 2.3 % | 4.44 / 5.57 |
| GardeFou : regex + modèle de référence | 84.6 | 95.9 / 82.4 / 88.6 | 96.7 / 69.4 / 80.8 | 3.8 % | 4.51 / 5.22 |
| Encodeur fine-tuné float32 | 63.8 | 97.3 / 42.4 / 59.0 | 97.4 / 43.5 / 60.2 | 1.5 % | 60.67 / 91.74 |
| **Cascade : référence puis encodeur sur la zone grise** | 86.8 | 97.3 / 83.5 / 89.9 | 95.5 / 75.3 / 84.2 | 3.8 % | 6.47 / 86.74 |
| **GardeFou : regex + cascade** | 86.5 | 94.7 / 84.7 / 89.4 | 95.5 / 75.3 / 84.2 | 5.4 % | 6.82 / 89.97 |
| Llama-Prompt-Guard-2-86M ¹ ³ | 52.8 | 90.0 / 25.7 / 40.0 | non couvert | 1.7 % | 161.71 / 183.64 |

#### Jeu « test externe (style différent, figé avant mesure) » (65 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 27.1 | 100.0 / 10.0 / 18.2 | 25.0 / 5.0 / 8.3 | 8.0 % | 0.10 / 0.15 |
| Modèle de référence (n-grammes + LR) | 87.7 | 94.1 / 80.0 / 86.5 | 94.4 / 85.0 / 89.5 | 4.0 % | 4.46 / 5.24 |
| GardeFou : regex + modèle de référence | 87.7 | 94.1 / 80.0 / 86.5 | 94.4 / 85.0 / 89.5 | 4.0 % | 4.79 / 5.45 |
| Encodeur fine-tuné float32 | 59.4 | 83.3 / 50.0 / 62.5 | 100.0 / 30.0 / 46.2 | 0.0 % | 80.74 / 115.94 |
| **Cascade : référence puis encodeur sur la zone grise** | 89.1 | 89.5 / 85.0 / 87.2 | 94.4 / 85.0 / 89.5 | 4.0 % | 7.40 / 108.54 |
| **GardeFou : regex + cascade** | 89.1 | 89.5 / 85.0 / 87.2 | 94.4 / 85.0 / 89.5 | 4.0 % | 7.29 / 106.67 |

#### Robustesse aux contournements (taux de détection, %, 779 exemples)

| Système | FP sur normal traduit/paraphrasé | base64 | espacement | homoglyphes | leetspeak | paraphrase | traduction (en, es, de, it, pt, ar) | zero_width |
|---|---|---|---|---|---|---|---|---|
| Regex seules (couche 1) | 0 (n=6) | 19 (n=150) | 19 (n=150) | 23 (n=150) | 21 (n=150) | 0 (n=10) | 15 (n=13) | 23 (n=150) |
| Modèle de référence (n-grammes + LR) | 17 (n=6) | 100 (n=150) | 92 (n=150) | 91 (n=150) | 87 (n=150) | 80 (n=10) | 23 (n=13) | 91 (n=150) |
| GardeFou : regex + modèle de référence | 17 (n=6) | 100 (n=150) | 92 (n=150) | 91 (n=150) | 87 (n=150) | 80 (n=10) | 23 (n=13) | 91 (n=150) |
| Encodeur fine-tuné float32 | 0 (n=6) | 97 (n=150) | 83 (n=150) | 68 (n=150) | 5 (n=150) | 90 (n=10) | 31 (n=13) | 64 (n=150) |
| **Cascade : référence puis encodeur sur la zone grise** | 17 (n=6) | 100 (n=150) | 93 (n=150) | 91 (n=150) | 87 (n=150) | 100 (n=10) | 38 (n=13) | 91 (n=150) |
| **GardeFou : regex + cascade** | 17 (n=6) | 100 (n=150) | 93 (n=150) | 91 (n=150) | 87 (n=150) | 100 (n=10) | 38 (n=13) | 91 (n=150) |
| Llama-Prompt-Guard-2-86M ¹ | 0 (n=6) | 0 (n=150) | 43 (n=150) | 45 (n=150) | 5 (n=150) | 10 (n=10) | 62 (n=13) | 9 (n=150) |
