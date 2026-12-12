---
name: verifier-installation
description: >-
  Étape 0 de la boucle complète : avant la première commande chez un client (ou chez soi), vérifier que tout ce que le
  workflow va appeler répond sur ce poste (compétences, plugins, routeurs), installer ce qui manque ou donner le geste
  exact, et signaler un plugin installé en retard sur son dépôt. La liste se calcule depuis les workflow.json des
  routeurs de la boucle, jamais tapée. Triggers : « vérifie l'installation », « tout est installé ? », « avant de
  lancer la boucle », « le pack marche chez lui ? », « il manque une compétence ».
metadata:
  scope: "pack consultant-ia : le poste sur lequel la boucle complète va tourner"
  owns: "la vérification de ce que la boucle appelle, et le geste d'installation de chaque manque"
  consumes: "les workflow.json de la porte de la boucle (implementer-l-ia-en-entreprise) et du conseil (router-conseiller-une-mission-ia) ; la carte du pack Entretenir son système ; installed_plugins.json, les plugins du compte claude.ai, les catalogues connus"
---

<!-- capitaliser:squelette-v1 -->

# verifier-installation : la boucle ne part que sur un poste qui répond

<!-- dev-qa-link -->
Production : le relevé de `scripts/verifier_installation.py` (texte, ou `--json` pour un agent). Preuve :
`tests/test_verifier_installation.py` (faux postes : tout installé, compétence retirée, renvoi manquant, plugin sans la
compétence, routeur arrivé en plugin, configuration vide). Sabotage : chaque cas rouge doit rester rouge.
<!-- /dev-qa-link -->

## Ce que cette compétence résout

Une boucle qui s'arrête à l'étape 4 parce qu'un plugin manque coûte une demi-journée de formation, devant le client.
Ici, tout ce que la boucle va appeler est vérifié avant la première commande, avec le geste exact pour chaque manque.

**Résultat attendu** : « Tout répond : la boucle peut partir », ou la liste courte des manques indispensables, chacun
avec sa commande d'installation.

## Stratégie

1. **La liste se calcule, elle ne se tape pas.** Le script lit les `workflow.json` des routeurs de la boucle : la
   compétence de chaque étape, la première de chaque tâche (« par défaut ») et chaque `/commande` citée dans une règle
   sont **indispensables** ; les « autres choix » sont facultatifs (la boucle tourne sans eux) ; une compétence de
   projet (`projet`) est privée et n'est jamais attendue chez un client.
   **Chez un client, n'est indispensable que ce que le pack installe** (le plugin qui porte la porte, plus ses
   `dependencies`) : un plugin tiers ou une compétence personnelle de l'auteur devient « autre choix », avec le geste
   pour l'ajouter. Un nom préfixé par un plugin hors du pack, dont la compétence est pourtant dans le pack, est un
   « ancien préfixe » : un défaut du workflow, signalé comme tel (règle du 12/12).
2. **Chercher où Claude Code charge vraiment** : la bibliothèque (`~/.claude/skills`), le projet (`.claude/skills`),
   les plugins installés (`installed_plugins.json`), les plugins du compte claude.ai (synchronisés par l'application).
3. **Un manque reçoit son geste** : `/plugin marketplace add <dépôt>` puis `/plugin install <plugin>@<catalogue>`,
   calculé depuis les catalogues connus ; introuvable : chercher son dépôt d'origine (catalogue officiel des plugins, GitHub).
4. **Un plugin maison en retard se dit** : pour un catalogue à un seul plugin, le commit installé est comparé à la tête
   du dépôt (`git ls-remote`). Un catalogue à plusieurs plugins n'est pas comparé : sa tête bouge pour les autres.
5. **Ce que le script ne voit pas, l'agent le confirme** : les compétences fournies par Claude Code ou par le compte
   claude.ai sont marquées ; l'agent les cherche dans sa propre liste de compétences chargées.

## Étapes

### 1. Lancer le relevé

```
py -X utf8 skills/verifier-installation/scripts/verifier_installation.py          # ce poste
py -X utf8 skills/verifier-installation/scripts/verifier_installation.py --json   # pour un agent
```

Code 0 : tout répond. Code 1 : un manque indispensable ou un plugin en retard. Code 2 : aucun routeur de la boucle
n'est installé (le geste d'installation du pack est donné).

### 2. Installer ou donner le geste

Une commande `/plugin …` se tape dans Claude Code : l'agent la donne prête à coller, puis relance le relevé. Une
compétence globale manquante s'installe par son pack ; une mise à jour de plugin se fait par `/plugin update`.
Ce qui demande un compte ou une connexion (un connecteur, une clé) reste à la personne : le nommer, avec la page.

### 3. Rendre la main à la boucle

Le relevé va en tête du rapport de la boucle (`00-installation.md` dans le dossier `mission/`) : nombre de
compétences appelées, celles qui répondent, les manques et leur geste. La boucle ne part qu'à zéro manque indispensable.

## Frontières

| Demande | Va à |
|---|---|
| Trouver une compétence qui n'existe nulle part | le catalogue officiel des plugins, ou GitHub |
| Publier le pack et sa commande d'installation | la session Marketplace (dépôt `zerogravity-skills`) |
| Dérouler la boucle complète | `/consultant-ia:implementer-l-ia-en-entreprise` |
