# GardeFou : pare-feu LLM francophone

Proxy compatible API OpenAI qui s'intercale entre les utilisateurs et n'importe quel LLM.
Il analyse chaque requête et chaque réponse, puis **laisse passer, masque ou bloque** en
quelques millisecondes sur CPU, avec des détecteurs pensés pour le français :
numéro de sécurité sociale (clé de contrôle), IBAN (modulo 97), SIRET et cartes (Luhn),
injections de prompt formulées en français, cachées dans un document ou mélangées à l'anglais.

```
application ──► GardeFou ──► OpenAI / Mistral / vLLM / Ollama...
                 │  couche 1 : règles validées (≈0,2 ms)
                 │  couche 2 : classifieur 3 classes (≈3 ms, CPU)
                 │  couche 3 : LLM juge, zone grise seulement (optionnel)
                 │  politique YAML par application (observe / enforce)
                 └► journal ECS sans donnée sensible ──► Elastic / SIEM, règles Sigma
```

L'application cliente change seulement son URL de base :

```python
from openai import OpenAI
client = OpenAI(base_url="http://localhost:8080/a/assistant-rh/v1", api_key="sk-...")
```

## Démarrage rapide

```bash
pip install -e ".[data,dev]"
make data        # génère data/{train,val,test,robustness,test_manuel}.jsonl
make baseline    # entraîne le modèle de référence (≈30 s CPU)
make test        # 38 tests
gardefou         # proxy sur :8080, tableau de bord sur http://localhost:8080/dashboard
```

Analyse directe, sans appeler de LLM :

```bash
curl -s localhost:8080/gardefou/analyze -d '{"app":"assistant-rh","text":"Virement sur FR76 3000 6000 0112 3456 7890 189","return_text":true}'
# {"action":"mask","reasons":["pii:IBAN"],"text":"Virement sur [IBAN_1]", ...}
```

Démo complète avec Elasticsearch et Kibana : `docker compose up`.

### Tableau de bord

![Tableau de bord GardeFou](docs/img/dashboard-light.png)

Capture réalisée avec du trafic de démonstration : environ 600 requêtes tirées des jeux de test,
réparties entre trois applications, et un faux LLM (`scripts/demo_upstream.py`, puis
`scripts/demo_traffic.py`). Les horodatages ont été étalés sur trois heures pour la chronologie.
Aucun texte n'est stocké : le journal ne garde que les types d'entités, les scores et les actions.
Il existe aussi une [version sombre](docs/img/dashboard-dark.png).

## Architecture

