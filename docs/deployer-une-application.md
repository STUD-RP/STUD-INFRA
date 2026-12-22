# Déployer une application STUD'RP

Chaque équipe publie les images Docker de son application. L'équipe infra (équipe 7) les fait tourner sur le serveur `vm-erp` et les expose en HTTPS. Pour mettre en ligne une nouvelle version, il suffit de publier une image avec le tag `latest`. Le serveur la récupère dans les 5 minutes.

> État : le serveur, le tunnel HTTPS, le workflow commun, PostgreSQL et la mise à jour automatique (avec retour arrière) sont en service. Les adresses publiques seront actives dès que les routes du tunnel seront configurées.

## Vue d'ensemble

```text
Votre dépôt ── push ──▶ GitHub Actions ──▶ ghcr.io/stud-rp/<image>:latest
                                                   │  le serveur vérifie toutes les 5 min
                                                   ▼
Navigateur ──▶ Cloudflare (HTTPS) ──▶ tunnel ──▶ vm-erp
                                                   ├─ frontend de chaque application
                                                   ├─ gateway (équipe 6) ──▶ API de chaque service
                                                   └─ PostgreSQL (une base par application)
```

Le serveur n'est pas joignable depuis internet : rien n'y entre, c'est lui qui va chercher les images. Aucune équipe n'a besoin d'accès au serveur.

## Adresses publiques

| Application | Frontend | API |
|---|---|---|
| STUD (étudiants) | https://stud-student.tompr.fr | via la gateway |
| ASSO RMS (caisse) | https://stud-assorms.tompr.fr | via la gateway |
| ASSO BACK | https://stud-assoback.tompr.fr | via la gateway |
| STUD'RP MONEY | https://stud-money.tompr.fr | via la gateway |
| STUD'RP ADMIN | https://stud-admin.tompr.fr | via la gateway |
| Gateway (équipe 6) | — | à créer : `https://stud-api.tompr.fr` |

Seuls les frontends et la gateway sont publics. Les API des services ne sont joignables que par la gateway, sur le réseau interne du serveur. C'est ce que prévoient les contrats de [api-gateway](https://github.com/STUD-RP/api-gateway) (`https://api.<domaine>/api/<service>`).

## Ce que votre dépôt doit fournir

1. **Une image Docker par composant déployé** (frontend, API), publiée sur `ghcr.io/stud-rp/<application>-<composant>`, par exemple `ghcr.io/stud-rp/admin-web` et `ghcr.io/stud-rp/admin-api`. L'image doit être **publique** : le serveur la télécharge sans identifiants.
2. **Aucun secret dans le dépôt ni dans l'image.** Toute la configuration passe par des variables d'environnement lues au démarrage.
3. **Un `.env.example` complet** : chaque variable avec une valeur d'exemple et un commentaire. C'est la liste que l'infra remplit pour la production.
4. **Écouter sur `0.0.0.0`**, sur le port donné par la variable `PORT`. Sur le serveur, vos conteneurs s'appellent `<application>-<composant>` (ex. `admin-api`) : c'est ce nom que la gateway utilise pour vous joindre.
5. **Une route de santé** qui répond `200` quand l'application est prête :
    - pour une API, `GET /health` → `{"status": "UP"}`, comme le demandent les contrats ;
    - pour un frontend, une URL qui répond `200` (indiquez laquelle).
