# Comment ça marche

Toute la configuration décrite ici est appliquée par `setup.sh`, à partir des fichiers de
`bootstrap/`. Pour la modifier durablement, changer ces fichiers puis relancer
`./setup.sh`. Une modification faite dans l'interface est écrasée au prochain passage pour
les éléments gérés (Custom Formats, profils FR, nommage) et conservée pour tout le reste.

## Le trajet d'un épisode

```
Prowlarr ──indexeurs──▶ Sonarr / Radarr ──choisit une release──▶ qBittorrent
                                                                     │
        /incomplete (en cours) ──terminé──▶ /data/torrents/sonarr (seed)
                                                                     │
                     hardlink, pas de copie ◀── Sonarr importe ──────┘
                              │
                 /data/library/anime/Série/Season 1/… ──▶ Jellyfin
```

## Déduplication

Native, sans configuration. Sonarr raisonne en `(série TheTVDB, saison, épisode)`, pas en
chaînes de caractères. Deux releases de titres différents pour le même épisode
(`Youjo.Senki.S02E08` et `Saga of Tanya the Evil S02E08`) sont reconnues comme un seul
épisode, et la seconde est ignorée.

## Filtrage français : Custom Formats

Sonarr v4 n'a plus de Language Profiles. Le filtrage passe par des Custom Formats notés,
combinés à un score minimum sur le profil.

### Profil « Anime FR » (Sonarr)

| Custom Format   | Regex sur le titre de release          | Score   |
|-----------------|----------------------------------------|---------|
| `FR`            | `\b(VOSTFR\|SUBFRENCH\|FRENCH\|VF)\b`  | +1000   |
| `Tsundere-Raws` | `Tsundere-Raws`                        | +50     |
| `KAF`           | `-KAF\b`                               | +20     |
| `Exclusions`    | `\b(RAW\|VOSTA\|HardSub)\b`            | -10000  |

**Minimum Custom Format Score = 1** : toute release sans marqueur français tombe à 0 et
est rejetée (*« Custom Formats have score 0 below Series profile minimum 1 »*). Les scores
de team départagent deux releases équivalentes.

> **`MULTi` est volontairement absent du format `FR`.** Chez les teams françaises il
> signifie VF+VOSTFR, mais chez ToonsHub ou Ironclad `MULTi` / `Multi-Audio` désigne du
> japonais+anglais **sans français**. Le retirer ne fait rien perdre : les releases MULTi
> des teams FR portent toujours aussi `VF`, `FRENCH` ou `SUBFRENCH` dans leur titre.

### Profil « Séries FR » (Sonarr)

| Custom Format       | Regex                                                          | Score  |
|---------------------|----------------------------------------------------------------|--------|
| `MULTi-VF`          | `\b(MULTi\|VFF\|VF2\|VFQ\|VFI\|VF\|TRUEFRENCH\|FRENCH)\b`        | +2000  |
| `VOSTFR`            | `\b(VOSTFR\|SUBFRENCH)\b`                                       | +1000  |
| `Exclusions séries` | `\b(RAW\|HardSub)\b`                                            | -10000 |

Pour les séries occidentales, le doublage est préféré au sous-titrage. Sur ces séries,
`MULTi` désigne en général VO + VF. Comme pour l'anime, le score minimum est 1 : une
release sans aucun marqueur français est rejetée.

### Profils films (Radarr)

| Custom Format | Regex                                                          | Films FR | Films FR ou MULTi |
|---------------|----------------------------------------------------------------|----------|-------------------|
| `FR`          | `\b(VOSTFR\|SUBFRENCH\|TRUEFRENCH\|FRENCH\|VOF\|VF[FQI2]?)\b`   | +1000    | +1000             |
| `MULTi`       | `\b(MULTi\d?\|Multi-Audio)\b`                                   | 0        | +1000             |
| `Exclusions`  | `\b(RAW\|VOSTA\|HardSub)\b`                                     | -10000   | -10000            |

`VF[FQI2]?` couvre `VF`, `VFF` (VF de France), `VFQ` (Québec), `VFI` et `VF2`, des
variantes majoritaires sur les films.

