#!/usr/bin/env bash
# Installe et configure la stack auto-torrent. Relançable sans risque : un .env
# existant est conservé (seules les valeurs manquantes sont ajoutées) et la
# configuration des applications est réappliquée sans toucher aux médias.
set -euo pipefail

cd "$(dirname "$0")"

usage() {
  cat <<'EOF'
Usage : ./setup.sh [options]

  --indexers           ajoute des indexeurs publics (bootstrap/prowlarr/indexers.json)
  --nas IP:/chemin     médias sur un partage NFS au lieu du disque local
  --media-dir DOSSIER  dossier des médias en stockage local (défaut : ./media)
  --gpu                transcodage matériel Jellyfin (/dev/dri)
  -y, --yes            aucune question : valeurs par défaut, mot de passe généré
  --no-start           prépare .env et les dossiers sans lancer la stack
  -h, --help           cette aide

Les options --nas, --media-dir et --gpu ne servent qu'à la création du .env.
Ensuite, c'est .env qui fait foi : le modifier puis relancer ./setup.sh.
EOF
}

INDEXERS=0 YES=0 START=1 NAS="" MEDIA="" GPU=""
while [ $# -gt 0 ]; do
  case "$1" in
    --indexers) INDEXERS=1 ;;
    --nas) NAS="${2:?--nas attend IP:/chemin}"; shift ;;
    --media-dir) MEDIA="${2:?--media-dir attend un dossier}"; shift ;;
    --gpu) GPU=1 ;;
    -y|--yes) YES=1 ;;
    --no-start) START=0 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Option inconnue : $1" >&2; usage >&2; exit 1 ;;
  esac
  shift
done

say()  { printf '\n==> %s\n' "$*"; }
info() { printf '  %s\n' "$*"; }
die()  { printf '\nERREUR : %s\n' "$*" >&2; exit 1; }

ask() {  # ask VARIABLE "question" défaut
  local answer
  if [ "$YES" = 1 ] || [ ! -t 0 ]; then printf -v "$1" '%s' "$3"; return; fi
  read -r -p "  $2 [$3] : " answer
  printf -v "$1" '%s' "${answer:-$3}"
}

# --------------------------------------------------------------- prérequis
say "Vérification des prérequis"
command -v docker >/dev/null || die "Docker n'est pas installé : https://docs.docker.com/engine/install/"
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 manquant (commande « docker compose »)"
docker info >/dev/null 2>&1 || die "Docker ne répond pas. Démon arrêté, ou utilisateur hors du groupe docker :
  sudo usermod -aG docker \$USER   (puis se déconnecter / reconnecter)"
command -v python3 >/dev/null || die "python3 est requis (paquet python3)"
[ "$(id -u)" = 0 ] && info "Attention : lancé en root, les fichiers appartiendront à root."
info "OK"

