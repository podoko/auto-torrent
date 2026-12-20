# Dépannage

Premier réflexe dans tous les cas : relancer `./setup.sh`. Il est fait pour être relancé
et s'arrête sur un message qui dit quoi corriger. Ensuite, les journaux :

```bash
docker compose ps                          # tous les services doivent être « Up »
docker compose logs --tail 100 sonarr      # ou radarr, prowlarr, qbittorrent, jellyfin
```

## Pendant l'installation

**« port(s) déjà utilisé(s) par un autre programme ».** Un autre logiciel occupe le
port, souvent un Jellyfin ou un qBittorrent déjà installé. Mettre un autre numéro dans
la variable indiquée par le message (`JELLYFIN_PORT=8097`, par exemple) dans `.env`,
puis relancer. Pour savoir quel programme occupe le port : `sudo ss -tulpn | grep :8096`.

**« … vaut encore la valeur d'exemple ».** Un mot de passe de `.env` vaut `change-me…`.
Le remplacer, ou vider la valeur pour que `setup.sh` en génère un.

**« Docker ne répond pas ».** Après `sudo usermod -aG docker $USER`, il faut fermer la
session et se reconnecter (ou redémarrer). Vérifier avec `docker run --rm hello-world`.

**« … ne répond pas » après plusieurs minutes.** Le conteneur ne démarre pas.
`docker compose logs <service>` en donne la raison : très souvent un dossier non
inscriptible (voir *Permissions* plus bas) ou un disque plein.

**« partage NFS inaccessible ».** Mode NAS : cf. [nas.md](nas.md#dépannage).

## Mots de passe

Ils sont tous dans `.env` (`cat .env`).

| Je veux…                                    | Faire                                                                 |
|---------------------------------------------|-----------------------------------------------------------------------|
| changer `ADMIN_PASS` ou `ADMIN_USER`        | le changer dans `.env`, puis `./setup.sh` : il l'applique aux quatre applications |
| changer le mot de passe du compte `famille` | Jellyfin > *Tableau de bord > Utilisateurs*, puis le reporter dans `.env` |
| retrouver `JELLYFIN_ADMIN_PASS` perdu       | voir ci-dessous                                                       |

`setup.sh` crée le compte de visionnage une seule fois : changer
`JELLYFIN_USER_PASS` dans `.env` ne change pas le mot de passe dans Jellyfin.

**Mot de passe administrateur Jellyfin oublié.** Sur la page de connexion de Jellyfin,
depuis un appareil du réseau local : *Mot de passe oublié ?*, saisir le nom du compte.
Jellyfin écrit alors un code dans un fichier sur la machine :

```bash
find config/jellyfin -name 'passwordreset*'   # puis cat sur le fichier trouvé
```

Saisir ce code dans Jellyfin, choisir un nouveau mot de passe, puis le reporter dans
`JELLYFIN_ADMIN_PASS`.

Un mot de passe changé directement dans l'interface de Sonarr, Radarr, Prowlarr ou
qBittorrent est remplacé par celui du `.env` à la relance suivante de `./setup.sh` :
c'est le `.env` qui fait foi.

**qBittorrent refuse toute connexion, même avec le bon mot de passe.** Après plusieurs
échecs, il bannit l'adresse qui s'est trompée : souvent Sonarr ou Radarr, après un
changement de mot de passe. Le bannissement est levé au redémarrage :
`docker compose restart qbittorrent`.

**Jellyfin : compte verrouillé.** Après trois échecs (cinq pour un administrateur),
Jellyfin désactive le compte. Pour un compte de visionnage, l'administrateur le
réactive dans *Tableau de bord > Utilisateurs > le compte* (décocher *Désactiver cet
utilisateur*). Pour l'administrateur lui-même, passer par *Mot de passe oublié*.

## Au quotidien

**Une série ou un film ne trouve rien.** Dans l'ordre :

1. Fiche du titre > **Interactive Search** (loupe). Si la liste est vide, aucun indexeur
   ne connaît ce titre : il faut un indexeur français, cf. [indexeurs.md](indexeurs.md).
   Si elle contient des releases rejetées, le survol en donne le motif.
2. Le profil est-il bien un profil **FR** ? Les profils par défaut rejettent le
   français, cf. [utilisation.md](utilisation.md#ajouter-un-film).
3. Prowlarr > *Indexers* : un indexeur en rouge est en échec (site en panne, identifiants
   expirés, Cloudflare).

**Un téléchargement reste bloqué à 0 %, ou « stalled ».** La release n'a plus de
sources. Dans Sonarr ou Radarr > *Activity > Queue*, la supprimer en cochant
*Blocklist release* : une autre sera cherchée. Si tous les téléchargements sont lents,
vérifier la redirection du port BitTorrent sur la box.

**Téléchargé mais jamais importé.** *Activity > Queue* affiche une icône orange avec le
motif. Les cas courants :

- le fichier ne correspond pas à l'épisode attendu : *Manual Import* pour l'associer ;
- **permissions** : les dossiers des médias doivent appartenir à l'utilisateur de
  `PUID`/`PGID` du `.env` (`ls -ln media`). Corriger avec
  `sudo chown -R $(id -u):$(id -g) media`.

**Importé, mais absent de Jellyfin.** Sonarr et Radarr préviennent Jellyfin à chaque
import. Si ça n'a pas marché : Jellyfin > *Tableau de bord > Bibliothèques > Analyser
toutes les bibliothèques*. Mauvaise affiche ou mauvais titre : cf.
[utilisation.md](utilisation.md).

**Le disque est plein.** cf. [exploitation.md](exploitation.md).

## Repartir de zéro

Pour tout réinstaller en gardant les fichiers vidéo :

```bash
docker compose down
rm -rf config .env          # bases, comptes, séries suivies, torrents en cours
./setup.sh
```

Les séries et films déjà téléchargés restent dans le dossier des médias. Il suffit de
les ré-ajouter dans Sonarr et Radarr (*Library Import*) pour qu'ils soient reconnus.

Pour tout désinstaller : la même chose, puis supprimer le dossier du projet et, si
voulu, le dossier des médias. Les images Docker se suppriment avec `docker image prune -a`
(attention : cette commande supprime aussi les images inutilisées des autres projets).
