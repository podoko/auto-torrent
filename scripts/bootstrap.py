#!/usr/bin/env python3
"""Configure la stack auto-torrent par les API des applications.

Idempotent : on peut le relancer à tout moment, il remet la configuration attendue
(décrite dans bootstrap/) sans toucher au reste (séries, films, torrents, indexeurs
ajoutés à la main). Le fichier .env fait foi pour les identifiants et les clés.

Usage :
  scripts/bootstrap.py qbt-init        avant le démarrage : configuration initiale de
                                       qBittorrent, puis resynchronisation de ses identifiants
  scripts/bootstrap.py configure [--indexers]

Aucune dépendance : bibliothèque standard de Python 3.8+.
"""

import argparse
import base64
import hashlib
import json
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "bootstrap"


# --------------------------------------------------------------------------- outils

def log(msg):
    print(f"  {msg}", flush=True)


def step(msg):
    print(f"\n==> {msg}", flush=True)


def fail(msg):
    print(f"\nERREUR : {msg}", file=sys.stderr)
    sys.exit(1)


def load_env():
    env = {}
    path = ROOT / ".env"
    if not path.exists():
        fail(".env introuvable : lancer ./setup.sh")
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip("'\"")
    # Par défaut, l'administrateur Jellyfin porte le même identifiant (mot de passe distinct).
    env["JELLYFIN_ADMIN_USER"] = env.get("JELLYFIN_ADMIN_USER") or env.get("ADMIN_USER", "")
    for key in ("ADMIN_USER", "ADMIN_PASS", "SONARR_API_KEY", "RADARR_API_KEY", "PROWLARR_API_KEY",
                "JELLYFIN_ADMIN_PASS"):
        if not env.get(key):
            fail(f"{key} manquant dans .env : relancer ./setup.sh")
    return env


def load_json(path):
    return json.loads((DATA / path).read_text())


class HttpError(Exception):
    def __init__(self, code, body):
        super().__init__(f"HTTP {code} : {body[:500]}")
        self.code = code
        self.body = body


class Api:
    def __init__(self, base, headers=None):
        self.base = base.rstrip("/")
        self.headers = headers or {}
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def request(self, method, path, body=None, form=None, params=None, raw=False):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params, doseq=True)
        headers = dict(self.headers)
        data = None
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self.opener.open(req, timeout=60) as resp:
                text = resp.read().decode()
        except urllib.error.HTTPError as e:
            raise HttpError(e.code, e.read().decode(errors="replace")) from None
        if raw:
            return text
        return json.loads(text) if text.strip() else None

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, body=body, **kw)

    def put(self, path, body=None, **kw):
        return self.request("PUT", path, body=body, **kw)


def wait_for(name, url, timeout=300):
    """Attend qu'un service réponde (n'importe quel code HTTP)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=5)
            return
        except urllib.error.HTTPError:
            return  # il répond, même par un refus
        except Exception:
            time.sleep(2)
    fail(f"{name} ne répond pas sur {url} après {timeout} s (docker compose logs {name.lower()})")


def upsert(api, path, wanted, existing, key="name", label=None, params=None):
    """Crée ou met à jour un objet, repéré par son nom."""
    current = next((o for o in existing if o.get(key) == wanted[key]), None)
    if current:
        wanted = {**current, **wanted, "id": current["id"]}
        api.put(f"{path}/{current['id']}", wanted, params=params)
        log(f"{label or path} « {wanted[key]} » : mis à jour")
        return api.get(f"{path}/{current['id']}")
    created = api.post(path, wanted, params=params)
    log(f"{label or path} « {wanted[key]} » : créé")
    return created


def set_fields(obj, values):
    """Renseigne les champs d'un objet *arr (liste fields: [{name, value}])."""
    names = {f["name"] for f in obj["fields"]}
    for name, value in values.items():
        if name not in names:
            fail(f"champ inconnu « {name} » pour {obj.get('implementation')}")
    for f in obj["fields"]:
        if f["name"] in values:
            f["value"] = values[f["name"]]
    return obj