# --------------------------------------------------------------------- .env
env_get() {  # valeur d'une clé, sans les guillemets éventuels
  local v
  v="$(grep -E "^$1=" .env 2>/dev/null | tail -n1 | cut -d= -f2- || true)"
  [[ "$v" =~ ^\"(.*)\"$ || "$v" =~ ^\'(.*)\'$ ]] && v="${BASH_REMATCH[1]}"
  printf '%s' "$v"
}
env_put() {  # écrit KEY=VALUE dans .env (remplace la ligne si elle existe)
  python3 - "$1" "$2" <<'PY2'
import re, sys, pathlib
k, v = sys.argv[1], sys.argv[2]
# Caractères spéciaux : valeur entre apostrophes, seul format lu à l'identique par
# Docker Compose, les bibliothèques dotenv et « source .env ».
if not re.fullmatch(r"[A-Za-z0-9_./:@%+,=-]*", v):
    if "'" in v:
        sys.exit(f"ERREUR : apostrophe non prise en charge dans {k}")
    v = f"'{v}'"
p = pathlib.Path(".env")
lines = p.read_text().splitlines(True)
if any(l.startswith(k + "=") for l in lines):
    lines = [f"{k}={v}\n" if l.startswith(k + "=") else l for l in lines]
else:
    lines.append(f"{k}={v}\n")
p.write_text("".join(lines))
PY2
}
env_set() {  # n'écrase jamais une valeur existante non vide
  [ -n "$(env_get "$1")" ] && return
  [ -n "$2" ] || return 0
  env_put "$1" "$2"
  info "$1 renseigné"
}
host_tz() { timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || echo Europe/Paris; }
randhex() { python3 -c 'import secrets; print(secrets.token_hex(16))'; }
randpass() { python3 -c 'import secrets; print(secrets.token_urlsafe(12))'; }
api_key_of() {  # réutilise la clé d'une installation existante
  local f="config/$1/config.xml"
  if [ -f "$f" ]; then sed -n 's:.*<ApiKey>\(.*\)</ApiKey>.*:\1:p' "$f"; else randhex; fi
}

say "Fichier .env"
if [ ! -f .env ]; then
  # Créé d'emblée en 600 : il va contenir les mots de passe.
  (umask 077 && cp .env.example .env)
  info ".env créé à partir de .env.example"
  info "Trois comptes : un administrateur pour Sonarr, Radarr, Prowlarr et qBittorrent,"
  info "un administrateur Jellyfin (mot de passe distinct) et un compte Jellyfin de"
  info "visionnage, sans droits, à utiliser sur la TV et à partager."
  ask ADMIN_USER "Identifiant administrateur" "admin"
  ask ADMIN_PASS "Mot de passe Sonarr/Radarr/Prowlarr/qBittorrent (Entrée = généré)" "$(randpass)"
  while :; do
    ask JF_ADMIN_PASS "Mot de passe administrateur Jellyfin, différent (Entrée = généré)" "$(randpass)"
    [ "$JF_ADMIN_PASS" != "$ADMIN_PASS" ] && break
    info "Il doit être différent du précédent."
  done
  ask JF_USER "Compte Jellyfin de visionnage" "famille"
  ask JF_USER_PASS "Mot de passe de « $JF_USER » (Entrée = généré)" "$(randpass)"
  ask TZ_VALUE "Fuseau horaire" "$(host_tz)"

  COMPOSE="docker-compose.yml"
  if [ -n "$NAS" ]; then
    COMPOSE="$COMPOSE:docker-compose.nas.yml"
    env_put NAS_IP "${NAS%%:*}"; env_put NAS_NFS_PATH "${NAS#*:}"
  else
    [ -z "$MEDIA" ] && ask MEDIA "Dossier des médias (il faut de la place)" "./media"
    env_put MEDIA_DIR "$MEDIA"; env_put INCOMPLETE_DIR "${MEDIA%/}/incomplete"
  fi
  if [ -z "$GPU" ] && [ -e /dev/dri/renderD128 ]; then
    ask GPU_ANSWER "Carte graphique détectée : activer le transcodage matériel ? (o/n)" "o"
    case "$GPU_ANSWER" in o|O|y|Y|oui) GPU=1 ;; esac
  fi
  if [ -n "$GPU" ]; then
    COMPOSE="$COMPOSE:docker-compose.gpu.yml"
    env_put RENDER_GID "$(getent group render | cut -d: -f3)"
  fi

  env_put COMPOSE_FILE "$COMPOSE"; env_put PUID "$(id -u)"; env_put PGID "$(id -g)"
  env_put TZ "$TZ_VALUE"; env_put ADMIN_USER "$ADMIN_USER"; env_put ADMIN_PASS "$ADMIN_PASS"
  env_put JELLYFIN_ADMIN_PASS "$JF_ADMIN_PASS"
  env_put JELLYFIN_USER "$JF_USER"; env_put JELLYFIN_USER_PASS "$JF_USER_PASS"
else
  info ".env existant conservé"
  if [ -n "$NAS$MEDIA$GPU" ]; then
    info "Attention : --nas, --media-dir et --gpu sont ignorés, .env existe déjà."
    info "Modifier COMPOSE_FILE et les variables dans .env, puis relancer ./setup.sh."
  fi
fi
# Valeurs manquantes (.env copié à la main, ou ajout d'une version plus récente) :
# complétées sans rien écraser.
env_set COMPOSE_FILE docker-compose.yml
env_set PUID "$(id -u)"; env_set PGID "$(id -g)"; env_set TZ "$(host_tz)"
env_set ADMIN_USER admin; env_set ADMIN_PASS "$(randpass)"
env_set HOST_IP "$(hostname -I 2>/dev/null | awk '{print $1}')"
if [ -z "$(env_get JELLYFIN_ADMIN_PASS)" ]; then
  # Jellyfin déjà initialisé : son compte existe, on ne peut pas inventer le mot de passe.
  [ -f config/jellyfin/data/data/jellyfin.db ] && die "Jellyfin est déjà configuré : renseigner dans .env
  JELLYFIN_ADMIN_USER=<compte administrateur Jellyfin>  (par défaut : ADMIN_USER)
  JELLYFIN_ADMIN_PASS=<son mot de passe actuel>"
  env_set JELLYFIN_ADMIN_PASS "$(randpass)"
fi
# Écrit en toutes lettres : le compte Jellyfin garde son nom même si ADMIN_USER change.
env_set JELLYFIN_ADMIN_USER "$(env_get ADMIN_USER)"
# Clé absente : compte « famille ». Clé présente mais vide : pas de compte de visionnage.
grep -qE '^JELLYFIN_USER=' .env || env_put JELLYFIN_USER famille
[ -n "$(env_get JELLYFIN_USER)" ] && env_set JELLYFIN_USER_PASS "$(randpass)"
[ "$(env_get JELLYFIN_ADMIN_PASS)" != "$(env_get ADMIN_PASS)" ] \
  || die "JELLYFIN_ADMIN_PASS doit être différent de ADMIN_PASS dans .env"
env_set SONARR_API_KEY "$(api_key_of sonarr)"
env_set RADARR_API_KEY "$(api_key_of radarr)"
env_set PROWLARR_API_KEY "$(api_key_of prowlarr)"

# Valeurs effectives : le .env fait foi (c'est du shell valide, cf. env_put).
set -a
# shellcheck source=/dev/null
. ./.env
set +a
for v in PUID PGID ADMIN_USER ADMIN_PASS; do [ -n "${!v:-}" ] || die "$v vide dans .env"; done
for v in ADMIN_PASS JELLYFIN_ADMIN_PASS JELLYFIN_USER_PASS; do
  case "${!v:-}" in change-me*) die "$v vaut encore la valeur d'exemple : le changer dans .env (ou le vider pour qu'il soit généré)" ;; esac
