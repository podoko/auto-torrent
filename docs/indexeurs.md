# Indexeurs : trouver des releases françaises

Un indexeur est un site de torrents que Prowlarr interroge pour le compte de Sonarr et
Radarr. **C'est lui qui décide de ce que la stack peut trouver.** Les profils français
ne font que trier ce qu'il renvoie : sans indexeur qui propose du français, Sonarr et
Radarr ne trouvent rien, ou seulement des releases rejetées.

## Ce que fait `--indexers`

`./setup.sh --indexers` ajoute deux indexeurs publics, sans compte
(`bootstrap/prowlarr/indexers.json`) :

| Indexeur        | Bon pour                                                     |
|-----------------|--------------------------------------------------------------|
| Nyaa.si         | anime en VOSTFR (Tsundere-Raws, KAF…)                         |
| The Pirate Bay  | un peu de tout, très peu de français                          |

C'est suffisant pour l'anime. **Pour les films et les séries en VF, il faut ajouter au
moins un indexeur français.** Les plus fournis sont privés ou semi-privés : ils
demandent un compte (parfois sur invitation) et un ratio de partage. Le projet n'en
configure aucun : il faut s'y inscrire soi-même.

## Ajouter un indexeur

1. Prowlarr (http://localhost:9696) > **Indexers > Add Indexer**.
2. Dans la fenêtre, filtrer par **Language : `fr-FR`** pour ne voir que les sites
   français. La colonne *Privacy* indique s'il faut un compte.
3. Choisir le site, remplir ce qu'il demande (identifiants, clé personnelle ou cookie,
   selon le site), puis **Test** et **Save**.

Prowlarr le transmet tout seul à Sonarr et Radarr en quelques secondes. **Ne jamais
ajouter un indexeur directement dans Sonarr ou Radarr** : il ne serait plus synchronisé,
et ses identifiants seraient dispersés.

Les identifiants d'un indexeur restent dans `config/prowlarr/` (non versionné). Ne pas
les écrire dans `bootstrap/prowlarr/indexers.json`, qui est public.

## Vérifier qu'il est bien utilisé

- Sonarr et Radarr > **Settings > Indexers** : l'indexeur apparaît avec le suffixe
  `(Prowlarr)`. S'il manque dans Radarr seulement, c'est souvent qu'il ne propose pas de
  catégorie « Films », ou que son test échoue côté Radarr : Prowlarr > **System >
  Events** en donne la raison.
- Sur un film ou un épisode, **Interactive Search** (loupe) liste ce que chaque indexeur
  renvoie, avec, au survol, le motif de rejet. C'est le meilleur moyen de savoir si un
  titre est introuvable ou simplement filtré.

## Sites protégés par Cloudflare : FlareSolverr

Certains sites affichent une page « Vérification que vous êtes humain ». Prowlarr
échoue alors avec une erreur *Cloudflare* au test. FlareSolverr passe cette page à sa
place :

1. Ajouter `:docker-compose.flaresolverr.yml` à la fin de `COMPOSE_FILE` dans `.env`,
   puis `docker compose up -d`.
2. Prowlarr > **Settings > Indexers > Indexer Proxies > + > FlareSolverr** :
   - Tags : `flaresolverr`
   - Host : `http://flaresolverr:8191`
3. Sur chaque indexeur concerné : **Edit**, ajouter le tag `flaresolverr`, puis **Test**.

Seuls les indexeurs portant le tag passent par FlareSolverr. Les autres restent directs,
et plus rapides.