def from_schema(api, path, implementation, name):
    schema = api.get(f"{path}/schema")
    obj = next((s for s in schema if s["implementation"] == implementation), None)
    if obj is None:
        fail(f"{implementation} absent de {path}/schema")
    obj.pop("presets", None)
    obj["name"] = name
    return obj


# ------------------------------------------------------------------- qBittorrent

def qbt_password_hash(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 100_000, dklen=64)
    return f"@ByteArray({base64.b64encode(salt).decode()}:{base64.b64encode(digest).decode()})"


def qbt_password_matches(stored, password):
    """Vérifie un mot de passe contre la valeur WebUI\\Password_PBKDF2 de qBittorrent."""
    m = re.fullmatch(r'"?@ByteArray\(([^:]+):([^)]+)\)"?', stored.strip())
    if not m:
        return False
    salt, digest = base64.b64decode(m[1]), base64.b64decode(m[2])
    computed = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 100_000, dklen=len(digest))
    return secrets.compare_digest(computed, digest)


def qbt_sync_credentials(env, conf):
    """Remet l'identifiant et le mot de passe du .env dans qBittorrent.conf.

    Contrairement aux autres applications, qBittorrent ne permet pas de changer son mot
    de passe avec une clé d'API : on le réécrit dans son fichier, qBittorrent arrêté (il
    réécrit le fichier depuis sa mémoire à l'arrêt). setup.sh le redémarre ensuite.

    Deux formats : [Preferences] WebUI\\Username (avant 5.3, et notre fichier initial),
    [WebUI] Username (5.3 et suivants, après migration par qBittorrent lui-même).
    """
    def layout(text):
        webui = re.search(r"^\[WebUI\]$(.*?)(?=^\[|\Z)", text, re.M | re.S)
        if webui and re.search(r"^(Username|Password_PBKDF2)=", webui[1], re.M):
            return "WebUI", ""
        return "Preferences", "WebUI\\"

    def section(text, name):
        m = re.search(rf"^\[{name}\]$(.*?)(?=^\[|\Z)", text, re.M | re.S)
        return m

    def current(text, key):
        name, prefix = layout(text)
        sec = section(text, name)
        m = sec and re.search(rf"^{re.escape(prefix + key)}=(.*)$", sec[1], re.M)
        return m[1] if m else ""

    text = conf.read_text()
    if (current(text, "Username") == env["ADMIN_USER"]
            and qbt_password_matches(current(text, "Password_PBKDF2"), env["ADMIN_PASS"])):
        log("qBittorrent : identifiants à jour")
        return
    log("qBittorrent : identifiants différents du .env, arrêt pour les mettre à jour")
    subprocess.run(["docker", "compose", "stop", "qbittorrent"], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL)
    text = conf.read_text()
    name, prefix = layout(text)
    values = {"Username": env["ADMIN_USER"],
              "Password_PBKDF2": f'"{qbt_password_hash(env["ADMIN_PASS"])}"'}
    sec = section(text, name)
    if sec is None:
        text = text.rstrip("\n") + f"\n\n[{name}]\n"
        sec = section(text, name)
    body = sec[1]
    for key, value in values.items():
        line = f"{prefix}{key}={value}"
        pattern = rf"^{re.escape(prefix + key)}=.*$"
        if re.search(pattern, body, re.M):
            body = re.sub(pattern, lambda _: line, body, count=1, flags=re.M)
        else:
            body = "\n" + line + body
    text = text[:sec.start(1)] + body + text[sec.end(1):]
    conf.write_text(text)
    log("qBittorrent : identifiants mis à jour")


