# auto-torrent : séries, films et anime en français, automatiquement

Une stack Docker qui suit des séries et des films, récupère automatiquement les sorties
**en français** (VF, VOSTFR), les range proprement et les sert sur la TV, le téléphone ou
un PC via Jellyfin.

| Service     | Rôle                                                        |
|-------------|-------------------------------------------------------------|
| Sonarr      | Liste des séries suivies, filtrage français, import         |
| Radarr      | Même chose pour les films                                   |
| Prowlarr    | Connecteur unique vers les sites de torrents (indexeurs)    |
| qBittorrent | Client torrent dédié à l'automatisation                      |
| Jellyfin    | Lecture : TV, mobile, navigateur                            |

Pas d'application maison : tout repose sur la configuration de ces outils, que
`setup.sh` applique en une commande (profils français, liaisons entre les services,
bibliothèques et comptes Jellyfin).

## Prérequis

- Linux (une machine qui reste allumée : PC, mini-PC, serveur)
- [Docker Engine](https://docs.docker.com/engine/install/) avec Compose v2 (commande
  `docker compose`), utilisable sans `sudo` (`sudo usermod -aG docker $USER`, puis se
  reconnecter), lancé au démarrage de la machine (`sudo systemctl enable docker` si ce
  n'est pas déjà le cas)
- `git` et `python3` (déjà présents sur la plupart des distributions)
- De la place disque pour les médias : compter 1 à 4 Go par film, 0,3 à 1,5 Go par épisode

## Installation

```bash
git clone https://github.com/podoko/auto-torrent.git
cd auto-torrent
./setup.sh --indexers
```

Le script pose quelques questions (identifiants, mots de passe, dossier des médias), puis
télécharge les images, démarre la stack et configure chaque application. Compter
5 minutes, surtout du téléchargement. À la fin, il affiche les adresses des interfaces.

### Comptes

| Compte                     | Sert à                                   | Mot de passe (`.env`) |
|----------------------------|------------------------------------------|-----------------------|
| administrateur             | Sonarr, Radarr, Prowlarr, qBittorrent    | `ADMIN_PASS`          |
| administrateur Jellyfin    | réglages de Jellyfin                     | `JELLYFIN_ADMIN_PASS` |
| visionnage (`famille`)     | regarder : TV, téléphone, proches         | `JELLYFIN_USER_PASS`  |

Les mots de passe laissés vides à l'installation sont générés et notés dans `.env`. Le
compte de visionnage n'a aucun droit d'administration ni de suppression : c'est le seul à
saisir sur une TV ou à partager. Pour changer un mot de passe : le modifier dans `.env`,
puis relancer `./setup.sh`.

| Option                | Effet                                                              |
|-----------------------|--------------------------------------------------------------------|
| `--indexers`          | ajoute des indexeurs publics (liste : `bootstrap/prowlarr/indexers.json`) |
| `--media-dir DOSSIER` | médias ailleurs que dans `./media`, par exemple sur un second disque |
| `--nas IP:/chemin`    | médias sur un NAS en NFS, cf. [docs/nas.md](docs/nas.md)            |
| `--gpu`               | transcodage matériel dans Jellyfin (proposé tout seul si détecté)  |
| `-y`                  | aucune question, valeurs par défaut et mot de passe généré          |

`--media-dir`, `--nas` et `--gpu` ne servent qu'à la première installation. Ensuite,
c'est `.env` qui fait foi : modifier `COMPOSE_FILE` et les variables, puis relancer.

`setup.sh` peut être relancé à tout moment : il conserve `.env`, ne touche ni aux médias
ni aux séries suivies, et remet la configuration attendue en place.

## Après l'installation

1. **Indexeurs.** `--indexers` suffit pour l'anime. Pour les films et les séries en VF,
   il faut ajouter au moins un indexeur français dans Prowlarr : cf.
   [docs/indexeurs.md](docs/indexeurs.md). C'est l'étape qui décide de ce que la stack
   peut trouver.
2. **Port BitTorrent.** Sur la box, rediriger le port `6881` (`TORRENT_PORT` dans
   `.env`, TCP et UDP) vers cette machine. Sans ça, les téléchargements marchent mais le
   partage reste faible. **C'est le seul port à rediriger**, cf. *Sécurité*.
3. **Ajouter une série ou un film**, cf. [docs/utilisation.md](docs/utilisation.md).
   Toujours avec un profil **FR** : les profils par défaut rejettent les releases
   françaises.

| Service     | Adresse                  |
|-------------|--------------------------|
| Sonarr      | http://localhost:8989    |
| Radarr      | http://localhost:7878    |
| Prowlarr    | http://localhost:9696    |
| qBittorrent | http://localhost:8081    |
| Jellyfin    | http://localhost:8096    |

Depuis un autre appareil du réseau, remplacer `localhost` par l'IP de la machine.

## Sécurité

- **Ne rediriger sur la box que le port BitTorrent.** Les interfaces ci-dessus sont en
  HTTP simple : les exposer sur Internet, c'est y faire circuler les mots de passe en
  clair et les offrir aux tentatives de connexion.
- **Pour regarder hors de chez soi**, passer par un VPN comme Tailscale ou WireGuard,
  pas par une redirection du port 8096.
- **Pas d'installation sur une machine exposée directement à Internet** (VPS, seedbox)
  sans pare-feu adapté : Docker publie les ports sur toutes les interfaces et passe
  outre `ufw`.
- `.env` contient tous les mots de passe : il est créé lisible par vous seul, à ne pas
  partager.
- **Votre adresse IP est visible de tous les pairs** des torrents téléchargés ou
  partagés. La stack n'intègre pas de VPN pour BitTorrent : à vous de voir selon votre
  situation (cf. *Avertissement*).

## Commandes utiles

```bash
docker compose ps                 # état des services
docker compose logs -f sonarr     # journaux d'un service
docker compose down               # arrêt propre (toujours préférer à un kill)
git pull && docker compose pull && ./setup.sh  # tout mettre à jour
```

Un problème ? Voir [docs/depannage.md](docs/depannage.md).

## Documentation

À lire après l'installation :

- [docs/indexeurs.md](docs/indexeurs.md) : trouver des releases françaises, ajouter
  un indexeur
- [docs/utilisation.md](docs/utilisation.md) : ajouter une série ou un film, regarder,
  corriger une identification
- [docs/depannage.md](docs/depannage.md) : installation qui échoue, mot de passe perdu,
  titre introuvable, repartir de zéro

Référence :

- [docs/fonctionnement.md](docs/fonctionnement.md) : filtrage français, profils de
  qualité, hardlinks
- [docs/exploitation.md](docs/exploitation.md) : sauvegarde, migration, seeding,
  espace disque, ce qu'il ne faut jamais faire
- [docs/nas.md](docs/nas.md) : stocker les médias sur un NAS
- [CONTRIBUTING.md](CONTRIBUTING.md) : tests, mises à jour des applications (pour qui
  maintient le dépôt ou un fork)

### Vocabulaire

| Terme            | Sens                                                                 |
|------------------|----------------------------------------------------------------------|
| release          | une version mise en ligne d'un épisode ou d'un film, par une équipe  |
| VF / VOSTFR      | doublé en français / version originale sous-titrée en français       |
| MULTi            | plusieurs pistes audio, en général VO + VF (pas toujours, cf. docs)  |
| indexeur         | site qui référence des torrents, interrogé par Prowlarr              |
| seed, seeder     | partager un fichier déjà téléchargé avec les autres pairs            |
| ratio            | quantité partagée divisée par quantité téléchargée                   |
| profil, cutoff   | qualités acceptées par Sonarr/Radarr, et celle à partir de laquelle il arrête de chercher mieux |
| Custom Format    | règle (par exemple « contient VOSTFR ») qui ajoute des points à une release |
| hardlink         | un même fichier visible à deux endroits, sans prendre deux fois la place |

## Ce que contient le dépôt

```
setup.sh                   installation et reconfiguration
scripts/bootstrap.py       configuration des applications par leurs API
bootstrap/                 configuration attendue : Custom Formats, profils, indexeurs
docker-compose.yml         stack de base, stockage local
docker-compose.nas.yml     option NAS (NFS)
docker-compose.gpu.yml     option transcodage matériel
docker-compose.flaresolverr.yml  option FlareSolverr (indexeurs derrière Cloudflare)
.env.example               modèle de .env (généré par setup.sh)
.github/                   tests automatiques et mises à jour (cf. CONTRIBUTING.md)
```

Non versionnés : `.env` (identifiants), `config/` (bases et clés des applications) et
`media/`.

## Avertissement

Cet outil automatise des téléchargements BitTorrent. Vous êtes responsable de ce que vous
téléchargez et partagez, selon la législation de votre pays.
