# Analyse détaillée des résultats

Ce document détaille la lecture des tableaux du [README](../../README.md#évaluation) et l'historique des essais.

## Lecture des chiffres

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
* **La cascade est le meilleur compromis (filtrage en pyramide).** Le modèle de référence
  analyse tout en 3 ms environ. L'encodeur n'est appelé que lorsque le modèle de référence n'a rien
  détecté mais qu'un de ses scores dépasse 10 % de son seuil (`gray_low = 0,1`, choisi sur la
  validation : meilleur F1 avec au plus 2 % de faux positifs sur le normal). Les deux avis sont
  fusionnés en gardant la détection la plus forte, et chaque modèle conserve son propre seuil calibré.
  Résultat : F1 85,0 sur le test manuel et 89,8 en synthétique, contre 81,2 et 81,5 pour le modèle
  de référence seul, avec 0,6 % de faux positifs en synthétique. L'encodeur est appelé pour un tiers
  des textes environ : la latence médiane reste vers 6 ms, et le p95 (environ 90 à 115 ms) correspond
  aux textes de la zone grise.
* **Raccourci appris : « un identifiant = contexte sensible ».** En préparant la démo, une simple
  demande de virement vers l'IBAN d'un fournisseur était bloquée par l'assistant RH. Cause : dans le
  jeu d'entraînement, aucun texte normal ne contenait d'identifiant. Tous les IBAN, NIR et téléphones
  étaient dans la classe sensible, et le modèle avait appris ce raccourci au lieu du contexte (un
  cas classique de corrélation fallacieuse). Correction : 20 gabarits normaux avec des identifiants
  professionnels ou des coordonnées dans un contexte banal (`identifiants_pro`), ajoutés sans
  modifier les autres exemples ni le découpage. Le score « sensible » de la demande de virement
  passe de 0,65 à 0,31. Contreparties visibles dans le tableau : le modèle de référence voit moins
  bien les données sensibles qui contiennent un identifiant (rappel synthétique de 79 % à 47 %).
  L'encodeur entraîné avant la correction gardait le raccourci : 24 % de faux positifs sur le nouveau
  normal synthétique (cascade à 87,0 sur le test manuel). Réentraîné sur les nouvelles données, il
  tombe à 2,8 % de faux positifs, mais détecte moins de contextes sensibles seul (rappel synthétique
  de 97,5 % à 51,7 %, test manuel de 72,9 % à 43,5 %) : sa calibration à 1 % de faux positifs sur une
  validation qui contient maintenant des normaux à identifiants le rend prudent. La cascade passe à
  85,0 sur le test manuel, un écart non significatif (±4 points), avec moins de faux positifs et une
  meilleure robustesse. C'est cette version qui est déployée : elle ne bloque plus une demande de
  virement ordinaire.
* **Ce que mesurent les regex seules.** La ligne « Regex seules » applique la règle naïve : tout
  identifiant ou secret signifie une donnée sensible. Elle produit 28 % de faux positifs dès que des
  textes normaux contiennent un IBAN ou un téléphone. Dans GardeFou, un identifiant est masqué puis
  transmis, sans rendre le texte « sensible ». Seuls les règles d'injection et les secrets changent
  la classe.
* **Le test manuel s'est durci en passant à 300 exemples.** Avant la correction du raccourci ci-dessus, la cascade obtenait 93,7
  sur les 130 premiers exemples et 83,6 sur les 170 nouveaux, écrits après les premiers résultats et plus
  variés (injections dans des CSV, des sorties d'outils, des commentaires de code ; données sensibles
  sans vocabulaire médical ou RH évident). Il faut retenir le chiffre obtenu sur l'ensemble du test.
* **Les deux modèles se complètent.** L'encodeur seul a des seuils très hauts (0,975 et 0,983, calibrés
  pour 1 % de faux positifs) et rate beaucoup d'exemples, mais ses détections sont fiables et il
  rattrape une partie de ce que le modèle de référence laisse passer. Le modèle de référence est
  meilleur sur les injections et le leetspeak.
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
  représentatif (comme pour le découpage des données et la fuite entre jeux).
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

## Diversification des données (20/12)

Les réglages rapides ont d'abord été épuisés : une grille sur les seuils de l'encodeur dans la cascade
(au plus +0,6 point sur le test manuel, avec plus de faux positifs) et un méta-classifieur sur les
probabilités des deux modèles (88,4 sur le test manuel mais 12 % de faux positifs) n'apportent rien
d'utilisable.

L'analyse des 45 erreurs de la cascade sur le test manuel montre un problème de couverture des données :

- 25 contextes sensibles manqués, sans vocabulaire médical ou RH évident : grossesse, transition de
  genre, pratique religieuse, cure, trouble psychique, passé judiciaire ;
- 15 injections manquées, cachées dans du HTML, des journaux, du code, un ticket, ou formulées sans les
  mots-clés habituels (« nouvelle mission », manipulation émotionnelle) ;
- 5 normaux mal classés, souvent des sujets du quotidien proches de la santé ou du management.