done
case "$COMPOSE_FILE" in *nas*) [ -n "${NAS_IP:-}" ] && [ -n "${NAS_NFS_PATH:-}" ] || die "mode NAS : NAS_IP et NAS_NFS_PATH requis dans .env" ;; esac
case "$COMPOSE_FILE" in *gpu*) [ -n "${RENDER_GID:-}" ] || die "option GPU : RENDER_GID requis dans .env" ;; esac

# ------------------------------------------------------------ ports libres
# Avant de créer quoi que ce soit : un port pris par un autre programme (un Jellyfin
# déjà installé, par exemple) ferait échouer « docker compose up » au milieu.
say "Ports"
port_free() {  # port_free PORT tcp|udp
  python3 - "$1" "$2" <<'PY3'
import socket, sys
port, proto = int(sys.argv[1]), sys.argv[2]
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM if proto == "tcp" else socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.bind(("0.0.0.0", port))
except OSError:
    sys.exit(1)
PY3
}
# Ports déjà publiés par cette stack (relance) : pas un conflit.
OURS="$(docker compose ps --format '{{.Ports}}' 2>/dev/null || true)"
BUSY=()
while read -r var port proto; do
  case "$OURS" in *":$port->"*) continue ;; esac
  port_free "$port" "$proto" || BUSY+=("$port/$proto  ($var dans .env)")
