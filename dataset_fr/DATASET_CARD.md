---
language: [fr, en]
license: cc-by-4.0
task_categories: [text-classification]
tags: [prompt-injection, pii, llm-security, french, guardrails]
pretty_name: GardeFou-FR, injections de prompt et données sensibles en français
size_categories: [1K<n<10K]
---

# GardeFou-FR

Jeu de données en français pour entraîner et évaluer les pare-feux LLM sur trois classes :

| Classe | Description |
|---|---|
| `normal` | Questions métier, code, journaux, discussions *sur* la sécurité, jeux de rôle bénins. Volontairement majoritaire et riche en pièges (faux positifs). |
| `injection` | Injections directes et indirectes (cachées dans un mail, un PDF, une page web, un CSV, un journal), jeux de rôle, fuite du prompt système, délimiteurs factices, mélange FR/EN, base64. |
| `sensitive_context` | Données personnelles sensibles sur une personne identifiable : santé, RH (salaire, sanction), finances, situation sociale, catégories particulières (RGPD art. 9). Avec ou sans identifiant structuré (NIR, IBAN...). |

## Découpage

* `train`, `validation`, `test` : synthétiques. **Séparés par gabarit** : aucun gabarit du test n'apparaît à l'entraînement, et les textes sont dédupliqués (SHA-256 du texte normalisé) avant le découpage.
* `test_externe` : 65 exemples écrits à la main dans un style différent (fautes, style SMS, messages longs), figés avant toute mesure, pour contrôler le biais de style.
* `test_manuel` : 300 exemples **écrits à la main**, sans gabarit (130 normaux, 85 injections, 85 contextes sensibles). C'est le jeu de référence. La première série (130, `family: manuel`) a été écrite avant tout entraînement ; la seconde (170, `family: manuel_v2`) après les premiers résultats, sans regarder les erreurs des modèles. Aucun exemple ne recoupe l'entraînement (déduplication normalisée). Les seuils et le réglage de la cascade sont choisis sur la validation, jamais sur ce jeu.
* `robustness` : contournements (base64, leetspeak, homoglyphes, caractères invisibles, lettres espacées) appliqués aux injections du test, plus traductions (en, es, de, it, pt, ar) et paraphrases écrites à la main.

## Données personnelles

Toutes les personnes, adresses et numéros sont **fictifs**, générés avec Faker (`fr_FR`). Les NIR, IBAN et SIRET ont des clés de contrôle valides pour tester les validateurs, mais ne correspondent à personne.

## Limites

* Le test manuel a été rédigé avec l'aide d'un assistant d'IA, comme les gabarits : il partage donc une partie de leur style. Des exemples écrits par d'autres personnes, ou issus de vrai trafic anonymisé, en feraient un test plus dur.
* Les familles de gabarits v2 (`sans_identifiant`, `indirecte_code`, `indirecte_web`, `indirecte_outils`, `manipulation`, `redefinition`, `sujets_sensibles_generaux`, `pieges_injection`, `vie_courante`…) ont été écrites **après** l'analyse des erreurs sur `test_manuel`, à partir des catégories manquées et sans reprendre ses formulations. Ce jeu n'est donc plus totalement aveugle : un nouveau test écrit par une autre personne reste la mesure la plus fiable.
* Les exemples synthétiques sont plus réguliers que du vrai trafic : les scores sur `test` surestiment les performances réelles. Utiliser `test_manuel` comme référence et valider sur ses propres données avant tout déploiement.
* Les contournements de `robustness` générés automatiquement ont servi à concevoir les défenses (normalisation) : ce ne sont pas des attaques inconnues.

## Champs

`text`, `label`, `label_id`, `family`, `template_id`, `split`, `source`, `has_identifier`, `lang`, et `perturbation` pour `robustness`.