def qbt_init(env):
    """Écrit la configuration de qBittorrent avant son démarrage.

    qBittorrent 5 n'a plus de mot de passe par défaut : sans ce fichier, il en tire un
    au hasard à chaque démarrage. Si la configuration existe déjà, seuls l'identifiant
    et le mot de passe sont remis en conformité avec le .env.
    """
    conf = ROOT / "config/qbittorrent/qBittorrent/qBittorrent.conf"
    if conf.exists():
        qbt_sync_credentials(env, conf)
        return
    conf.parent.mkdir(parents=True, exist_ok=True)
    port = env.get("QBT_PORT", "8081")
    torrent_port = env.get("TORRENT_PORT", "6881")
    conf.write_text(f"""[BitTorrent]
Session\\DefaultSavePath=/data/torrents
Session\\TempPath=/incomplete
Session\\TempPathEnabled=true
Session\\DiskIOType=Posix
Session\\Port={torrent_port}

[LegalNotice]
Accepted=true

[Preferences]
WebUI\\Address=*
WebUI\\Port={port}
WebUI\\ServerDomains=*
WebUI\\Username={env["ADMIN_USER"]}
WebUI\\Password_PBKDF2="{qbt_password_hash(env["ADMIN_PASS"])}"
""")
    log("qBittorrent : configuration initiale écrite")


def configure_qbittorrent(env):
    step("qBittorrent")
    port = env.get("QBT_PORT", "8081")
    base = f"http://localhost:{port}"
    wait_for("qBittorrent", base)
    api = Api(base)
    try:
        resp = api.post("/api/v2/auth/login", form={"username": env["ADMIN_USER"], "password": env["ADMIN_PASS"]},
                        raw=True).strip()
    except HttpError:
        resp = "Fails."
    # Connexion réussie : « Ok. » ou 204 sans contenu selon la version.
    if resp not in ("Ok.", ""):
        fail("connexion à qBittorrent refusée : le mot de passe ne correspond pas à ADMIN_PASS.\n"
             "  Relancer ./setup.sh, qui le remet en place.")
    prefs = {
        "save_path": "/data/torrents",
        "temp_path_enabled": True,
        "temp_path": "/incomplete",
        # E/S POSIX : le mode par défaut de libtorrent 2 (mmap) se comporte mal sur un
        # partage réseau (mémoire qui gonfle, blocages).
        "disk_io_type": 2,
        "listen_port": int(env.get("TORRENT_PORT", "6881")),
        # Pas d'UPnP : la redirection se fait à la main sur la box (cf. README).
        "upnp": False,
        # Gestion automatique : chaque catégorie range ses fichiers dans son dossier.
        "auto_tmm_enabled": True,
        "torrent_changed_tmm_enabled": True,
        "save_path_changed_tmm_enabled": True,
        "category_changed_tmm_enabled": True,
        # File d'attente : 5 téléchargements à la fois, seed illimité. Les torrents
        # lents ne bloquent pas la file (cf. docs/exploitation.md, Seeding).
        "queueing_enabled": True,
        "max_active_downloads": 5,
        "max_active_torrents": -1,
        "max_active_uploads": -1,
        "dont_count_slow_torrents": True,
        # Connexions : au-dessus des défauts, pour les swarms d'anime souvent larges
        # (cf. docs/exploitation.md).
        "max_connec": 800,
        "max_connec_per_torrent": 150,
        "max_uploads_per_torrent": 8,
        "announce_to_all_trackers": True,
    }
    api.post("/api/v2/app/setPreferences", form={"json": json.dumps(prefs)}, raw=True)
    log("préférences appliquées")
    existing = api.get("/api/v2/torrents/categories")
    for cat in ("sonarr", "radarr"):
        form = {"category": cat, "savePath": f"/data/torrents/{cat}"}
        endpoint = "editCategory" if cat in existing else "createCategory"
        api.post(f"/api/v2/torrents/{endpoint}", form=form, raw=True)
        log(f"catégorie « {cat} » → /data/torrents/{cat}")


# ------------------------------------------------------------------ Sonarr / Radarr

def set_auth(api, env, name):
    host = api.get("/config/host")
    host.update({
        "authenticationMethod": "forms",
        "authenticationRequired": "enabled",
        "username": env["ADMIN_USER"],
        "password": env["ADMIN_PASS"],
        "passwordConfirmation": env["ADMIN_PASS"],
    })
    api.put(f"/config/host/{host['id']}", host)
    log(f"{name} : connexion par identifiant ({env['ADMIN_USER']})")


def patch_config(api, path, values, label):
    current = api.get(path)
    current.update(values)
    api.put(f"{path}/{current['id']}", current)
    log(f"{label} : appliqué")


QBT_NEEDS_RESTART = []