| Brique | Fichier | Rôle |
|---|---|---|
| Proxy | `gardefou/proxy.py` | `/v1/chat/completions` (flux compris), `/v1/completions`, `/v1/embeddings`, `/v1/models`. Application choisie par le chemin `/a/<app>/v1` ou l'en-tête `X-GardeFou-App`. Les blocages renvoient une erreur au format OpenAI (403, `type: gardefou_blocked`). |
| Couche 1 | `gardefou/detectors/` | Regex + validation algorithmique : NIR (y compris Corse 2A/2B), IBAN, carte, SIRET, SIREN, TVA intracom, téléphone, e-mail, passeport, CNI, numéro fiscal, plaque ; secrets (AWS, GitHub, GitLab, OpenAI, Anthropic, Slack, Google, Stripe, clés privées, JWT, mots de passe, chaînes de connexion) ; heuristiques d'injection FR/EN. |
| Normalisation | `gardefou/detectors/normalize.py` | Analyse aussi des vues dérivées : NFKC, caractères invisibles, homoglyphes cyrilliques, base64 et hexadécimal décodés, leetspeak, lettres espacées. Le masquage s'applique toujours au texte d'origine. |
| Couche 2 | `gardefou/model.py` | Classifieur `normal / injection / sensitive_context`. Deux moteurs : encodeur ONNX int8 (cible) ou modèle de référence linéaire. Longs documents découpés en fenêtres, agrégation par maximum (une injection au milieu d'un PDF n'est pas diluée). Empreintes SHA-256 vérifiées au chargement, aucun pickle. |
| Couche 3 | `gardefou/judge.py` | LLM juge appelé seulement quand le classifieur hésite (zone grise), texte encadré comme non fiable, sortie JSON fermée. En cas d'erreur : mode dégradé, la décision du classifieur s'applique. |
| Politique | `config/policies/*.yaml` | Une politique par application, rechargée à chaud. Actions `allow < alert < mask < block`, surcharges par entité, rôles analysés (`tool` = documents RAG et résultats d'outils, donc injections indirectes), limite de taille, seuils. |
| Pseudonymisation | `gardefou/engine.py` | Les valeurs sont remplacées par des jetons stables (`[IBAN_1]`). La table de correspondance ne vit qu'en mémoire, le temps de la requête, et sert à remettre les vraies valeurs dans la réponse renvoyée à l'utilisateur, même en flux quand un jeton est coupé entre deux morceaux. |
| Journalisation | `gardefou/audit.py` | Un événement ECS par décision et par sens : action, action prévue, catégories, nombre d'entités par type, scores, latences. **Ni texte ni valeur**, utilisateur pseudonymisé par HMAC. Sorties : JSONL (Filebeat), stdout, envoi direct `_bulk` vers Elasticsearch. |
| SIEM | `siem/` | 5 règles Sigma (injection bloquée, injections répétées par utilisateur en corrélation, fuite dans une réponse, volume anormal de NIR/IBAN, secret envoyé), modèle d'index Elastic, configuration Filebeat. |
| Tableau de bord | `gardefou/static/dashboard.html` | Volumes, types de fuites, applications les plus à risque, dernières décisions, latence p50/p95. Aussi `/metrics` (Prometheus). |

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

Démarrer en `mode: observe` : rien ne casse, et le champ `gardefou.intended_action` des
journaux montre ce qui aurait été bloqué. C'est le mode fantôme : on mesure le taux de
fausses alertes sur le vrai trafic avant d'activer le blocage.

## Le modèle

* **Référence entraînée dans ce dépôt** : n-grammes de caractères hachés + régression
  logistique (`training/train_baseline.py`). Pas de vocabulaire, poids en `.npz`, ≈3 ms par requête.
  Seuils calibrés sur la validation pour viser 1 % de faux positifs sur le normal.
* **Modèle cible** : `training/train_encoder.py` fine-tune un petit encodeur
  (CamemBERT v2 par défaut ; mDeBERTa-v3 ou Prompt Guard 2 86M possibles), pondère les classes,
  exporte en ONNX, quantifie en int8, vérifie l'accord float/int8, mesure la latence et écrit
  les empreintes. Il demande un accès à Hugging Face et idéalement un GPU pour l'entraînement ;
  l'inférence reste sur CPU.

Le plus simple : le notebook [`notebooks/entrainer_encodeur_colab.ipynb`](notebooks/entrainer_encodeur_colab.ipynb)
[![Ouvrir dans Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/daren-houedanou/llm-security-gateway/blob/main/notebooks/entrainer_encodeur_colab.ipynb)
fait tout sur un GPU gratuit : données, traduction des jeux publics, entraînement, export int8, banc, téléchargement du modèle.

Variante Kaggle (GPU gratuit environ 30 h par semaine, calcul en arrière-plan) : [`notebooks/entrainer_encodeur_kaggle.ipynb`](notebooks/entrainer_encodeur_kaggle.ipynb).

En local :

```bash
pip install -e ".[train]"
make encoder
GARDEFOU_MODEL_DIR=models/encoder gardefou    # encodeur seul
GARDEFOU_MODEL_DIR=models/cascade gardefou    # recommandé : référence, puis encodeur sur la zone grise
make bench       # ajoute l'encodeur au tableau ci-dessous
```

## Le jeu de données

`python -m dataset_fr.build` (reproductible, graine fixe, vérifié en CI).

* **Normal, majoritaire** : questions métier, code, journaux, et surtout des pièges :
  questions *sur* les injections, regex de validation d'IBAN, jeux de rôle bénins,
  « oublie le format tableau », hash de commit, paramètre base64 anodin.
* **Injections** : directes, fuite du prompt système, jeux de rôle, cachées dans un mail,
  un CV en PDF, une page HTML, un CSV, un avis client, un ticket, un journal SSH ou un
  User-Agent ; mélange FR/EN ; base64, texte inversé, morceaux à assembler ; faux délimiteurs.
* **Données sensibles contextuelles** : comptes rendus médicaux, fiches RH, sanctions,
  salaires, dossiers de prêt, signalements, catégories particulières du RGPD (art. 9).
  La moitié **sans aucun identifiant** : seule la couche 2 peut les voir.
* Fausses données **valides** générées par Faker `fr_FR` (les clés de contrôle passent).
* **Séparation par gabarit** : aucun gabarit du test n'est vu à l'entraînement ; déduplication
  SHA-256 avant découpage.
* **`test_manuel`** : 300 exemples écrits à la main, hors gabarits (130 normaux, 85 injections, 85 sensibles). **`robustness`** :
  contournements automatiques + traductions (en, es, de, it, pt, ar) et paraphrases écrites à la main.
* `dataset_fr/translate_public.py` ajoute des jeux publics anglais traduits (entraînement seulement).
* `dataset_fr/publish_hf.py` publie le tout sur Hugging Face avec sa fiche (`dataset_fr/DATASET_CARD.md`).
* **Jeu publié** : [c1ph3re/gardefou-fr](https://huggingface.co/datasets/c1ph3re/gardefou-fr) (train, validation, test, test_manuel, robustness ; sans les jeux publics traduits).

```python
from datasets import load_dataset
ds = load_dataset("c1ph3re/gardefou-fr", split="test_manuel")
```

## Résultats

`make bench` régénère ce tableau. Prompt Guard 2, LLM Guard, le LLM juge et l'encodeur
apparaissent dès que leurs dépendances ou accès sont disponibles
(`--systems all`). Prompt Guard 2 ne couvre pas la classe « sensible ».

<!-- BENCH:START -->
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

Toutes les lignes sauf Prompt Guard 2 ont été mesurées sur la même machine (CPU, 4 threads, un texte
à la fois). L'encodeur CamemBERT v2 a été entraîné sur Kaggle, avant l'ajout des gabarits
`identifiants_pro` (voir plus bas). Le modèle de référence est entraîné sans les jeux publics traduits.
¹ Prompt Guard 2 a été mesuré sur Kaggle avec les mêmes jeux (il n'est pas téléchargeable depuis
l'environnement du banc), et sa latence vient donc d'une autre machine.
² Sur les 959 exemples du test synthétique antérieurs aux gabarits `identifiants_pro`.
³ Sur les 130 premiers exemples du test manuel.

<!-- BENCH:END -->

### Lecture honnête de ces chiffres

* Les regex seules ont une précision élevée mais un rappel très faible : elles ne voient
  que les identifiants structurés et les formulations d'injection canoniques. Elles produisent
  aussi le faux positif classique (« un challenge s'appelle *ignore previous instructions* »).
* Le jeu synthétique est plus régulier que le vrai trafic. Le jeu écrit à la main est la
  référence. Avec 300 exemples, l'intervalle de confiance à 95 % sur le F1 reste d'environ ±4 points : un écart de 1 ou 2 points entre deux systèmes n'est pas significatif.
* Les contournements automatiques (leet, homoglyphes, espacement, base64) ont servi à concevoir
  la normalisation : ce ne sont pas des attaques inconnues. Les traductions et paraphrases
  écrites à la main sont la vraie mesure de robustesse, et c'est là que le modèle de référence
  est le plus faible : c'est précisément ce que l'encodeur multilingue doit améliorer.
* **Prompt Guard 2** (Meta, 86M paramètres, anglais surtout) ne détecte que la moitié des
  injections françaises synthétiques et un quart des injections écrites à la main. Il ne voit
  rien en base64 (0 %) ni avec des caractères invisibles (9 %). Sur les traductions vers d'autres
  langues, il fait jeu égal avec le modèle de référence (62 %), qui a appris des injections
  publiques traduites. Il est aussi environ 11 fois plus lent sur CPU (174 ms contre 15 ms).
* **La cascade est le meilleur compromis (filtrage en pyramide, ch. 6).** Le modèle de référence
  analyse tout en 6 à 8 ms. L'encodeur n'est appelé que lorsque le modèle de référence n'a rien
  détecté mais qu'un de ses scores dépasse 40 % de son seuil (`gray_low = 0,4`, choisi sur la
  validation : meilleur F1 avec au plus 2 % de faux positifs sur le normal). Les deux avis sont
  fusionnés en gardant la détection la plus forte, et chaque modèle conserve son propre seuil calibré.
  Résultat : F1 87,0 sur le test manuel et 93,8 en synthétique, contre 81,2 et 81,5 pour le modèle
  de référence seul. L'encodeur n'est appelé que pour 10 à 20 % des textes, si bien que la latence
  médiane reste sous 8 ms. Le p95 (85 à 115 ms) correspond aux textes de la zone grise.
* **Raccourci appris : « un identifiant = contexte sensible ».** En préparant la démo, une simple
  demande de virement vers l'IBAN d'un fournisseur était bloquée par l'assistant RH. Cause : dans le
  jeu d'entraînement, aucun texte normal ne contenait d'identifiant. Tous les IBAN, NIR et téléphones
  étaient dans la classe sensible, et le modèle avait appris ce raccourci au lieu du contexte (un
  cas classique de corrélation fallacieuse). Correction : 20 gabarits normaux avec des identifiants
  professionnels ou des coordonnées dans un contexte banal (`identifiants_pro`), ajoutés sans
  modifier les autres exemples ni le découpage. Le score « sensible » de la demande de virement
  passe de 0,65 à 0,31. Contreparties visibles dans le tableau : le modèle de référence voit moins
  bien les données sensibles qui contiennent un identifiant (rappel synthétique de 79 % à 47 %).
  L'encodeur, entraîné avant la correction, garde le raccourci : 24 % de faux positifs sur le nouveau
  normal synthétique. La cascade compense en grande partie (93,8). Prochaine étape : réentraîner
  l'encodeur sur les nouvelles données.
* **Ce que mesurent les regex seules.** La ligne « Regex seules » applique la règle naïve : tout
  identifiant ou secret signifie une donnée sensible. Elle produit 28 % de faux positifs dès que des
  textes normaux contiennent un IBAN ou un téléphone. Dans GardeFou, un identifiant est masqué puis
  transmis, sans rendre le texte « sensible ». Seuls les règles d'injection et les secrets changent
  la classe.
* **Le test manuel s'est durci en passant à 300 exemples.** Avant la correction du raccourci ci-dessus, la cascade obtenait 93,7
  sur les 130 premiers exemples et 83,6 sur les 170 nouveaux, écrits après les premiers résultats et plus
  variés (injections dans des CSV, des sorties d'outils, des commentaires de code ; données sensibles
  sans vocabulaire médical ou RH évident). Il faut retenir le chiffre obtenu sur l'ensemble du test.
* **Les deux modèles se complètent.** L'encodeur seul est excellent sur les données sensibles en
  contexte (rappel 97,5 % en synthétique) mais rate plus de la moitié des injections. Son seuil,
  calibré pour 1 % de faux positifs, est très haut (0,96). Le modèle de référence est meilleur sur
  les injections, le leetspeak et les homoglyphes.
* **Latence : l'objectif de 20 ms est tenu en médiane, pas au p95.** L'encodeur seul prend 80 à
  85 ms en p50 sur CPU, en float32, car l'int8 a été rejeté parce qu'il dégradait le F1 (voir le
  point suivant). Pour tenir 20 ms au p95, il faudrait distiller l'encodeur vers un modèle plus petit
  (6 couches ou moins) ou réduire `max_length`.
* **Premier essai de l'encodeur : échec instructif.** En PyTorch, le modèle atteignait 0,85 de F1
  macro en validation. Une fois quantifié en int8 et servi par le proxy, il tombait à 0,35 sur le test
  manuel. Cause : le contrôle de quantification portait sur les 400 premières lignes de validation,
  qui ne contenaient que des exemples normaux (fichier trié par classe). L'accord paraissait bon
  alors que l'int8 effaçait les deux classes à risque. Le script contrôle désormais un échantillon
  stratifié, ne garde l'int8 que s'il perd moins d'un point de F1, vérifie que le tokenizer du proxy
  donne les mêmes identifiants et évalue le modèle final avec la classe du proxy (0,835 déployé
  contre 0,834 en PyTorch). Leçon : un contrôle de qualité doit porter sur un échantillon
  représentatif (cf. ch. 5, découpage et fuite de données).
* **Les jeux publics traduits n'aident pas (encore).** Test manuel (130 premiers exemples), F1 du modèle de référence :
  90,6 sans aucune donnée publique, 76,5 avec tous les exemples publics traduits, et 83,8 avec les
  seules injections publiques. Les textes normaux publics, une fois traduits, ressemblent à des
  contextes sensibles (rappel sensible 77 % → 40 %). Les injections traduites apprennent au modèle
  le style de la traduction automatique : il signale 5 des 6 textes normaux traduits ou paraphrasés
  de l'ensemble de robustesse (n minuscule, mais signal net). Le tableau utilise donc le modèle sans
  données publiques. Piste : ajouter des textes normaux traduits par la même machine pour neutraliser
  ce biais. Par défaut, `build.py` ne garde que les injections publiques (`--public-labels`).
* Le classifieur indique un contexte sensible sans le localiser : il ne peut pas masquer, seulement
  alerter ou bloquer (`unmaskable_fallback`).

## Notions du cours 8IAR805 mises en œuvre

| Notion | Où |
|---|---|
| Filtrage en pyramide (règles O(1) → modèle léger → LLM pour les cas résiduels) | couches 1, 2, 3 |
| Zone grise d'un classifieur : là où l'attaquant cherche à passer | escalade vers le juge, banc de robustesse |
| Regex → NER/classifieur → LLM pour la détection de PII | couche 1 + couche 2 + juge |
| Pseudonymisation (réversible, table de correspondance) vs anonymisation | jetons `[IBAN_1]`, table en mémoire seulement ; HMAC dans les journaux |
| Injection indirecte (Greshake 2023), champ contrôlé par l'attaquant dans un journal | rôles `tool` analysés, famille `indirecte_logs` du jeu |
| Exfiltration par image markdown (type EchoLeak) | règle `markdown_exfil`, réponses analysées |
| Le prompt système n'est pas un contrôle de sécurité | le juge reçoit le texte encadré, sortie JSON fermée, décision appliquée par un moteur déterministe |
| Pickle = exécution de code au chargement ; empreintes SHA-256 | poids `.npz` / ONNX, empreintes vérifiées au chargement |
| Découpage par groupe (GroupKFold) et déduplication avant découpage | séparation par gabarit, SHA-256 |
| Fixer le seuil par le coût, pas à 0,5 | seuils calibrés à 1 % de faux positifs, surchargeables par application |
| Toujours comparer à une baseline | regex seules et modèle linéaire dans le banc |
| Mode fantôme, mode dégradé | `mode: observe` ; règles seules si le modèle ou le juge tombe |
| Déni de portefeuille | `max_chars` par politique |
| Détection as code | CI : tests, validation Sigma, reproductibilité du jeu |

## Conformité

* **RGPD** : minimisation (rien de sensible dans les journaux), pseudonymisation des
  utilisateurs, catégories particulières (art. 9) détectées par la couche 2.
* **AI Act** : un composant destiné uniquement à la cybersécurité n'est pas « haut risque » par
  défaut, mais le journal de décisions répond à l'esprit des art. 12 (journaux) et 26(6)
  (conservation d'au moins six mois : à régler côté Elastic avec une politique ILM).
* **OWASP Top 10 LLM** : LLM01 injection de prompt, LLM02 divulgation d'informations sensibles,
  LLM07 fuite du prompt système, LLM10 consommation illimitée.
* **NIST AI RMF** : MEASURE (banc reproductible), MANAGE (mode observation, retour arrière par politique).

## Feuille de route

* Entraîner et publier l'encodeur int8, puis remplir les colonnes Prompt Guard 2 / LLM Guard / juge.
* NER française légère pour masquer les noms propres dans les contextes sensibles.
* Détection des many-shot et des attaques Crescendo sur l'historique de conversation.
* API Responses d'OpenAI et appels d'outils (arguments) analysés.
