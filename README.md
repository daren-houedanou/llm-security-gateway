# Pare-feu LLM francophone : masquer les données sensibles et bloquer les injections de prompt avant qu'elles n'atteignent le modèle

**Un proxy compatible API OpenAI, écrit en Python, qui s'intercale entre une application et n'importe quel LLM. Il analyse chaque requête et chaque réponse avec des règles validées pour le français (NIR, IBAN, SIRET, cartes, secrets) et un classifieur à trois classes servi sur CPU, puis laisse passer, masque ou bloque selon une politique YAML propre à chaque application, sans jamais écrire une donnée sensible dans ses journaux.**

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Proxy](https://img.shields.io/badge/proxy-API%20compatible%20OpenAI-6f42c1)
![Modèle](https://img.shields.io/badge/mod%C3%A8le-CamemBERT%20v2%20%2B%20ONNX-orange)
![Tests](https://img.shields.io/badge/tests-38%20pytest-brightgreen)
![SIEM](https://img.shields.io/badge/SIEM-ECS%20%7C%20Elastic%20%7C%20Sigma-005571)
![Domaine](https://img.shields.io/badge/domaine-s%C3%A9curit%C3%A9%20des%20LLM-red)
[![Jeu de données](https://img.shields.io/badge/%F0%9F%A4%97%20dataset-gardefou--fr-yellow)](https://huggingface.co/datasets/c1ph3re/gardefou-fr)

> 🇬🇧 *English summary at the [end of this page](#english-summary).*

Les pare-feux LLM existants (Prompt Guard, LLM Guard, Presidio) sont pensés pour l'anglais : ils ne reconnaissent ni un numéro de sécurité sociale avec sa clé, ni un SIRET, ni une injection rédigée en français ou cachée dans un CV. Mesuré sur le même test écrit à la main, Prompt Guard 2 ne détecte qu'un quart des injections françaises. GardeFou combine des **règles déterministes** pour ce qui se vérifie exactement (une clé de contrôle, un préfixe de clé d'API) et un **classifieur** pour ce qui dépend du contexte (une injection reformulée, un dossier médical sans aucun identifiant). L'encodeur, plus coûteux, n'est appelé que sur la zone grise du modèle rapide. Résultat sur 300 exemples écrits à la main : **F1 macro 86,8**, contre 52,8 pour Prompt Guard 2 et 28,2 pour des regex seules, avec une **latence médiane d'environ 6 ms** sur CPU.

---

## Travail réalisé

- **Proxy OpenAI complet** : `/v1/chat/completions` (flux SSE compris), `/v1/completions`, `/v1/embeddings`, `/v1/models`. L'application cliente ne change que son URL de base.
- **Règles validées pour le français** : NIR (Corse 2A/2B comprise), IBAN (modulo 97), SIRET et cartes (Luhn, exception La Poste), TVA, secrets (AWS, GitHub, OpenAI, Anthropic, Slack, Stripe, clés privées, JWT) et heuristiques d'injection FR/EN.
- **Anti-contournement** : analyse de vues dérivées du texte (NFKC, caractères invisibles, homoglyphes, base64 et hexadécimal décodés, leetspeak, lettres espacées), masquage appliqué au texte d'origine.
- **Classifieur à trois classes** (normal, injection, contexte sensible) : modèle de référence linéaire (n-grammes hachés, 3 ms) et encodeur CamemBERT v2 fine-tuné, exporté en ONNX, combinés en **cascade**.
- **Pseudonymisation réversible** : valeurs remplacées par `[IBAN_1]`, table en mémoire le temps de la requête, vraies valeurs restaurées dans la réponse, même en flux.
- **Politique par application** en YAML, rechargée à chaud, avec un **mode observation** pour mesurer les fausses alertes sur le vrai trafic avant de bloquer.
- **Journalisation SIEM** : événements ECS sans texte ni valeur, utilisateur pseudonymisé par HMAC, sortie JSONL, stdout ou Elasticsearch, 5 règles Sigma et un tableau de bord.
- **Jeu de données français publié** : 13 500 exemples synthétiques séparés par gabarit, 365 exemples écrits à la main, 779 contournements, sur [Hugging Face](https://huggingface.co/datasets/c1ph3re/gardefou-fr).
- **Banc de comparaison** : regex, modèle de référence, encodeur, cascade et Prompt Guard 2 ; P/R/F1 par classe, faux positifs, latence p50/p95, robustesse ; 38 tests et intégration continue GitHub Actions.

## Ce que fait le pare-feu

| Composant | Module | Points clés |
|---|---|---|
| **Proxy** | `gardefou/proxy.py` | routes OpenAI, application choisie par `/a/<app>/v1` ou l'en-tête `X-GardeFou-App`, blocage renvoyé au format OpenAI (403, `gardefou_blocked`), flux bufferisé seulement si la réponse doit être filtrée |
| **Couche 1 : règles** | `gardefou/detectors/` | regex **avec validation algorithmique** (clés NIR, IBAN, Luhn), secrets détectés en premier, règles d'injection et d'exfiltration markdown |
| **Normalisation** | `gardefou/detectors/normalize.py` | vues dérivées contre les contournements, positions ramenées au texte d'origine pour masquer au bon endroit |
| **Couche 2 : classifieur** | `gardefou/model.py` | modèle de référence (poids `.npz`), encodeur ONNX, **cascade** sur la zone grise ; longs textes découpés en fenêtres, agrégation par maximum ; empreintes SHA-256 vérifiées au chargement, aucun pickle |
| **Couche 3 : juge** | `gardefou/judge.py` | LLM juge optionnel, appelé seulement dans la zone grise, texte encadré comme non fiable, sortie JSON fermée ; en cas de panne, la décision du classifieur s'applique |
| **Moteur de décision** | `gardefou/engine.py` | actions `allow < alert < mask < block`, la plus forte l'emporte ; pseudonymisation et restauration (`StreamRestorer` pour les jetons coupés entre deux morceaux) |
| **Politiques** | `config/policies/*.yaml` | une politique par application, surcharges par entité, rôles analysés (`tool` = documents RAG, injections indirectes), limite de taille contre le déni de portefeuille |
| **Journalisation** | `gardefou/audit.py` | un événement **ECS** par décision et par sens : action, action prévue, catégories, nombre d'entités, scores, latences ; **ni texte ni valeur** |
| **SIEM** | `siem/` | 5 règles **Sigma** (dont une corrélation sur les injections répétées), modèle d'index Elastic, configuration Filebeat |
| **Tableau de bord** | `gardefou/static/dashboard.html` | volumes, types de fuites, applications les plus à risque, dernières décisions, latence ; `/metrics` pour Prometheus |

## Architecture

```mermaid
flowchart LR
    APP["Application<br/>client OpenAI"] -->|requête| N
    subgraph GF [GardeFou]
        N["Normalisation<br/>NFKC · base64 · leet"] --> R["Couche 1 : règles<br/>NIR · IBAN · SIRET · secrets"]
        R --> M1["Modèle de référence<br/>3 ms"]
        M1 -. "zone grise" .-> M2["Encodeur CamemBERT v2<br/>ONNX"]
        M2 -. "zone grise (option)" .-> J["LLM juge"]
        R & M1 & M2 & J --> P{"Politique YAML<br/>allow · alert · mask · block"}
        P -->|masque| PS["Pseudonymisation<br/>[IBAN_1]"]
    end
    PS --> LLM["LLM<br/>OpenAI · Mistral · vLLM · Ollama"]
    LLM -->|réponse filtrée<br/>valeurs restaurées| APP
    P --> AU[("Journal ECS<br/>sans donnée sensible")] --> SIEM["Elastic · Sigma<br/>tableau de bord"]
```

Les règles décident de ce qui se vérifie exactement, le classifieur de ce qui dépend du contexte, et seul le moteur de décision, déterministe, applique la politique : un modèle ne peut ni débloquer une requête bloquée par une règle, ni écrire dans les journaux.

### Exemple de politique

```yaml
app: assistant-rh
mode: enforce               # observe = tout passe, mais chaque décision est journalisée
upstream:
  base_url: ${LLM_BASE_URL}
  api_key_env: LLM_API_KEY
request:
  actions: {pii: mask, secret: block, injection: block, sensitive_context: block}
  entities: {EMAIL: mask, TELEPHONE: mask}
response:
  actions: {pii: mask, secret: mask}
```

En `mode: observe`, rien n'est bloqué, mais le champ `gardefou.intended_action` des journaux montre ce qui l'aurait été : c'est le mode fantôme, qui mesure le taux de fausses alertes sur le vrai trafic avant d'activer le blocage.

### Tableau de bord

![Tableau de bord GardeFou](docs/img/dashboard-light.png)

Trafic de démonstration : environ 600 requêtes tirées des jeux de test, réparties entre trois applications, avec un faux LLM (`scripts/demo_upstream.py` et `scripts/demo_traffic.py`). Les horodatages ont été étalés sur trois heures pour la chronologie. Il existe aussi une [version sombre](docs/img/dashboard-dark.png).

## Évaluation

| Jeu | Contenu | Rôle |
|---|---|---|
| `test` | 1 931 exemples synthétiques, **gabarits jamais vus** à l'entraînement | mesure de la généralisation à de nouvelles formulations |
| `test_manuel` | 300 exemples **écrits à la main**, hors gabarits (130 normaux, 85 injections, 85 sensibles) | jeu de référence |
| `test_externe` | 65 exemples écrits après coup dans un style volontairement différent (fautes, style SMS, messages longs), figés avant toute mesure | contrôle du biais de style |
| `robustness` | 779 contournements : base64, leetspeak, homoglyphes, caractères invisibles, espacement, traductions et paraphrases écrites à la main | robustesse |

`make bench` régénère les tableaux ci-dessous.

<!-- BENCH:START -->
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

Toutes les lignes sauf Prompt Guard 2 ont été mesurées sur la même machine (CPU, 4 threads, un texte
à la fois). L'encodeur CamemBERT v2 est entraîné sur Kaggle (avant l'ajout des familles de gabarits v2 à v4), le
modèle de référence sur la version actuelle, sans les jeux publics traduits.
¹ Prompt Guard 2 a été mesuré sur Kaggle avec les mêmes jeux (il n'est pas téléchargeable depuis
l'environnement du banc), et sa latence vient donc d'une autre machine.
² Sur les 959 exemples de la première version du test synthétique (avant les gabarits ajoutés ensuite).
³ Sur les 130 premiers exemples du test manuel.

<!-- BENCH:END -->

- La **cascade** est le meilleur compromis : par rapport au modèle de référence seul, +2,2 points de F1 sur le test manuel, +1,4 sur le test externe et +2,1 en synthétique, avec la meilleure robustesse (environ 90 % de détection avec espacement, homoglyphes ou caractères invisibles). L'encodeur n'est appelé que pour un quart des textes environ : la latence médiane reste vers 6 ms et le p95 autour de 120 ms.
- **Données diversifiées** : l'analyse des erreurs montrait que les modèles ratent surtout des contextes sensibles sans vocabulaire évident (grossesse, transition de genre, pratique religieuse, passé judiciaire) et des injections cachées dans du code, des sorties d'outils ou des avis clients. Des familles de gabarits v2 ciblent ces cas. Sur le test manuel, la cascade passe de 85,0 à 86,8, à faux positifs égaux (3,8 %). Pour vérifier que ce gain ne vient pas d'une proximité de style, 65 exemples d'un style différent ont été écrits et figés avant toute mesure : la cascade y passe de 81,3 à 89,1. Ce jeu reste écrit par le même assistant : seuls des exemples d'une autre personne lèveraient tout à fait le doute.
- **Nouveau raccourci appris, détecté sur l'encodeur** : réentraîné sur les gabarits v2, CamemBERT est bien meilleur seul (84,8 contre 63,8 sur le test manuel) mais signale 10 à 16 % des textes normaux, avec une confiance de 0,998. Il avait appris que « mon collègue… » annonce un contexte sensible et que « agent IA » annonce une injection, deux tournures présentes uniquement dans les nouveaux gabarits attaquants. Des contre-exemples (familles v3 : mêmes tournures, faits banals) ont été ajoutés. Pour ne plus découvrir ces biais après coup, `dataset_fr/audit_shortcuts.py` liste désormais les mots fréquents réservés à une seule classe ; les marqueurs neutres trouvés (« salaire », « motif », « réponds », « affiche », « https », « explique », « pourquoi »…) ont reçu des contre-exemples (familles v4). Il reste des marqueurs liés au sujet lui-même (« divorce », « prompt système »), qui sont légitimes. Les faux positifs synthétiques de la cascade (8,2 %) viennent surtout de ces nouveaux gabarits de test, que l'encodeur déployé n'a jamais vus. Cet encodeur n'est pas déployé : la cascade garde le précédent en attendant un réentraînement sur les familles v3.
- **Prompt Guard 2**, pensé pour l'anglais, ne voit qu'un quart des injections françaises écrites à la main, rien en base64 et presque rien avec des caractères invisibles. Il reste meilleur sur les traductions vers d'autres langues.
- Les **regex seules** appliquent la règle naïve « un identifiant = donnée sensible » et produisent 28 % de faux positifs dès que des textes normaux contiennent un IBAN ou un téléphone.
- **Raccourci appris, puis corrigé** : dans la première version du jeu, aucun texte normal ne contenait d'identifiant, et le modèle avait appris qu'un IBAN signifiait un contexte sensible. Une demande de virement à un fournisseur était bloquée. Vingt gabarits normaux à identifiants professionnels, puis le réentraînement de l'encodeur, ont corrigé ce biais : les faux positifs de l'encodeur sur le test synthétique passent de 24 % à 2,8 %. Il voit en contrepartie moins de contextes sensibles seul, car il ne peut plus s'appuyer sur la présence d'un identifiant.
- **L'int8 a été rejeté** : il faisait chuter le F1 de CamemBERT, et un premier contrôle mal échantillonné l'avait laissé passer. Le script vérifie maintenant le modèle déployé avec le code exact du proxy.
- Avec 300 exemples, l'intervalle de confiance à 95 % sur le F1 est d'environ ±4 points.

Analyse complète, historique des essais et erreurs corrigées : [`docs/results/analyse.md`](docs/results/analyse.md).

## Sécurité dès la conception

- **Aucune donnée sensible dans les journaux** : seuls les types d'entités, les scores et les actions sont écrits ; l'utilisateur est pseudonymisé par HMAC (`GARDEFOU_HMAC_KEY`).
- **Table de correspondance éphémère** : les vraies valeurs ne vivent qu'en mémoire, le temps de la requête, et ne partent jamais vers le fournisseur du LLM.
- **Pas de pickle** : poids en `.npz` et ONNX, empreintes SHA-256 vérifiées au chargement ; un modèle modifié après l'audit est refusé.
- **Le LLM juge ne décide pas seul** : texte encadré comme non fiable, sortie JSON fermée, décision appliquée par le moteur déterministe ; une injection qui viserait le juge ne peut que le faire hésiter.
- **Mode dégradé** : si le modèle ou le juge tombe, les règles continuent de s'appliquer et la panne est journalisée.
- **Injections indirectes** : les rôles `tool` (documents RAG, résultats d'outils) sont analysés comme les messages de l'utilisateur, et les réponses sont filtrées (exfiltration par image markdown).
- **Déni de portefeuille** : taille maximale par politique (`max_chars`).

## Démarrage rapide

Python 3.10 ou plus.

```bash
git clone https://github.com/daren-houedanou/llm-security-gateway.git
cd llm-security-gateway
python -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -e ".[data,dev,encoder]"

make data        # génère data/{train,val,test,robustness,test_manuel}.jsonl
make baseline    # entraîne le modèle de référence (environ 30 s sur CPU)
make test        # 38 tests
gardefou         # proxy sur :8080, tableau de bord sur http://localhost:8080/dashboard
```

L'application cliente change seulement son URL de base :

```python
from openai import OpenAI
client = OpenAI(base_url="http://localhost:8080/a/assistant-rh/v1", api_key="sk-...")
```

Analyse directe, sans appeler de LLM :

```bash
curl -s localhost:8080/gardefou/analyze -d '{"app":"assistant-rh","text":"Virement sur FR76 3000 6000 0112 3456 7890 189","return_text":true}'
# {"action":"mask","reasons":["pii:IBAN"],"text":"Virement sur [IBAN_1]", ...}
```

Démo complète avec Elasticsearch et Kibana : `docker compose up`.

### Encodeur et cascade

L'encodeur se fine-tune sur un GPU gratuit avec le notebook Kaggle [`notebooks/entrainer_encodeur_kaggle.ipynb`](notebooks/entrainer_encodeur_kaggle.ipynb) (lancé en arrière-plan, environ une heure) ou Colab [![Ouvrir dans Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/daren-houedanou/llm-security-gateway/blob/main/notebooks/entrainer_encodeur_colab.ipynb). Il produit `encoder.zip`, à décompresser dans `models/`.

```bash
GARDEFOU_MODEL_DIR=models/cascade gardefou    # recommandé : référence, puis encodeur sur la zone grise
GARDEFOU_MODEL_DIR=models/encoder gardefou    # encodeur seul
```

Sans encodeur, la cascade repart automatiquement sur le modèle de référence seul.

### Jeu de données

```python
from datasets import load_dataset
ds = load_dataset("c1ph3re/gardefou-fr", split="test_manuel")
```

`python -m dataset_fr.build` le régénère à l'identique (graine fixe, vérifié en intégration continue). Fiche complète : [`dataset_fr/DATASET_CARD.md`](dataset_fr/DATASET_CARD.md).

## Tests

```
tests/
├── test_validators.py   clés NIR, IBAN, Luhn, SIRET (exception La Poste), TVA
├── test_rules.py        règles PII, secrets, injections, vues anti-contournement
├── test_engine.py       actions, masquage, restauration en flux, juge en zone grise, panne du modèle
├── test_cascade.py      échelle commune des scores, zone grise, appel conditionnel de l'encodeur
├── test_audit.py        événements ECS sans aucune valeur sensible
└── test_proxy.py        masquage aller-retour, blocage au format OpenAI, mode observation, flux SSE (LLM simulé)
```

```bash
python -m pytest                   # 38 tests
```

L'intégration continue valide aussi les règles Sigma (pySigma) et vérifie que le jeu de données se régénère octet pour octet.

## Structure

```
llm-security-gateway/
├── gardefou/            le proxy : règles, normalisation, modèles, moteur, juge, journal, tableau de bord
├── config/policies/     politiques YAML par application
├── dataset_fr/          gabarits, génération, test manuel, traduction des jeux publics, publication HF
├── training/            modèle de référence et encodeur (fine-tuning, export ONNX, contrôles)
├── models/              modèle de référence et configuration de la cascade (encodeur hors git)
├── bench/               banc de comparaison et résultats
├── siem/                règles Sigma, modèle d'index Elastic, Filebeat
├── notebooks/           entraînement sur Kaggle ou Colab
├── scripts/             faux LLM et trafic de démonstration
├── docs/                analyse des résultats, notions de sécurité appliquées, captures
└── tests/               tests pytest
```

## Limites et pistes

- **Latence au p95** : l'encodeur CamemBERT-base coûte 70 à 100 ms sur CPU. La cascade tient la médiane vers 6 ms, mais il faudrait distiller l'encodeur (6 couches ou moins) pour tenir 20 ms au p95.
- **L'encodeur seul est prudent** : calibré pour 1 % de faux positifs sur une validation qui contient désormais des textes normaux à identifiants, il ne détecte que 43 % des contextes sensibles du test manuel. La cascade compense, mais un encodeur plus grand ou plus de données sensibles sans identifiant amélioreraient ce point.
- **Les jeux publics traduits dégradent le modèle** : la traduction automatique introduit un style que le modèle apprend. Il faudrait ajouter des textes normaux traduits par la même machine.
- **Le test manuel** a été rédigé avec l'aide d'un assistant d'IA, comme les gabarits ; des exemples de vrai trafic anonymisé en feraient un test plus dur.
- Le classifieur signale un contexte sensible sans le localiser : il peut alerter ou bloquer, pas masquer.
- Pistes : NER française légère pour masquer les noms propres, détection des attaques many-shot et Crescendo sur l'historique, analyse des arguments d'appels d'outils.

## Documentation

| Document | Contenu |
|---|---|
| [Analyse des résultats](docs/results/analyse.md) | lecture des tableaux, raccourci appris, échec de l'int8, données publiques traduites |
| [Notions de sécurité](docs/notions-securite.md) | principes de sécurité des systèmes d'IA appliqués, conformité RGPD, AI Act, OWASP LLM, NIST AI RMF |
| [Fiche du jeu de données](dataset_fr/DATASET_CARD.md) | construction, découpage, limites |
| [Règles Sigma](siem/sigma/) | détections prêtes pour un SIEM |

## Crédits

- Modèle de base : [CamemBERT v2](https://huggingface.co/almanach/camembertv2-base) (Inria ALMAnaCH).
- Comparaison : [Llama Prompt Guard 2](https://huggingface.co/meta-llama/Llama-Prompt-Guard-2-86M) (Meta).
- Données fictives : [Faker](https://github.com/joke2k/faker) `fr_FR`.

Licence MIT.

---

## English summary

GardeFou is a French-language LLM firewall: an OpenAI-compatible proxy, written in Python, that sits between an application and any LLM. Every request and response goes through deterministic rules with checksum validation for French identifiers (social security number, IBAN, SIRET, payment cards) and secrets, then through a three-class classifier (normal, prompt injection, sensitive context). A per-application YAML policy decides whether to allow, mask or block, with an observe-only shadow mode. Masked values are replaced by reversible placeholders kept in memory only and restored in the response, and the audit log, in ECS format with Sigma rules for a SIEM, never contains the sensitive text.

The classifier is a cascade: a fast hashed n-gram model scores every text in about 3 ms, and a fine-tuned CamemBERT v2 encoder served with ONNX Runtime is only called on its gray zone. On 300 hand-written French examples, the cascade reaches a **macro F1 of 86.8**, against 52.8 for Llama Prompt Guard 2 and 28.2 for regex alone, with a **median latency of about 6 ms** on CPU. The French dataset (synthetic examples split by template, a hand-written test set and 779 evasion samples) is published on [Hugging Face](https://huggingface.co/datasets/c1ph3re/gardefou-fr). The project documents its own failures, including a spurious "identifier means sensitive" shortcut and an int8 quantization that silently broke the encoder, and ships with 38 pytest tests and GitHub Actions CI.
