#!/usr/bin/env python3
"""Vérifie les fichiers apps/*.yml (une application par fichier) avant leur déploiement.

Lancé par la CI sur chaque pull request (.github/workflows/check-apps.yml), et en local :
    python3 scripts/check_apps.py            # avec la vérification des images sur ghcr.io
    python3 scripts/check_apps.py --offline  # sans réseau

Les règles sont celles du rôle app (roles/app) ; ce script les vérifie plus tôt, avec des messages
lisibles par les équipes. Les fichiers commençant par « _ » (modèle) sont ignorés.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
APPS_DIR = ROOT / "apps"
HOST_VARS = ROOT / "inventory" / "host_vars" / "vm-erp" / "main.yml"

NAME = re.compile(r"^[a-z][a-z0-9-]*$")
TAG = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MEM = re.compile(r"^([0-9]+)([mg])$")
VOLUME = re.compile(r"^([a-z][a-z0-9-]*):(/[^:]*)(:ro)?$")
IMAGE_PREFIX = "ghcr.io/stud-rp/"
RESERVED_APPS = {"studrp", "postgres", "smtp"}
APP_KEYS = {"state", "services"}
SERVICE_KEYS = {"image", "tag", "port", "public", "health", "env", "database", "smtp", "mem_limit", "command", "volumes"}
# Variables fournies par le serveur : une équipe ne peut pas les redéfinir (SMTP_FROM reste modifiable)
PROVIDED_ENV = re.compile(r"^(PORT|TZ|DATABASE_[A-Z_]+|SMTP_HOST|SMTP_PORT)$")
SECRET_LIKE = re.compile(r"(PASSWORD|PASSWD|SECRET|TOKEN|PRIVATE|API_?KEY|_KEY$)", re.I)
MAX_MEM_MB = 512

errors = []


def error(path, message):
    errors.append((path, message))


def ghcr_image_public(image, tag):
    """Renvoie None si l'image est téléchargeable sans identifiants, sinon un message d'erreur."""
    repo = image[len("ghcr.io/"):]
    try:
        with urllib.request.urlopen(f"https://ghcr.io/token?scope=repository:{repo}:pull", timeout=20) as r:
            token = json.load(r)["token"]
        req = urllib.request.Request(
            f"https://ghcr.io/v2/{repo}/manifests/{tag}",
            method="HEAD",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": ", ".join([
                    "application/vnd.oci.image.index.v1+json",
                    "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.docker.distribution.manifest.v2+json",
                ]),
            },
        )
        urllib.request.urlopen(req, timeout=20).close()
        return None
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            return (f"image {image}:{tag} introuvable ou privée sur ghcr.io : publiez-la avec le workflow "
                    "commun, puis vérifiez qu'elle est publique (paquet de l'organisation STUD-RP)")
        return f"ghcr.io a répondu {e.code} pour {image}:{tag}"
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        return f"impossible de vérifier {image}:{tag} sur ghcr.io ({e})"


def check_service(path, app, name, svc, public_ports, offline):
    where = f"service {name}"
    if not NAME.match(str(name)):
        error(path, f"{where} : nom en minuscules, chiffres et tirets (ex. web, api)")
    if not isinstance(svc, dict):
        error(path, f"{where} : doit contenir image, port…")
        return 0
    for key in sorted(set(svc) - SERVICE_KEYS):
        hint = " (remplacé par public: true)" if key == "publish" else ""
        error(path, f"{where} : clé inconnue « {key} »{hint}. Clés possibles : {', '.join(sorted(SERVICE_KEYS))}")

    image = svc.get("image")
    tag = str(svc.get("tag", "latest"))
    if not isinstance(image, str) or not image.startswith(IMAGE_PREFIX):
        error(path, f"{where} : image obligatoire, sous {IMAGE_PREFIX} (ex. {IMAGE_PREFIX}{app}-{name})")
    elif re.search(r"[:@]", image.split("/")[-1]) or image != image.lower():
        error(path, f"{where} : image sans tag ni majuscules ({image}) ; le tag se met dans « tag: »")
    elif not TAG.match(tag):
        error(path, f"{where} : tag invalide ({tag})")
    elif not offline:
        problem = ghcr_image_public(image, tag)
        if problem:
            error(path, f"{where} : {problem}")

    port = svc.get("port")
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        error(path, f"{where} : port obligatoire, nombre entre 1 et 65535 (port d'écoute dans le conteneur)")

    for flag in ("public", "database", "smtp"):
        if flag in svc and not isinstance(svc[flag], bool):
            error(path, f"{where} : {flag} vaut true ou false")
    is_public = svc.get("public") is True
    if is_public and app not in public_ports:
        error(path, f"{where} : public: true demande un port réservé, or « {app} » n'en a pas. "
                    f"Noms réservés : {', '.join(sorted(public_ports))} (renommez le fichier, ou demandez à l'infra)")

    health = svc.get("health")
    if health is not None and (not isinstance(health, str) or not health.startswith("/") or " " in health):
        error(path, f"{where} : health est un chemin qui commence par / (ex. /health)")

    env = svc.get("env", {})
    if not isinstance(env, dict):
        error(path, f"{where} : env est une liste de NOM: valeur")
        env = {}
    for key, value in env.items():
        if not ENV_NAME.match(str(key)):
            error(path, f"{where} : nom de variable invalide « {key} »")
        elif PROVIDED_ENV.match(str(key)):
            error(path, f"{where} : {key} est fourni par le serveur, ne le définissez pas")
        elif SECRET_LIKE.search(str(key)):
            error(path, f"{where} : {key} ressemble à un secret. Ce dépôt est public : envoyez la valeur "
                        "en privé à l'infra (elle ira dans le vault), et retirez-la du fichier")
        if isinstance(value, (dict, list)) or value is None:
            error(path, f"{where} : {key} doit avoir une valeur simple (texte ou nombre)")
        elif "'" in str(value) or "\n" in str(value):
            error(path, f"{where} : la valeur de {key} ne doit contenir ni apostrophe ni retour à la ligne")

    mem = svc.get("mem_limit")
    if mem is not None:
        m = MEM.match(str(mem).lower())
        size = (int(m.group(1)) * (1024 if m.group(2) == "g" else 1)) if m else None
        if size is None or size > MAX_MEM_MB:
            error(path, f"{where} : mem_limit en Mo, au plus {MAX_MEM_MB}m (ex. 384m)")

    command = svc.get("command")
    if command is not None and (not isinstance(command, list) or not all(isinstance(c, str) for c in command)):
        error(path, f'{where} : command est une liste de textes (ex. ["bun", "run", "start"])')

    volumes = svc.get("volumes", [])
    if not isinstance(volumes, list):
        error(path, f"{where} : volumes est une liste (ex. [\"uploads:/app/uploads\"])")
        volumes = []
    for volume in volumes:
        if not VOLUME.match(str(volume)):
            error(path, f"{where} : volume « {volume} » invalide : <nom>:/chemin/dans/le/conteneur "
                        "(volume nommé uniquement, jamais un dossier du serveur)")
    return 1 if is_public else 0


def check_app(path, public_ports, offline):
    app = path.stem
    if not NAME.match(app) or app in RESERVED_APPS:
        error(path, f"nom de fichier invalide : apps/<nom>.yml, nom en minuscules/chiffres/tirets, pas {sorted(RESERVED_APPS)}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        error(path, f"YAML invalide : {e}")
        return
    if not isinstance(data, dict):
        error(path, "le fichier doit contenir « services: »")
        return
    for key in sorted(set(data) - APP_KEYS):
        error(path, f"clé inconnue « {key} » en tête de fichier (possibles : services, state)")
    state = data.get("state", "present")
    if state not in ("present", "absent"):
        error(path, "state vaut present ou absent")
    if state == "absent":
        return
    services = data.get("services")
    if not isinstance(services, dict) or not services:
        error(path, "services : au moins un service (ex. web, api)")
        return
    public = sum(check_service(path, app, name, svc, public_ports, offline) for name, svc in services.items())
    if public > 1:
        error(path, "un seul service peut être public: true (le frontend)")


def main():
    offline = "--offline" in sys.argv[1:]
    host_vars = yaml.safe_load(HOST_VARS.read_text(encoding="utf-8")) or {}
    public_ports = host_vars.get("app_public_ports") or {}
    if "apps" in host_vars:
        error(HOST_VARS, "les applications se déclarent dans apps/<nom>.yml, pas dans « apps: » ici")
    ports = list(public_ports.values())
    if len(ports) != len(set(ports)):
        error(HOST_VARS, "app_public_ports : un même port est réservé à deux applications")

    files = sorted(p for p in APPS_DIR.glob("*.yml") if not p.name.startswith("_"))
    for extra in sorted(APPS_DIR.glob("*.yaml")):
        error(extra, "extension .yml attendue (le fichier .yaml serait ignoré)")
    for path in files:
        check_app(path, public_ports, offline)

    in_ci = os.environ.get("GITHUB_ACTIONS") == "true"
    for path, message in errors:
        rel = path.relative_to(ROOT)
        print(f"::error file={rel}::{message}" if in_ci else f"{rel} : {message}")
    if errors:
        print(f"\n{len(errors)} erreur(s) : corrigez puis poussez à nouveau.")
        return 1
    print(f"{len(files)} application(s) vérifiée(s) : OK" + (" (images non vérifiées : --offline)" if offline else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