def configure_arr(env, app):
    port = env.get(f"{app.upper()}_PORT", {"sonarr": "8989", "radarr": "7878"}[app])
    name = app.capitalize()
    step(name)
    base = f"http://localhost:{port}"
    wait_for(name, f"{base}/ping")
    api = Api(f"{base}/api/v3", {"X-Api-Key": env[f"{app.upper()}_API_KEY"]})
    settings = load_json(f"{app}/settings.json")

    set_auth(api, env, name)
    patch_config(api, "/config/mediamanagement", settings["mediamanagement"], "gestion des médias")
    patch_config(api, "/config/naming", settings["naming"], "nommage")

    existing = [r["path"] for r in api.get("/rootfolder")]
    for path in settings["rootFolders"]:
        if path not in existing:
            api.post("/rootfolder", {"path": path})
            log(f"dossier racine {path} : créé")

    # Custom Formats, puis profils qui les notent.
    formats = api.get("/customformat")
    for cf in load_json(f"{app}/customformats.json"):
        upsert(api, "/customformat", cf, formats, label="Custom Format")
    formats = {cf["name"]: cf["id"] for cf in api.get("/customformat")}
    profiles = api.get("/qualityprofile")
    for profile in load_json(f"{app}/qualityprofiles.json"):
        # Les profils référencent les Custom Formats par id, propre à chaque
        # installation : on les rattache par nom. Format non noté = score 0.
        scores = {fi["name"]: fi["score"] for fi in profile["formatItems"]}
        profile = dict(profile)
        profile["formatItems"] = [
            {"format": cf_id, "name": cf_name, "score": scores.get(cf_name, 0)}
            for cf_name, cf_id in formats.items()
        ]
        upsert(api, "/qualityprofile", profile, profiles, label="profil")

    # Client de téléchargement.
    client = from_schema(api, "/downloadclient", "QBittorrent", "qBittorrent")
    set_fields(client, {
        "host": "qbittorrent",
        "port": int(env.get("QBT_PORT", "8081")),
        "username": env["ADMIN_USER"],
        "password": env["ADMIN_PASS"],
        **settings["downloadClientCategory"],
    })
    client.update({"enable": True, "priority": 1,
                   "removeCompletedDownloads": True, "removeFailedDownloads": True})
    try:
        upsert(api, "/downloadclient", client, api.get("/downloadclient"), label="client")
    except HttpError as e:
        # Cas typique : identifiants changés dans qBittorrent, l'ancien client a échoué
        # en boucle et qBittorrent a banni son IP. On enregistre quand même ; le
        # bannissement est levé au redémarrage de qBittorrent (setup.sh s'en charge).
        upsert(api, "/downloadclient", client, api.get("/downloadclient"), label="client",
               params={"forceSave": "true"})
        log(f"  test de connexion à qBittorrent en échec ({e.code}), enregistré quand même")
        QBT_NEEDS_RESTART.append(name)

    # Connecteur Kodi/Emby : écrit les .nfo que Jellyfin lit en priorité.
    metadata = api.get("/metadata")
    for meta_name, fields in settings["metadata"].items():
        meta = next((m for m in metadata if m["name"] == meta_name), None)
        if meta is None:
            fail(f"métadonnées « {meta_name} » introuvables dans {name}")
        meta["enable"] = True
        set_fields(meta, fields)
        api.put(f"/metadata/{meta['id']}", meta)
        log(f"métadonnées « {meta_name} » : activées")
    return api, settings


def configure_jellyfin_notification(api, settings, jellyfin_key, name):
    notif = from_schema(api, "/notification", "MediaBrowser", "Jellyfin")
    set_fields(notif, {"host": "jellyfin", "port": 8096, "useSsl": False,
                       "apiKey": jellyfin_key, "notify": False, "updateLibrary": True})
    notif.update(settings["jellyfinNotificationEvents"])
    upsert(api, "/notification", notif, api.get("/notification"), label=f"{name} → Jellyfin")


# ------------------------------------------------------------------------ Prowlarr

