# Maintenir le projet

Cette page concerne le propriétaire du dépôt GitHub (ou d'un fork qui veut les mêmes
automatismes). Pour installer et utiliser la stack, voir le [README](README.md).

## Tests

`.github/workflows/test.yml` tourne à chaque push et sur chaque PR :

- **lint** : shellcheck, compilation de `bootstrap.py`, JSON valides, `docker compose
  config` de chaque combinaison d'options ;
- **install** : `./setup.sh -y` deux fois de suite (installation, puis idempotence),
  puis aucune alerte de santé dans Sonarr et Radarr.

## Mises à jour des applications

Les images sont figées (`docker-compose*.yml`) : version précise pour linuxserver et
FlareSolverr, tag majeur `12` pour Jellyfin. Dependabot (`.github/dependabot.yml`)
propose chaque semaine les nouvelles versions, publiées depuis au moins 7 jours :

- **mineure ou corrective** (Sonarr 4.0.20 → 4.0.21) : fusionnée automatiquement si la
  CI passe (`.github/workflows/dependabot.yml`). Jellyfin les reçoit sans changement
  du dépôt, à chaque `docker compose pull` ;
- **majeure** (Sonarr 4 → 5, Jellyfin 12 → 13) : la PR reste ouverte avec un
  commentaire. C'est la notification (notifications GitHub et e-mail, selon les
  réglages du compte).

### Prérequis GitHub, à régler une fois

Sans eux, une PR Dependabot serait fusionnée **sans attendre les tests** :

1. *Settings > General > Pull Requests* : cocher **Allow auto-merge**.
2. *Settings > Rules > Rulesets > New branch ruleset*, cible `main` : **Require status
   checks to pass**, avec les tests `lint` et `install`.

Dependabot est désactivé par défaut sur un fork : l'activer dans *Settings > Code
security* si besoin.

### Migrer vers une version majeure

Oui, mais sans se précipiter. Une ancienne majeure finit par ne plus recevoir de
correctifs, et ces applications sont sur le réseau. Mais une majeure peut changer les
API utilisées par `scripts/bootstrap.py` ou migrer les bases sans retour possible.

1. Regarder la CI de la PR : elle dit si l'installation complète marche encore.
2. Lire les notes de version (changements cassants, migration de base).
3. Attendre en général la première version corrective (x.0.1).
4. Tester sur une instance réelle après une sauvegarde de `config/`
   (cf. [docs/exploitation.md](docs/exploitation.md#sauvegarder)), corriger
   `bootstrap.py` si besoin dans la même PR, puis fusionner.