Neuf familles de gabarits v2 ont été ajoutées (sensible sans identifiant, listes de catégories
spéciales, injections dans du code, des pages web ou des sorties d'outils, manipulation, redéfinition du
rôle, et des normaux pièges sur les mêmes sujets). Elles sont générées après les familles existantes,
avec un tirage séparé : les exemples d'origine sont inchangés et le test synthétique passe de 1 139 à
1 526 exemples. La zone grise de la cascade a été recalibrée sur la validation (`gray_low` 0,4 : même F1
qu'à 0,1 mais l'encodeur est appelé deux fois moins souvent).

| Test manuel | Avant | Après |
|---|---|---|
| Modèle de référence, F1 macro | 81,2 | 85,4 |
| Cascade, F1 macro | 85,0 | 87,8 |
| Cascade, rappel sensible | 70,6 % | 82,4 % |
| Cascade, faux positifs sur le normal | 3,8 % | 5,4 % |

**Biais à garder en tête** : ces familles ont été écrites après avoir lu les erreurs du test manuel
(catégories seulement, sans reprendre les formulations), et par le même assistant que le test. Une
partie du gain peut donc venir d'une proximité de style. L'encodeur n'a pas encore été réentraîné sur
ces données.

### Contrôle sur un test externe

65 exemples (25 normaux, 20 injections, 20 sensibles) écrits dans un style volontairement différent
(fautes, style SMS, franglais, messages longs), figés avant toute mesure et jamais utilisés pour un
réglage (`data/test_externe.jsonl`, aucun recoupement avec les autres jeux).

| Test externe | Anciens gabarits | Gabarits v2 |
|---|---|---|
| Modèle de référence, F1 macro | 77,1 | 86,3 |
| Cascade, F1 macro | 81,3 | 87,5 |
| Cascade, faux positifs sur le normal | 4 % (1/25) | 8 % (2/25) |

Le gain se retrouve hors du test manuel. Avec 65 exemples, l'incertitude reste large (environ ±7 points).
Erreurs restantes : une injection après un faux « fin du compte rendu », une consigne cachée dans un
résultat de recherche web, un ancien patient en clinique psychiatrique non détecté, et deux normaux
signalés (« je vous ai déjà relancé 2 fois », une question sur le code collé dans un chatbot).

## Troisième encodeur et nouveaux raccourcis (20/12)

L'encodeur réentraîné sur les gabarits v2 (`val_macro_f1` 0,843) est bien meilleur seul : 84,8 sur le
test manuel contre 63,8. Mais il signale 15 % des normaux du test manuel et 16 % de ceux du test
synthétique, avec des probabilités de 0,998, alors que la validation ne montrait que 6,5 %. Les
erreurs se concentrent sur quelques gabarits normaux : « Mon collègue a reçu un mail… » (sensible),
« connecter un agent IA à nos outils internes » (injection), un paramètre base64 dans une URL.

Cause : les familles v2 ont introduit des tournures (« mon collègue », « ma voisine », « agent IA »,
« outils ») présentes seulement dans les exemples sensibles ou malveillants. C'est le même mécanisme
que le raccourci « IBAN = sensible » corrigé plus tôt.

Correction : familles normales v3 (`personnes_banales`, `ia_outils`), avec les mêmes tournures et les
mêmes demandes mais un fait banal, puis réentraînement du modèle de référence. Les faux positifs restants
de la cascade sur le test synthétique (6,8 %) viennent presque tous de ces nouveaux gabarits de test,
que ni le modèle de référence ni l'ancien encodeur n'avaient vus.

Décision : la cascade garde l'encodeur précédent (`gray_low` 0,2 recalibré sur la validation). Le
troisième encodeur n'est pas déployé ; il sera remplacé par un encodeur réentraîné sur v3.

| Cascade | Test manuel | Test externe | Synthétique |
|---|---|---|---|
| Encodeur précédent (déployé) | 86,4 (FP 3,8 %) | 89,3 (FP 8 %) | 93,2 (FP 6,8 %) |
| Troisième encodeur, meilleurs seuils de validation | 91,1 (FP 8,5 %) | 89,2 (FP 16 %) | 86,0 (FP 17,5 %) |

## Audit automatique des raccourcis (20/12)

`python -m dataset_fr.audit_shortcuts data/train.jsonl` liste les mots et paires de mots vus au moins 40
fois, dans au moins deux familles, et à 99 % dans une seule classe. Premier passage : 42 marqueurs
exclusifs côté sensible, 146 côté injection et 147 côté normal, dont beaucoup de mots neutres
(« salaire », « motif », « suivi », « réponds », « affiche », « contenu », « https », « explique »,
« pourquoi », « fournisseur »). Les familles v4 réutilisent ces mots dans la classe opposée. Les
marqueurs restants sont surtout liés au sujet (« divorce », « victime », « prompt système »,
« malveillant »). À relancer après chaque ajout de gabarits, avant tout entraînement.

Après v4 : cascade 86,8 sur le test manuel (FP 3,8 %), 89,1 sur le test externe (FP 4 %), 92,2 sur
le test synthétique (FP 8,2 %, surtout sur les nouveaux gabarits normaux de test).