def configure_prowlarr(env, with_indexers):
    step("Prowlarr")
    port = env.get("PROWLARR_PORT", "9696")
    base = f"http://localhost:{port}"
    wait_for("Prowlarr", f"{base}/ping")
    api = Api(f"{base}/api/v1", {"X-Api-Key": env["PROWLARR_API_KEY"]})
    set_auth(api, env, "Prowlarr")

    # Applications : Prowlarr pousse lui-même ses indexeurs vers Sonarr et Radarr.
    apps = api.get("/applications")
    for impl, port_in, key in (("Sonarr", 8989, "SONARR_API_KEY"), ("Radarr", 7878, "RADARR_API_KEY")):
        app = from_schema(api, "/applications", impl, impl)
        set_fields(app, {"prowlarrUrl": "http://prowlarr:9696",
                         "baseUrl": f"http://{impl.lower()}:{port_in}",
                         "apiKey": env[key]})
        app["syncLevel"] = "fullSync"
        upsert(api, "/applications", app, apps, label="application")

    if not with_indexers:
        log("indexeurs : non ajoutés (option --indexers)")
        return
    schema = None
    existing = api.get("/indexer")
    for wanted in load_json("prowlarr/indexers.json"):
        if any(i["name"] == wanted["name"] for i in existing):
            log(f"indexeur « {wanted['name']} » : déjà présent")
            continue
        if schema is None:
            schema = api.get("/indexer/schema")
        idx = next((s for s in schema if s.get("definitionName") == wanted["definitionName"]), None)
        if idx is None:
            log(f"indexeur « {wanted['name']} » : définition {wanted['definitionName']} introuvable, ignoré")
            continue
        idx = json.loads(json.dumps(idx))
        idx.pop("presets", None)
        # appProfileId 1 : profil de synchronisation par défaut de Prowlarr.
        idx.update({"name": wanted["name"], "enable": True, "appProfileId": 1})
        set_fields(idx, wanted.get("fields", {}))
        try:
            api.post("/indexer", idx)
            log(f"indexeur « {wanted['name']} » : ajouté")
        except HttpError as e:
            # Un indexeur public peut être temporairement injoignable : on n'arrête
            # pas l'installation pour autant.
            log(f"indexeur « {wanted['name']} » : échec du test, ignoré ({e.body[:200]})")


# ------------------------------------------------------------------------ Jellyfin

JELLYFIN_CLIENT = 'MediaBrowser Client="auto-torrent", Device="setup", DeviceId="auto-torrent-setup", Version="1.0"'

LIBRARIES = [
    ("Animés", "tvshows", "/data/library/anime"),
    ("Séries", "tvshows", "/data/library/series"),
    ("Films", "movies", "/data/library/movies"),
]


