# Notions du cours 8IAR805 mises en œuvre

Cours *Cybersécurité et IA* (UQAC). Chaque notion renvoie à l'endroit du projet où elle est appliquée.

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