Sur les films, `MULTi` est souvent un vrai marqueur français, mais pas toujours (une
release internationale peut être anglais+espagnol). Dans « Films FR », il vaut donc 0 : une
release MULTi seule reste sous le minimum et n'est jamais prise automatiquement. Voir
[utilisation](utilisation.md#un-film-qui-nexiste-quen-multi) pour la récupérer quand même.

### Le piège du champ Language de Radarr

Chaque profil de Radarr porte un champ **Language**, réglé sur **`Original`** dans tous
les profils livrés par défaut (`Any`, `HD-1080p`…). `Original` désigne la langue d'origine
du film : pour un film américain, **toute release française est rejetée**
(*« Original Language (English) is wanted, but found French »*), même avec un score de
Custom Format parfait.

Les profils « Films FR » et « Films FR ou MULTi » sont donc réglés sur
**`Language: Any`** : le filtrage français passe par les Custom Formats. Un profil par
défaut ne marche que par accident, sur les films dont la langue d'origine est le français.

## Qualité : score, pas filtre binaire

Tsundere-Raws publie systématiquement 720p **et** 1080p à quelques secondes d'écart.
« Anime FR » autorise les deux (`WEB 720p`, `WEB 1080p`) avec **cutoff sur 1080p** et
**Upgrades Allowed** : si seule la 720p est disponible, Sonarr la prend et la remplace
automatiquement quand la 1080p arrive.

`Bluray-1080p` est aussi autorisé, mais **au rang le plus bas** (sous `WEB 720p`) : il sert
aux séries anciennes dont les seules releases françaises sont des rips Blu-ray. Sonarr
compare le rang de qualité *avant* le score de Custom Format : face à un fichier WEB déjà
présent, un Bluray est toujours « moins bon » et n'écrase jamais rien. Revers assumé : un
épisode récupéré en Bluray sera remplacé si une release WEB FR apparaît ensuite.

« Séries FR » accepte le Bluray-1080p à son rang normal (le plus haut). Ses upgrades sont
désactivés, donc rien ne peut y être écrasé.

« Films FR » suit la même logique (720p et 1080p, cutoff 1080p, upgrades activés), avec
**`Remux-1080p` désactivé** : 20 à 30 Go par film, sans purge automatique. Pour le
réactiver, le passer à `allowed: true` dans `bootstrap/radarr/qualityprofiles.json`, puis
relancer `./setup.sh` (une modification dans l'interface serait écrasée).

## Hardlinks : un fichier, deux emplacements, zéro copie

qBittorrent doit garder le fichier dans `torrents/` pour continuer à le partager, et
Jellyfin le veut rangé dans `library/`. Sonarr et Radarr importent par **hardlink** : le
même fichier apparaît aux deux endroits sans occuper deux fois la place.

Condition : `torrents/` et `library/` doivent être sur le **même système de fichiers**, vu
au **même chemin** par qBittorrent, Sonarr et Radarr. D'où un unique montage `/data` dans
les trois conteneurs. C'est aussi ce qui évite tout *Remote Path Mapping*.

`/incomplete` est l'exception voulue : seul qBittorrent le voit, et il y écrit les
téléchargements en cours. Un torrent écrit ses morceaux dans le désordre, ce qu'un partage
réseau encaisse mal. qBittorrent déplace le fichier vers `/data/torrents` une fois
terminé, et Sonarr n'importe qu'après.

## Ce qui est configuré, et où

| Élément                                  | Fichier source                         |
|------------------------------------------|----------------------------------------|
| Custom Formats                           | `bootstrap/{sonarr,radarr}/customformats.json` |
| Profils FR                               | `bootstrap/{sonarr,radarr}/qualityprofiles.json` |
| Nommage, corbeille, hardlinks, .nfo      | `bootstrap/{sonarr,radarr}/settings.json` |
| Indexeurs publics (`--indexers`)         | `bootstrap/prowlarr/indexers.json`     |
| qBittorrent, Jellyfin, liaisons          | `scripts/bootstrap.py`                 |
