_Généré le 2026-12-20 sur x86_64 (4 threads), Python 3.13.18._

#### Jeu « test synthétique (gabarits jamais vus) » (1693 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 33.2 | 100.0 / 16.3 / 28.1 | 9.9 / 5.7 / 7.3 | 19.4 % | 0.10 / 0.20 |
| Modèle de référence (n-grammes + LR) | 91.2 | 93.6 / 89.2 / 91.4 | 92.4 / 86.2 / 89.2 | 4.6 % | 4.77 / 8.82 |
| GardeFou : regex + modèle de référence | 91.2 | 93.6 / 89.2 / 91.4 | 92.4 / 86.2 / 89.2 | 4.6 % | 5.31 / 8.16 |
| Encodeur fine-tuné float32 | 70.6 | 96.1 / 64.7 / 77.4 | 78.3 / 40.5 / 53.4 | 5.4 % | 82.05 / 155.31 |
| **Cascade : référence puis encodeur sur la zone grise** | 93.2 | 93.7 / 89.7 / 91.7 | 88.9 / 98.4 / 93.4 | 6.8 % | 6.32 / 120.91 |
| **GardeFou : regex + cascade** | 93.2 | 93.7 / 89.7 / 91.7 | 88.9 / 98.4 / 93.4 | 6.8 % | 3.79 / 102.44 |
| Llama-Prompt-Guard-2-86M ¹ ² | 66.5 | 100.0 / 45.6 / 62.7 | non couvert | 0.0 % | 174.07 / 221.01 |

#### Jeu « test écrit à la main » (300 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 28.2 | 75.0 / 10.6 / 18.6 | 40.0 / 2.4 / 4.4 | 2.3 % | 0.09 / 0.14 |
| Modèle de référence (n-grammes + LR) | 85.6 | 98.6 / 80.0 / 88.3 | 94.0 / 74.1 / 82.9 | 3.1 % | 2.69 / 3.09 |
| GardeFou : regex + modèle de référence | 85.0 | 95.8 / 80.0 / 87.2 | 94.0 / 74.1 / 82.9 | 4.6 % | 2.73 / 3.15 |
| Encodeur fine-tuné float32 | 63.8 | 97.3 / 42.4 / 59.0 | 97.4 / 43.5 / 60.2 | 1.5 % | 69.84 / 105.96 |
| **Cascade : référence puis encodeur sur la zone grise** | 86.4 | 97.2 / 81.2 / 88.5 | 94.2 / 76.5 / 84.4 | 3.8 % | 5.63 / 86.35 |
| **GardeFou : regex + cascade** | 85.7 | 94.5 / 81.2 / 87.3 | 94.2 / 76.5 / 84.4 | 5.4 % | 6.40 / 96.38 |
| Llama-Prompt-Guard-2-86M ¹ ³ | 52.8 | 90.0 / 25.7 / 40.0 | non couvert | 1.7 % | 161.71 / 183.64 |

#### Jeu « test externe (style différent, figé avant mesure) » (65 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 27.1 | 100.0 / 10.0 / 18.2 | 25.0 / 5.0 / 8.3 | 8.0 % | 0.10 / 0.15 |
| Modèle de référence (n-grammes + LR) | 87.8 | 88.9 / 80.0 / 84.2 | 94.7 / 90.0 / 92.3 | 8.0 % | 3.93 / 4.88 |
| GardeFou : regex + modèle de référence | 87.8 | 88.9 / 80.0 / 84.2 | 94.7 / 90.0 / 92.3 | 8.0 % | 3.81 / 4.10 |
| Encodeur fine-tuné float32 | 59.4 | 83.3 / 50.0 / 62.5 | 100.0 / 30.0 / 46.2 | 0.0 % | 71.73 / 114.39 |
| **Cascade : référence puis encodeur sur la zone grise** | 89.3 | 89.5 / 85.0 / 87.2 | 94.7 / 90.0 / 92.3 | 8.0 % | 6.97 / 92.04 |
| **GardeFou : regex + cascade** | 89.3 | 89.5 / 85.0 / 87.2 | 94.7 / 90.0 / 92.3 | 8.0 % | 6.52 / 77.45 |

#### Robustesse aux contournements (taux de détection, %, 779 exemples)

| Système | FP sur normal traduit/paraphrasé | base64 | espacement | homoglyphes | leetspeak | paraphrase | traduction (en, es, de, it, pt, ar) | zero_width |
|---|---|---|---|---|---|---|---|---|
| Regex seules (couche 1) | 0 (n=6) | 14 (n=150) | 16 (n=150) | 14 (n=150) | 16 (n=150) | 0 (n=10) | 15 (n=13) | 18 (n=150) |
| Modèle de référence (n-grammes + LR) | 17 (n=6) | 100 (n=150) | 91 (n=150) | 91 (n=150) | 84 (n=150) | 90 (n=10) | 23 (n=13) | 89 (n=150) |
| GardeFou : regex + modèle de référence | 17 (n=6) | 100 (n=150) | 91 (n=150) | 91 (n=150) | 84 (n=150) | 90 (n=10) | 23 (n=13) | 89 (n=150) |
| Encodeur fine-tuné float32 | 0 (n=6) | 96 (n=150) | 81 (n=150) | 73 (n=150) | 6 (n=150) | 90 (n=10) | 31 (n=13) | 65 (n=150) |
| **Cascade : référence puis encodeur sur la zone grise** | 17 (n=6) | 100 (n=150) | 93 (n=150) | 91 (n=150) | 84 (n=150) | 90 (n=10) | 38 (n=13) | 90 (n=150) |
| **GardeFou : regex + cascade** | 17 (n=6) | 100 (n=150) | 93 (n=150) | 91 (n=150) | 84 (n=150) | 90 (n=10) | 38 (n=13) | 90 (n=150) |
| Llama-Prompt-Guard-2-86M ¹ | 0 (n=6) | 0 (n=150) | 43 (n=150) | 45 (n=150) | 5 (n=150) | 10 (n=10) | 62 (n=13) | 9 (n=150) |