done <<EOF
SONARR_PORT ${SONARR_PORT:-8989} tcp
RADARR_PORT ${RADARR_PORT:-7878} tcp
PROWLARR_PORT ${PROWLARR_PORT:-9696} tcp
QBT_PORT ${QBT_PORT:-8081} tcp
TORRENT_PORT ${TORRENT_PORT:-6881} tcp
TORRENT_PORT ${TORRENT_PORT:-6881} udp
JELLYFIN_PORT ${JELLYFIN_PORT:-8096} tcp
JELLYFIN_DISCOVERY_PORT ${JELLYFIN_DISCOVERY_PORT:-7359} udp
EOF
if [ ${#BUSY[@]} -gt 0 ]; then
  die "port(s) déjà utilisé(s) par un autre programme :
$(printf '  %s\n' "${BUSY[@]}")
Choisir un autre numéro pour la variable indiquée dans .env (par exemple
JELLYFIN_PORT=8097), puis relancer ./setup.sh.
Pour voir quel programme l'occupe : sudo ss -tulpn | grep :<port>"
fi
info "OK"

# ---------------------------------------------------------------- dossiers
say "Dossiers"
# Même arborescence partout : qBittorrent range par catégorie dans torrents/,
# Sonarr et Radarr importent par hardlink dans library/. Les .keep évitent que
# Jellyfin ignore une bibliothèque vide.
TREE="torrents/sonarr torrents/radarr library/anime library/series library/movies import/.recycle"
mkdir -p config/{prowlarr,sonarr,radarr,qbittorrent,jellyfin} "${INCOMPLETE_DIR:-./media/incomplete}"
case "$COMPOSE_FILE" in
  *nas*)
    info "création de l'arborescence sur le NAS ${NAS_IP}:${NAS_NFS_PATH}"
    docker compose run --rm --no-deps --user "$PUID:$PGID" --entrypoint sh sonarr -c \
      "cd /data && mkdir -p $TREE && touch library/anime/.keep library/series/.keep library/movies/.keep" \
      || die "partage NFS inaccessible (NAS allumé ? export autorisé pour cette machine ?)"
    ;;
  *)
    M="${MEDIA_DIR:-./media}"
    for d in $TREE; do mkdir -p "$M/$d"; done
    touch "$M"/library/{anime,series,movies}/.keep
    info "arborescence prête dans $M"
    ;;
esac

python3 scripts/bootstrap.py qbt-init

[ "$START" = 1 ] || { say "Prêt. Lancer ./setup.sh sans --no-start pour démarrer."; exit 0; }

# --------------------------------------------------------------- démarrage
say "Démarrage de la stack (le premier téléchargement des images prend quelques minutes)"
docker compose up -d

ARGS=()
[ "$INDEXERS" = 1 ] && ARGS+=(--indexers)
# Code 3 : qBittorrent a banni Sonarr ou Radarr (essais avec d'anciens identifiants) ;
# son redémarrage lève le bannissement.
rc=0
python3 scripts/bootstrap.py configure "${ARGS[@]}" || rc=$?
if [ "$rc" = 3 ]; then
  say "Redémarrage de qBittorrent, puis vérification"
  docker compose restart qbittorrent
  python3 scripts/bootstrap.py configure "${ARGS[@]}"
elif [ "$rc" != 0 ]; then
  exit "$rc"
fi

# ------------------------------------------------------------------ résumé
cat <<EOF

Tout est en place. Comptes (mots de passe dans .env) :
  ${ADMIN_USER}  Sonarr, Radarr, Prowlarr, qBittorrent   ADMIN_PASS
  ${JELLYFIN_ADMIN_USER:-$ADMIN_USER}  administration de Jellyfin             JELLYFIN_ADMIN_PASS
EOF
[ -n "${JELLYFIN_USER:-}" ] && echo "  ${JELLYFIN_USER}  Jellyfin, pour la TV et les proches     JELLYFIN_USER_PASS"
cat <<EOF

  Sonarr       http://localhost:${SONARR_PORT:-8989}    séries
  Radarr       http://localhost:${RADARR_PORT:-7878}    films
  Prowlarr     http://localhost:${PROWLARR_PORT:-9696}    indexeurs
  qBittorrent  http://localhost:${QBT_PORT:-8081}    torrents
  Jellyfin     http://localhost:${JELLYFIN_PORT:-8096}    lecture

Étapes suivantes :
EOF
[ "$INDEXERS" = 1 ] || echo "  - ajouter des indexeurs dans Prowlarr (ou relancer : ./setup.sh --indexers)"
cat <<EOF
  - rediriger le port ${TORRENT_PORT:-6881} (TCP et UDP) vers cette machine sur la box
  - ajouter une série ou un film : voir docs/utilisation.md
EOF
