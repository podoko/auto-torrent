# Utilisation au quotidien

## Ajouter un anime

Sonarr > **Series > Add New** > rechercher le titre :

- profil **« Anime FR »**
- root folder **`/data/library/anime`**
- **Series Type : `Standard`** (voir plus bas)

Sonarr connaît alors la liste complète des épisodes et récupère chaque nouvelle sortie
automatiquement (RSS toutes les 15 min). *Monitor: Future Episodes* ne prend que les
épisodes à venir. Pour rattraper une saison en cours, choisir *All Episodes*.

### Pourquoi `Standard` et pas `Anime`

Les releases françaises de nyaa sont numérotées en `SxxExx` (`Clevatess.S02E08`), pas en
numérotation absolue. Le type `Anime` est à réserver aux séries dont les releases utilisent
un numéro absolu (`Naruto - 342`).

## Ajouter une série (hors anime)

Même chose, avec le profil **« Séries FR »** et le root folder **`/data/library/series`**.
« Séries FR » préfère le MULTi/VF au VOSTFR, cf. [fonctionnement](fonctionnement.md).

### Si une série ne matche pas

Le découpage en saisons du release group ne correspond pas toujours à TheTVDB. Pour le
diagnostiquer, lancer une **Manual Search** sur un épisode connu : la liste affiche le
motif de rejet de chaque release. En cas de décalage de saison, corriger via une Scene
Mapping.

## Ajouter un film

Radarr > **Movies > Add New** > rechercher le titre :

- profil **« Films FR »**
- root folder **`/data/library/movies`**
- **Minimum Availability : `Released`**

Radarr cherche un fichier unique : une fois le film importé et le cutoff atteint (1080p),
il ne cherche plus rien. Un film annoncé mais pas encore sorti reste *monitored* jusqu'à
ce qu'une release passe les filtres.

Le choix du profil n'est pas cosmétique : **les profils par défaut de Radarr rejettent les
releases françaises** (cf. [le piège du champ Language](fonctionnement.md#le-piège-du-champ-language-de-radarr)).

### Un film qui n'existe qu'en MULTi

Les releases seulement marquées `MULTi` ne sont jamais prises automatiquement dans
« Films FR », parce que `MULTi` ne garantit pas la présence du français. Pour en
récupérer une :

1. **Grab manuel**, le cas courant. Le film > **Search (loupe) > Interactive Search** :
   Radarr liste *toutes* les releases, y compris celles qu'il rejette, avec le motif au
   survol. Un clic sur une release rejetée force le téléchargement.
2. **Profil « Films FR ou MULTi »**, pour un film dont on sait qu'aucune release
   explicitement française ne sortira. À assigner **film par film** (fiche du film >
   Edit > Quality Profile), jamais comme profil par défaut.

> Si le film a **déjà** un fichier mieux noté, l'import d'un grab manuel est refusé
> (*« Not an upgrade… »*) et le torrent reste dans **Activity > Queue**. Forcer alors via
> **Manual Import**, ou supprimer d'abord le fichier existant.

## Regarder

### Jellyfin

Interface sur **http://localhost:8096**, ou depuis un autre appareil du réseau sur
**http://IP-de-la-machine:8096** (`HOST_IP` dans `.env`). Applications disponibles pour
Android TV, Fire TV, iOS, Android, et lecture dans le navigateur.

**Hors de chez soi** : ne pas rediriger le port 8096 sur la box (mots de passe en clair
sur Internet). Passer par un VPN comme Tailscale ou WireGuard : le téléphone se comporte
alors comme s'il était à la maison.

Sur la TV et pour les proches, se connecter avec le **compte de visionnage**
(`JELLYFIN_USER` dans `.env`, `famille` par défaut), jamais avec l'administrateur. Pour
d'autres personnes : Tableau de bord > Utilisateurs > ajouter, sans cocher
*Administrateur*.

Les bibliothèques **Animés**, **Séries** et **Films** sont créées par `setup.sh`. Les
nouveaux épisodes apparaissent dès leur import : Sonarr et Radarr préviennent Jellyfin
eux-mêmes.

### Directement

Les fichiers sont dans `media/library/` (ou le dossier choisi à l'installation), rangés
`Série/Season N/Série - S02E08 - Titre WEBDL-1080p.mkv` et
`Film (2024)/Film (2024) Bluray-1080p.mkv`.
VLC les lit tels quels, sous-titres ASS compris.

## Identification dans Jellyfin : ce sont les .nfo qui font foi

Laissé à lui-même, Jellyfin devine la série à partir du nom du dossier, ce qui donne des
identifications fantaisistes sur les anime récents mal référencés. Sonarr et Radarr
écrivent donc à chaque import un `.nfo` (`tvshow.nfo` pour une série, `<nom du film>.nfo`
pour un film) avec les identifiants exacts
déjà connus, que Jellyfin lit en priorité.

**Si une série est déjà mal identifiée**, les `.nfo` ne suffisent pas : Jellyfin garde
son match. Pour le forcer, série par série :

> Série > menu **⋮** > **Actualiser les métadonnées** > cocher
> **« Remplacer toutes les métadonnées »** > Actualiser

Autre possibilité : **⋮ > Identifier**, puis saisir l'ID TheTVDB ou TheMovieDB. Sonarr
affiche l'ID exact de chaque série dans l'URL de sa fiche.

Pour régénérer les `.nfo` après coup : Sonarr / Radarr > la fiche > **⋮ > Refresh**.

## Transcodage matériel

Avec l'option GPU (`--gpu`, ou proposée par `setup.sh` si une carte est détectée), il reste
à l'activer dans Jellyfin : **Tableau de bord > Lecture > Transcodage > Accélération
matérielle : VAAPI**, périphérique `/dev/dri/renderD128`.

C'est surtout utile pour les **sous-titres ASS** : les clients TV ne savent souvent pas les
afficher, Jellyfin les incruste alors dans l'image, ce qui impose un transcodage.
