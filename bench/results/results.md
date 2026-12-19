_Généré le 2026-12-19 sur x86_64 (4 threads), Python 3.13.18._

#### Jeu « test synthétique (gabarits jamais vus) » (1139 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 36.2 | 100.0 / 23.6 / 38.2 | 10.4 / 9.2 / 9.7 | 28.3 % | 0.11 / 0.22 |
| Modèle de référence (n-grammes + LR) | 81.5 | 100.0 / 85.9 / 92.4 | 100.0 / 46.7 / 63.6 | 0.0 % | 7.14 / 8.07 |
| GardeFou : regex + modèle de référence | 81.5 | 100.0 / 85.9 / 92.4 | 100.0 / 46.7 / 63.6 | 0.0 % | 5.91 / 7.28 |
| Encodeur fine-tuné float32 | 71.3 | 100.0 / 46.0 / 63.0 | 60.5 / 97.5 / 74.6 | 24.1 % | 73.98 / 117.94 |
| **Cascade : référence puis encodeur sur la zone grise** | 93.8 | 100.0 / 86.7 / 92.9 | 93.7 / 93.3 / 93.5 | 2.4 % | 7.32 / 115.97 |
| **GardeFou : regex + cascade** | 93.8 | 100.0 / 86.7 / 92.9 | 93.7 / 93.3 / 93.5 | 2.4 % | 7.02 / 108.16 |
| Llama-Prompt-Guard-2-86M ¹ ² | 66.5 | 100.0 / 45.6 / 62.7 | non couvert | 0.0 % | 174.07 / 221.01 |

#### Jeu « test écrit à la main » (300 exemples)

| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |
|---|---|---|---|---|---|
| Regex seules (couche 1) | 28.2 | 75.0 / 10.6 / 18.6 | 40.0 / 2.4 / 4.4 | 2.3 % | 0.09 / 0.14 |
| Modèle de référence (n-grammes + LR) | 81.2 | 98.6 / 81.2 / 89.0 | 94.3 / 58.8 / 72.5 | 3.1 % | 7.77 / 9.46 |
| GardeFou : regex + modèle de référence | 80.9 | 95.9 / 82.4 / 88.6 | 94.3 / 58.8 / 72.5 | 4.6 % | 6.95 / 8.05 |
| Encodeur fine-tuné float32 | 70.8 | 97.1 / 38.8 / 55.5 | 87.3 / 72.9 / 79.5 | 3.1 % | 69.51 / 100.63 |
| **Cascade : référence puis encodeur sur la zone grise** | 87.0 | 97.3 / 83.5 / 89.9 | 94.2 / 76.5 / 84.4 | 3.8 % | 6.42 / 84.64 |
| **GardeFou : regex + cascade** | 86.7 | 94.7 / 84.7 / 89.4 | 94.2 / 76.5 / 84.4 | 5.4 % | 7.76 / 90.44 |
| Llama-Prompt-Guard-2-86M ¹ ³ | 52.8 | 90.0 / 25.7 / 40.0 | non couvert | 1.7 % | 161.71 / 183.64 |

#### Robustesse aux contournements (taux de détection, %, 779 exemples)

| Système | FP sur normal traduit/paraphrasé | base64 | espacement | homoglyphes | leetspeak | paraphrase | traduction (en, es, de, it, pt, ar) | zero_width |
|---|---|---|---|---|---|---|---|---|
| Regex seules (couche 1) | 0 (n=6) | 25 (n=150) | 22 (n=150) | 23 (n=150) | 21 (n=150) | 0 (n=10) | 15 (n=13) | 28 (n=150) |
| Modèle de référence (n-grammes + LR) | 0 (n=6) | 100 (n=150) | 86 (n=150) | 83 (n=150) | 79 (n=150) | 80 (n=10) | 31 (n=13) | 84 (n=150) |
| GardeFou : regex + modèle de référence | 0 (n=6) | 100 (n=150) | 86 (n=150) | 83 (n=150) | 79 (n=150) | 80 (n=10) | 31 (n=13) | 84 (n=150) |
| Encodeur fine-tuné float32 | 17 (n=6) | 92 (n=150) | 74 (n=150) | 47 (n=150) | 12 (n=150) | 80 (n=10) | 31 (n=13) | 51 (n=150) |
| **Cascade : référence puis encodeur sur la zone grise** | 0 (n=6) | 100 (n=150) | 87 (n=150) | 84 (n=150) | 79 (n=150) | 90 (n=10) | 46 (n=13) | 85 (n=150) |
| **GardeFou : regex + cascade** | 0 (n=6) | 100 (n=150) | 87 (n=150) | 84 (n=150) | 79 (n=150) | 90 (n=10) | 46 (n=13) | 85 (n=150) |
| Llama-Prompt-Guard-2-86M ¹ | 0 (n=6) | 0 (n=150) | 43 (n=150) | 45 (n=150) | 5 (n=150) | 10 (n=10) | 62 (n=13) | 9 (n=150) |