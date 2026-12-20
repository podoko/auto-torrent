# Stocker les médias sur un NAS

Par défaut, les médias sont sur le disque local (`./media`). Ils peuvent aussi vivre sur un
NAS, via un partage **NFS** monté par Docker lui-même : rien à configurer sur la machine
(ni `fstab`, ni `nfs-common`).

## Installation

Sur le NAS : créer un partage, activer NFS et autoriser l'IP de la machine en lecture et
écriture. Puis :

```bash
./setup.sh --nas 192.168.1.50:/chemin/du/partage
```

`setup.sh` crée `torrents/`, `library/` et `import/` sur le partage, puis démarre la stack.
Pour basculer une installation existante, ajouter dans `.env` :

```bash
COMPOSE_FILE=docker-compose.yml:docker-compose.nas.yml
NAS_IP=192.168.1.50
NAS_NFS_PATH=/chemin/du/partage
```

puis relancer `./setup.sh`. Les médias déjà présents dans `./media` ne sont pas déplacés.
Pour les copier, le partage n'étant monté que par Docker, passer par un montage
temporaire, puis `rsync -aH` (sans `-H`, les hardlinks sont dupliqués) :

```bash
sudo mount -t nfs 192.168.1.50:/chemin/du/partage /mnt
rsync -aH --info=progress2 media/torrents media/library /mnt/
sudo umount /mnt
```

## Organisation

```
NAS:/chemin/du/partage       (= /data dans les conteneurs)
├── torrents/{sonarr,radarr}  ce que qBittorrent partage
├── library/{anime,series,movies}  ce que Jellyfin lit (hardlinks vers torrents/)
└── import/.recycle           corbeille de Sonarr et Radarr
```

| Chemin conteneur | Emplacement                   | Monté dans                  |
|------------------|-------------------------------|-----------------------------|
| `/data`          | NAS (NFS)                     | qbittorrent, sonarr, radarr |
| `/data/library`  | NAS, lecture seule            | jellyfin                    |
| `/incomplete`    | disque local (`INCOMPLETE_DIR`) | qbittorrent               |

## Choix techniques

- **Un seul partage pour `torrents/` et `library/`.** Un hardlink ne traverse pas deux
  points de montage : avec deux partages, Sonarr copierait, même sur un seul disque du NAS.
- **NFS et pas SMB.** Les hardlinks sont natifs en NFS. En SMB, ils dépendent du firmware
  du NAS, et Sonarr se rabat sans prévenir sur une copie quand ils échouent.
- **NFSv3 et `nolock` par défaut**, parce que beaucoup de NAS grand public ne parlent pas
  NFSv4, et que l'hôte n'a pas besoin de faire tourner `rpc.statd` (un seul client écrit).
  Options modifiables avec `NAS_NFS_OPTS` dans `.env`.
- **Téléchargements en cours en local.** Un torrent écrit ses morceaux dans le désordre,
  ce que NFS encaisse mal. qBittorrent déplace le fichier sur le NAS une fois terminé.
- **E/S disque POSIX** dans qBittorrent (appliqué par `setup.sh`). Le mode par défaut de
  libtorrent 2 (mmap) se comporte mal sur un système de fichiers réseau : mémoire qui
  gonfle, blocages, fichiers manquants après une micro-coupure.
- **Jellyfin ne voit pas les nouveaux fichiers tout seul.** Sa surveillance en temps réel
  repose sur inotify, aveugle aux changements sur NFS. Ce sont Sonarr et Radarr qui le
  préviennent à chaque import (connecteur configuré par `setup.sh`).

Si le NAS est éteint ou injoignable, les conteneurs qui montent le partage refusent de
démarrer. C'est voulu : ils n'écrivent pas dans un dossier vide à la place du NAS.

## Dépannage

| Symptôme                                    | Piste                                          |
|---------------------------------------------|------------------------------------------------|
| `no route to host` / `connection timed out` | NAS éteint, mauvaise IP                         |
| `access denied by server`                   | IP de la machine non autorisée dans l'export NFS |
| `protocol not supported`                    | version NFS : ajuster `NAS_NFS_OPTS`            |
| Fichiers appartenant à un UID inattendu     | le NAS impose son propre utilisateur : sans gravité tant que les conteneurs peuvent écrire |

Changer les options NFS impose de recréer le volume : `docker compose down`, supprimer le
volume (`docker volume ls | grep nas-data`, puis `docker volume rm <nom>`), puis `./setup.sh`.
