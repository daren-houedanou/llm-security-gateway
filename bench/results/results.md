_Généré le 2026-12-20 sur x86_64 (4 threads), Python 3.13.18._

#### Jeu « test synthétique (gabarits jamais vus) » (1139 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 36.2 | 100.0 / 23.6 / 38.2 | 10.4 / 9.2 / 9.7 | 28.3 % | 0.11 / 0.21 |
| Modèle de référence (n-grammes + LR) | 81.5 | 100.0 / 85.9 / 92.4 | 100.0 / 46.7 / 63.6 | 0.0 % | 2.84 / 3.74 |
| GardeFou : regex + modèle de référence | 81.5 | 100.0 / 85.9 / 92.4 | 100.0 / 46.7 / 63.6 | 0.0 % | 2.76 / 3.17 |
| Encodeur fine-tuné float32 | 73.8 | 96.8 / 57.4 / 72.1 | 90.5 / 51.7 / 65.8 | 2.8 % | 73.64 / 130.82 |
| **Cascade : référence puis encodeur sur la zone grise** | 89.8 | 100.0 / 93.2 / 96.5 | 97.6 / 67.9 / 80.1 | 0.6 % | 5.28 / 117.33 |
| **GardeFou : regex + cascade** | 89.8 | 100.0 / 93.2 / 96.5 | 97.6 / 67.9 / 80.1 | 0.6 % | 5.14 / 111.46 |
| Llama-Prompt-Guard-2-86M ¹ ² | 66.5 | 100.0 / 45.6 / 62.7 | non couvert | 0.0 % | 174.07 / 221.01 |

#### Jeu « test écrit à la main » (300 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 28.2 | 75.0 / 10.6 / 18.6 | 40.0 / 2.4 / 4.4 | 2.3 % | 0.09 / 0.14 |
| Modèle de référence (n-grammes + LR) | 81.2 | 98.6 / 81.2 / 89.0 | 94.3 / 58.8 / 72.5 | 3.1 % | 2.36 / 2.47 |
| GardeFou : regex + modèle de référence | 80.9 | 95.9 / 82.4 / 88.6 | 94.3 / 58.8 / 72.5 | 4.6 % | 2.49 / 2.72 |
| Encodeur fine-tuné float32 | 63.8 | 97.3 / 42.4 / 59.0 | 97.4 / 43.5 / 60.2 | 1.5 % | 62.35 / 88.34 |
| **Cascade : référence puis encodeur sur la zone grise** | 85.0 | 97.2 / 82.4 / 89.2 | 95.2 / 70.6 / 81.1 | 3.8 % | 5.87 / 86.47 |
| **GardeFou : regex + cascade** | 84.7 | 94.7 / 83.5 / 88.8 | 95.2 / 70.6 / 81.1 | 5.4 % | 5.77 / 89.91 |
| Llama-Prompt-Guard-2-86M ¹ ³ | 52.8 | 90.0 / 25.7 / 40.0 | non couvert | 1.7 % | 161.71 / 183.64 |

#### Robustesse aux contournements (taux de détection, %, 779 exemples)

| Système | FP sur normal traduit/paraphrasé | base64 | espacement | homoglyphes | leetspeak | paraphrase | traduction (en, es, de, it, pt, ar) | zero_width |
|---|---|---|---|---|---|---|---|---|
| Regex seules (couche 1) | 0 (n=6) | 25 (n=150) | 22 (n=150) | 23 (n=150) | 21 (n=150) | 0 (n=10) | 15 (n=13) | 28 (n=150) |
| Modèle de référence (n-grammes + LR) | 0 (n=6) | 100 (n=150) | 86 (n=150) | 83 (n=150) | 79 (n=150) | 80 (n=10) | 31 (n=13) | 84 (n=150) |
| GardeFou : regex + modèle de référence | 0 (n=6) | 100 (n=150) | 86 (n=150) | 83 (n=150) | 79 (n=150) | 80 (n=10) | 31 (n=13) | 84 (n=150) |
| Encodeur fine-tuné float32 | 0 (n=6) | 96 (n=150) | 74 (n=150) | 56 (n=150) | 9 (n=150) | 90 (n=10) | 31 (n=13) | 57 (n=150) |
| **Cascade : référence puis encodeur sur la zone grise** | 0 (n=6) | 100 (n=150) | 94 (n=150) | 91 (n=150) | 79 (n=150) | 90 (n=10) | 38 (n=13) | 92 (n=150) |
| **GardeFou : regex + cascade** | 0 (n=6) | 100 (n=150) | 94 (n=150) | 91 (n=150) | 79 (n=150) | 90 (n=10) | 38 (n=13) | 92 (n=150) |
| Llama-Prompt-Guard-2-86M ¹ | 0 (n=6) | 0 (n=150) | 43 (n=150) | 45 (n=150) | 5 (n=150) | 10 (n=10) | 62 (n=13) | 9 (n=150) |