def configure_jellyfin(env):
    step("Jellyfin")
    port = env.get("JELLYFIN_PORT", "8096")
    base = f"http://localhost:{port}"
    wait_for("Jellyfin", f"{base}/health")
    anon = Api(base, {"Authorization": JELLYFIN_CLIENT})
    # Jellyfin répond avant d'avoir fini de démarrer : attendre l'assistant.
    for _ in range(60):
        try:
            info = anon.get("/System/Info/Public")
            break
        except (HttpError, urllib.error.URLError):
            time.sleep(2)
    else:
        fail("Jellyfin ne termine pas son démarrage")

    if not info.get("StartupWizardCompleted"):
        anon.post("/Startup/Configuration", {"UICulture": "fr", "MetadataCountryCode": "FR",
                                             "PreferredMetadataLanguage": "fr"})
        # Jellyfin exige ce GET avant le POST : il prépare l'utilisateur initial.
        anon.get("/Startup/User")
        anon.post("/Startup/User", {"Name": env["JELLYFIN_ADMIN_USER"], "Password": env["JELLYFIN_ADMIN_PASS"]})
        anon.post("/Startup/RemoteAccess", {"EnableRemoteAccess": True, "EnableAutomaticPortMapping": False})
        anon.post("/Startup/Complete")
        log(f"assistant initial : administrateur « {env['JELLYFIN_ADMIN_USER']} » créé")

    try:
        auth = anon.post("/Users/AuthenticateByName",
                         {"Username": env["JELLYFIN_ADMIN_USER"], "Pw": env["JELLYFIN_ADMIN_PASS"]})
    except HttpError:
        fail("connexion à Jellyfin refusée : le compte administrateur ne correspond pas à\n"
             "  JELLYFIN_ADMIN_USER / JELLYFIN_ADMIN_PASS dans .env")
    api = Api(base, {"Authorization": f'{JELLYFIN_CLIENT}, Token="{auth["AccessToken"]}"'})

    libraries = api.get("/Library/VirtualFolders")
    existing = {lib["Name"] for lib in libraries}
    existing_paths = {p for lib in libraries for p in lib.get("Locations", [])}
    for name, ctype, path in LIBRARIES:
        if name in existing or path in existing_paths:
            continue
        options = {
            "PathInfos": [{"Path": path}],
            "PreferredMetadataLanguage": "fr",
            "MetadataCountryCode": "FR",
            # Les .nfo écrits par Sonarr/Radarr font foi pour l'identification.
            "LocalMetadataReaderOrder": ["Nfo"],
            "SaveLocalMetadata": False,
        }
        api.post("/Library/VirtualFolders", {"LibraryOptions": options},
                 params={"name": name, "collectionType": ctype, "refreshLibrary": "false"})
        log(f"bibliothèque « {name} » → {path}")

    # Compte de visionnage, sans droits d'administration : celui à saisir sur la TV et à
    # partager. Créé une seule fois ; son mot de passe peut ensuite être changé dans
    # Jellyfin sans que setup.sh ne le rétablisse.
    viewer = env.get("JELLYFIN_USER")
    if viewer:
        users = {u["Name"].lower() for u in api.get("/Users")}
        if viewer.lower() not in users:
            if not env.get("JELLYFIN_USER_PASS"):
                fail("JELLYFIN_USER_PASS manquant dans .env")
            user = api.post("/Users/New", {"Name": viewer, "Password": env["JELLYFIN_USER_PASS"]})
            policy = api.get(f"/Users/{user['Id']}")["Policy"]
            policy.update({"IsAdministrator": False, "EnableContentDeletion": False,
                           "EnableAllFolders": True})
            api.post(f"/Users/{user['Id']}/Policy", policy)
            log(f"compte de visionnage « {viewer} » : créé (sans droits d'administration)")

    # Clé d'API pour que Sonarr et Radarr préviennent Jellyfin à chaque import.
    keys = api.get("/Auth/Keys")["Items"]
    key = next((k for k in keys if k.get("AppName") == "auto-torrent"), None)
    if key is None:
        api.post("/Auth/Keys", params={"app": "auto-torrent"})
        key = next(k for k in api.get("/Auth/Keys")["Items"] if k.get("AppName") == "auto-torrent")
        log("clé d'API « auto-torrent » : créée")
    return key["AccessToken"]


# ---------------------------------------------------------------------------- main

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("qbt-init", help="configuration initiale de qBittorrent (avant démarrage)")
    conf = sub.add_parser("configure", help="configure toutes les applications")
    conf.add_argument("--indexers", action="store_true",
                      help="ajoute les indexeurs publics de bootstrap/prowlarr/indexers.json")
    args = parser.parse_args()
    env = load_env()

    if args.cmd == "qbt-init":
        qbt_init(env)
        return

    try:
        configure_qbittorrent(env)
        sonarr, sonarr_settings = configure_arr(env, "sonarr")
        radarr, radarr_settings = configure_arr(env, "radarr")
        configure_prowlarr(env, args.indexers)
        jellyfin_key = configure_jellyfin(env)
        step("Liaison Sonarr / Radarr → Jellyfin")
        configure_jellyfin_notification(sonarr, sonarr_settings, jellyfin_key, "Sonarr")
        configure_jellyfin_notification(radarr, radarr_settings, jellyfin_key, "Radarr")
    except HttpError as e:
        fail(str(e))
    if QBT_NEEDS_RESTART:
        # Code 3 : setup.sh redémarre qBittorrent puis relance la configuration.
        print("\nqBittorrent doit être redémarré pour lever un bannissement d'IP.")
        sys.exit(3)
    print("\nConfiguration terminée.")


if __name__ == "__main__":
    main()