6. **Les migrations de base lancées automatiquement au démarrage** du conteneur, et rejouables sans effet de bord. Personne n'ira les lancer à la main sur le serveur.
7. **Les logs sur la sortie standard** (stdout/stderr), pas dans des fichiers.
8. **Pas de base de données dans votre déploiement.** L'infra fournit PostgreSQL 18, avec une base et un utilisateur par application. Votre API reçoit `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_NAME`, `DATABASE_USER`, `DATABASE_PASSWORD` et `DATABASE_URL`. Les sauvegardes sont gérées par l'infra.
    Chaque conteneur reçoit aussi `PORT` et `TZ=Europe/Paris`. Un service annexe sans état (Redis…) peut tourner à côté de votre application : indiquez-le dans l'issue.

    **Envoi d'e-mails** : n'embarquez pas d'identifiants SMTP. L'infra fournit un relais commun. Sur demande (dans l'issue), votre service reçoit `SMTP_HOST`, `SMTP_PORT` (587) et `SMTP_FROM` (`noreply-<application>@tompr.fr`, modifiable). Connexion **sans authentification et sans TLS** : c'est un réseau interne au serveur, le relais chiffre ensuite vers Brevo. L'expéditeur doit être une adresse `@tompr.fr`. Avec Nodemailer : `nodemailer.createTransport({ host: process.env.SMTP_HOST, port: Number(process.env.SMTP_PORT), secure: false })`. Le quota gratuit, environ 300 e-mails par jour, est partagé entre toutes les applications : pas d'envoi en masse.
9. **Frontend : l'URL publique de la gateway** (`https://stud-api.tompr.fr`) doit être configurable. Avec Vite, les variables `VITE_*` sont figées à la construction de l'image : passez-les en `build-args` dans le workflow (voir plus bas).
10. **Rester léger** : le serveur a 3,3 Go de RAM pour toutes les applications. Visez moins de 256 Mo par conteneur, et un utilisateur non-root dans l'image.

## Publier une image : le workflow commun

L'équipe infra fournit un workflow réutilisable dans STUD-INFRA. Il construit l'image et la publie avec deux tags :

| Tag | Rôle |
|---|---|
| `sha-<commit>` | une image par commit, jamais modifiée : sert au retour arrière |
| `latest` | la version en production : le serveur suit ce tag |

Exemple de `.github/workflows/publish.yml` dans votre dépôt :

```yaml
name: publish
on:
  push:
    branches: [main]

jobs:
  web:
    uses: STUD-RP/STUD-INFRA/.github/workflows/docker-publish.yml@main
    permissions:
      contents: read
      packages: write
    with:
      image: admin-web                     # → ghcr.io/stud-rp/admin-web
      dockerfile: apps/web/Dockerfile
      build-args: |
        VITE_API_URL=https://stud-api.tompr.fr
  api:
    uses: STUD-RP/STUD-INFRA/.github/workflows/docker-publish.yml@main
    permissions:
      contents: read
      packages: write
    with:
      image: admin-api
      dockerfile: apps/api/Dockerfile
```

Vous gardez vos propres workflows de tests. Si vous préférez publier `latest` seulement sur un tag de version plutôt qu'à chaque merge sur `main`, changez simplement le déclencheur.

## Première mise en ligne

1. Ouvrez une issue dans [STUD-INFRA](https://github.com/STUD-RP/STUD-INFRA/issues) avec :
    - les images à déployer, et le port interne de chacune ;
    - la route de santé de chaque image ;
    - le lien vers votre `.env.example` ;
    - les besoins en plus de PostgreSQL (Redis, envoi d'e-mails…).
2. Envoyez les secrets que vous seuls connaissez (clés d'API externes, par exemple SumUp) **en privé** à l'équipe infra, jamais dans l'issue. Les autres secrets (mots de passe de base, clés internes) sont générés par l'infra.
3. L'infra crée la base, range les secrets dans son coffre chiffré (Ansible Vault), écrit la configuration de production et branche l'adresse publique.
4. On vérifie ensemble que l'application répond sur son adresse.

## Mettre à jour, revenir en arrière

- **Mettre à jour** : publiez une image `latest`. Dans les 5 minutes, le serveur la télécharge, redémarre l'application et attend que la route de santé réponde.
- **Si la nouvelle version ne démarre pas**, le serveur revient seul à la version précédente.
- **Revenir à une version précise** : demandez à l'infra de fixer votre application sur un tag `sha-<commit>`.
- **Logs et état** : pour l'instant, demandez à l'équipe infra. Un accès en lecture pour les équipes est prévu avec la supervision.

## Répartition des rôles

| Équipe applicative | Équipe infra |
|---|---|
| Dockerfile, image, tests | Serveur, Docker, réseau |
| Route de santé, migrations au démarrage | Configuration de production (compose), ports |
| `.env.example` à jour | Secrets de production, base de données, sauvegardes |
| Publication du tag `latest` | HTTPS, adresses publiques, mise à jour automatique |
