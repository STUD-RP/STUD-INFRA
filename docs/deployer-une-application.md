# Déployer une application STUD'RP

Chaque équipe publie les images Docker de son application et déclare son déploiement dans un petit fichier. Le serveur `vm-erp` fait le reste tout seul : base de données, démarrage, contrôle de santé, HTTPS, puis mises à jour et retour arrière automatiques. Aucune équipe n'a besoin d'accès au serveur.

## En bref

1. **Publier l'image** de chaque composant avec le [workflow commun](#1-publier-limage--le-workflow-commun). C'est 10 lignes à copier une fois dans votre dépôt.
2. **Ouvrir une pull request dans STUD-INFRA** qui ajoute `apps/<application>.yml`, en partant du modèle [`apps/_modele.yml`](../apps/_modele.yml). La CI vérifie le fichier et vos images, et signale les erreurs directement sur la PR.
3. **L'infra relit et merge.** Le serveur déploie dans les 5 minutes environ. Votre application répond alors sur `https://stud-<application>.tompr.fr`.

Ensuite, il n'y a plus rien à faire : chaque nouvelle image `latest` est mise en ligne en 5 minutes environ, avec retour à la version précédente si elle ne démarre pas.

## Vue d'ensemble

```text
Votre dépôt ── push ──▶ GitHub Actions ──▶ ghcr.io/stud-rp/<image>:latest ◀──┐
                                                                           │ toutes les 5 min :
STUD-INFRA ── PR apps/<app>.yml ── CI ── merge ──▶ main ◀──────────────────┤ nouvelles images,
                                                                           │ nouveaux commits
Navigateur ──▶ Cloudflare (HTTPS) ──▶ tunnel ──▶ vm-erp ───────────────────┘
                                                   ├─ frontend de chaque application
                                                   ├─ gateway (équipe 6) ──▶ API de chaque service
                                                   ├─ Keycloak (comptes, jetons), relayé par la gateway sous /auth
                                                   └─ PostgreSQL (une base par application), relais SMTP
```

Le serveur n'est pas joignable depuis internet : rien n'y entre. C'est lui qui va chercher les images sur ghcr.io et la configuration sur la branche `main` de STUD-INFRA.

## Noms et adresses

Le nom du fichier est imposé : il donne l'adresse publique et le nom des conteneurs.

| Application | Fichier | Adresse publique (frontend) |
|---|---|---|
| STUD (étudiants) | `apps/student.yml` | https://stud-student.tompr.fr |
| ASSO RMS (caisse) | `apps/assorms.yml` | https://stud-assorms.tompr.fr |
| ASSO BACK | `apps/assoback.yml` | https://stud-assoback.tompr.fr |
| STUD'RP MONEY | `apps/money.yml` | https://stud-money.tompr.fr |
| STUD'RP ADMIN | `apps/admin.yml` | https://stud-admin.tompr.fr |
| Gateway (équipe 6) | `apps/gateway.yml` | https://stud-api.tompr.fr (pour l'instant : relais `/auth` provisoire de l'infra) |

Seul le service marqué `public: true` (le frontend, ou la gateway) est exposé sur internet. Les API ne sont joignables que par la gateway, sur le réseau interne du serveur, sous le nom `<application>-<service>` (ex. `http://admin-api:4500`). C'est ce que prévoient les contrats de [api-gateway](https://github.com/STUD-RP/api-gateway) (`https://api.<domaine>/api/<service>`).

**Keycloak** (realm `studrp`) est hébergé par l'infra : rien à déclarer. Votre API l'appelle en interne sur `http://keycloak:8080/auth` (jetons de service, Admin API) ; les navigateurs passent par `https://stud-api.tompr.fr/auth`. L'émetteur (`iss`) des jetons est `https://stud-api.tompr.fr/auth/realms/studrp`. Le secret de votre client `<service>-service` est le secret partagé `keycloak-<application>` (voir [Secrets](#secrets)).

## Ce que votre dépôt doit fournir

1. **Une image Docker par composant déployé** (frontend, API), publiée sous `ghcr.io/stud-rp/`, de préférence `ghcr.io/stud-rp/<application>-<composant>` (ex. `admin-web`, `admin-api`). L'image doit être **publique**. C'est le cas par défaut quand elle est publiée depuis un dépôt public de l'organisation, et la CI le vérifie.
2. **Aucun secret dans le dépôt ni dans l'image.** Toute la configuration passe par des variables d'environnement lues au démarrage.
3. **Écouter sur `0.0.0.0`**, sur le port donné par la variable `PORT`.
4. **Une route de santé** qui répond `200` quand le service est prêt. Pour une API, c'est `GET /health` → `{"status": "UP"}`, comme le demandent les contrats.
5. **Les migrations de base lancées automatiquement au démarrage** du conteneur, et rejouables sans effet de bord. Personne ne les lancera à la main sur le serveur.
6. **Les logs sur la sortie standard** (stdout/stderr), pas dans des fichiers.
7. **Pas de base de données dans votre déploiement.** Avec `database: true`, le serveur crée une base PostgreSQL 18 et son utilisateur, mot de passe compris. Votre service reçoit `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_NAME`, `DATABASE_USER`, `DATABASE_PASSWORD` et `DATABASE_URL`. Les sauvegardes sont à la charge de l'infra (copie hors serveur en cours de mise en place).
8. **Pas d'identifiants SMTP.** Avec `smtp: true`, votre service reçoit `SMTP_HOST`, `SMTP_PORT` (587) et `SMTP_FROM` (`noreply-<application>@tompr.fr`, modifiable dans `env`). La connexion se fait sans authentification ni TLS : c'est un réseau interne au serveur, et le relais chiffre ensuite vers Brevo. L'expéditeur doit être une adresse `@tompr.fr`, et votre code doit accepter un serveur SMTP sans identifiants (utilisateur et mot de passe vides). Avec Nodemailer : `nodemailer.createTransport({ host: process.env.SMTP_HOST, port: Number(process.env.SMTP_PORT), secure: false })`. Le quota gratuit, environ 300 e-mails par jour, est partagé entre toutes les applications : pas d'envoi en masse.
9. **Pas de Redis dans votre déploiement.** Avec `redis: true`, le serveur démarre un Redis 8 propre à votre application, mot de passe compris. Votre service reçoit `REDIS_HOST`, `REDIS_PORT` (6379), `REDIS_PASSWORD` et `REDIS_URL` (`redis://default:<mot de passe>@<application>-redis:6379/0`). Avec ioredis : `new Redis({ host: process.env.REDIS_HOST, port: Number(process.env.REDIS_PORT), password: process.env.REDIS_PASSWORD })`, ou `new Redis(process.env.REDIS_URL)`.
   - Il n'est joignable que par les services de votre application qui ont `redis: true`, et il est inaccessible aux autres applications.
   - Les données sont gardées entre les redémarrages et les mises à jour (journal AOF), donc il convient aux files de tâches et aux sessions.
   - 48 Mo au plus, sans éviction : quand c'est plein, une écriture échoue au lieu d'effacer des clés. Ce n'est pas un gros cache : mettez des durées d'expiration (TTL) à vos clés temporaires.
10. **Frontend : l'URL publique de la gateway** (`https://stud-api.tompr.fr`) doit être configurable. Avec Vite, les variables `VITE_*` sont figées à la construction de l'image : passez-les en `build-args` dans le workflow (voir ci-dessous).
11. **Derrière Cloudflare** : HTTP simple sur `PORT`, le HTTPS est assuré par Cloudflare (les requêtes arrivent avec `X-Forwarded-Proto: https`). L'IP du client est dans l'en-tête `CF-Connecting-IP` : ne faites pas confiance au premier `X-Forwarded-For`, que le client peut écrire lui-même. Une réponse doit arriver en moins de 100 s, et un corps de requête est limité à 100 Mo.
12. **Rester léger** : le serveur a 3,3 Go de RAM pour toutes les applications. Visez moins de 256 Mo par conteneur, et un utilisateur non-root dans l'image.

Chaque conteneur reçoit aussi `TZ=Europe/Paris`.

**Vos variables ont d'autres noms** (`EMAIL_HOST`, `API_INTERNAL_URL`…) ? Donnez leurs valeurs dans `env`, par exemple `EMAIL_HOST: studrp-smtp`, `EMAIL_PORT: "587"`, `API_INTERNAL_URL: http://admin-api:4500`. Les valeurs sont recopiées telles quelles : `${SMTP_HOST}` n'est pas remplacé. Un autre service de votre application se joint par `http://<application>-<service>:<port>`.

## 1. Publier l'image : le workflow commun

Le workflow réutilisable de STUD-INFRA construit l'image et la publie avec deux tags :

| Tag | Rôle |
|---|---|
| `sha-<commit>` | une image par commit, jamais modifiée : permet de figer une version |
| `latest` | la version en production : le serveur suit ce tag |

`.github/workflows/publish.yml` dans votre dépôt :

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

**Vous avez déjà votre propre pipeline de publication ?** Gardez-le, à deux conditions : l'image est sous `ghcr.io/stud-rp/` et publique, et le tag suivi par le serveur (`latest` par défaut, ou celui de `tag:`) est déplacé à chaque version à mettre en ligne. La première publication doit avoir eu lieu avant la PR : la CI refuse une image qui n'existe pas encore.

Vous gardez vos propres workflows de tests. Pour publier `latest` seulement sur un tag de version plutôt qu'à chaque merge sur `main`, changez le déclencheur. Exemple complet et minimal : [STUD-RP/Test_deploy](https://github.com/STUD-RP/Test_deploy).

## 2. Déclarer l'application : une pull request dans STUD-INFRA

Copiez [`apps/_modele.yml`](../apps/_modele.yml) en `apps/<application>.yml`, avec le nom de la table plus haut, et adaptez-le. Exemple réel, [`apps/calculator.yml`](../apps/calculator.yml) :

```yaml
services:
  web:
    image: ghcr.io/stud-rp/calculator-web
    port: 8080
    public: true
    health: /health
```

| Clé (par service) | Obligatoire | Rôle |
|---|---|---|
| `image` | oui | `ghcr.io/stud-rp/…`, sans tag |
| `port` | oui | port d'écoute dans le conteneur, aussi fourni dans `PORT` |
| `public` | non | `true` pour le service exposé sur `https://stud-<application>.tompr.fr`, un seul par application |
| `health` | conseillé | route contrôlée après chaque déploiement et chaque mise à jour |
| `database` | non | `true` : base PostgreSQL et variables `DATABASE_*` |
| `smtp` | non | `true` : relais d'e-mails et variables `SMTP_*` |
| `redis` | non | `true` : Redis propre à l'application et variables `REDIS_*` |
| `env` | non | variables **non secrètes** : ce dépôt est public |
| `secrets` | non | noms des variables secrètes, valeurs générées sur le serveur (voir [Secrets](#secrets)) |
| `tag` | non | défaut `latest` ; `sha-<commit>` pour figer une version |
| `mem_limit` | non | défaut `256m`, au plus `512m` |
| `command` | non | remplace la commande de l'image, ex. `["bun", "run", "start"]` |
| `volumes` | non | fichiers à garder entre les versions, ex. `["uploads:/app/uploads"]` |

Ouvrez ensuite la pull request, depuis une branche ou un fork. La CI vérifie en une minute environ :
- le nom du fichier et les clés ;
- les variables : aucune qui ressemble à un secret dans `env`, aucune déjà fournie par le serveur ;
- les secrets : noms valides, et secrets partagés autorisés pour votre application ;
- les volumes : jamais un dossier du serveur ;
- les images : elles doivent exister et être publiques sur ghcr.io.

Chaque erreur s'affiche sur la ligne concernée de la PR. Vous pouvez aussi lancer la vérification en local : `python3 scripts/check_apps.py`.

### Secrets

Aucune valeur secrète dans la PR ni dans `env` : ce dépôt est public. Il y a trois cas.

**1. Secret interne à votre application** (signature de session, clé partagée entre votre frontend et votre API…) : donnez seulement son **nom** dans `secrets`. Le serveur génère la valeur une fois (48 lettres et chiffres), la garde, et l'injecte comme variable d'environnement. Deux services de la même application qui demandent le même nom reçoivent la même valeur :

```yaml
services:
  web:
    secrets: [API_KEY]            # même valeur que l'API_KEY de l'api
  api:
    secrets: [AUTH_SECRET, API_KEY]
```

**2. Secret partagé avec une autre application** (gateway ↔ services) : `NOM_DE_VOTRE_VARIABLE: <identifiant>`. La valeur est la même partout où l'identifiant est demandé, et seules les applications autorisées peuvent le demander. La CI refuse les autres.

| Identifiant | Rôle | Applications autorisées |
|---|---|---|
| `gateway` | en-tête `X-Gateway-Secret` : prouve à un service que la requête vient de la gateway | gateway et toutes les applications |
| `webhook-<application>` | signature des webhooks envoyés par la gateway à `<application>` | gateway et `<application>` |
| `keycloak-<application>` | secret du client Keycloak `<service>-service` de l'application (jeton de service) | Keycloak et `<application>` |
| `keycloak-gateway` | secret du client Keycloak `gateway` | Keycloak et gateway |

```yaml
  api:
    secrets:
      - GATEWAY_SECRET: gateway          # le nom de gauche est celui que lit votre code
      - WEBHOOK_SECRET: webhook-admin
```

Côté gateway : `ADMIN_WEBHOOK_SECRET: webhook-admin`, `MONEY_WEBHOOK_SECRET: webhook-money`, etc. Pour un autre secret partagé, demandez à l'infra.

**3. Clé d'un service externe** (SumUp…) : elle ne peut pas être générée. Envoyez-la **en privé** à un membre de l'infra (message direct, lien à usage unique), jamais dans GitHub ni dans un canal partagé, et donnez son nom dans la PR. L'infra la range dans son coffre chiffré (Ansible Vault) avant le merge. Même chose si un secret doit avoir un format précis (clé hexadécimale, base64…) : la valeur du coffre remplace alors la valeur générée.

Les mots de passe de base sont aussi générés par le serveur : rien à fournir.

**Besoin en plus** (autre que la base, Redis et les e-mails, déjà fournis) : décrivez-le dans la PR, l'infra s'en occupe.

## 3. Après le merge

Dans les 5 minutes environ, le serveur :
1. récupère `main` ;
2. crée la base si besoin ;
3. écrit la configuration de production ;
4. démarre l'application ;
5. contrôle les routes de santé.

Ouvrez ensuite `https://stud-<application>.tompr.fr`. Si le déploiement échoue, l'équipe infra reçoit une alerte par e-mail avec l'erreur et revient vers vous.

## Mettre à jour, modifier, arrêter

- **Nouvelle version** : publiez une image `latest`. Dans les 5 minutes, le serveur la télécharge, redémarre l'application et attend que la route de santé réponde.
- **Si la nouvelle version ne démarre pas**, le serveur revient seul à la version précédente, et l'infra est alertée.
- **Changer la configuration** (variable, mémoire, nouveau service) : une PR qui modifie votre fichier `apps/<application>.yml`.
- **Figer une version** : `tag: sha-<commit>` dans le fichier, par PR. Remettez `latest` pour reprendre le suivi automatique.
- **Arrêter l'application** : ajoutez `state: absent` en tête du fichier. La base et les volumes sont gardés.
- **Logs et état** : pour l'instant, demandez à l'équipe infra. Un accès en lecture pour les équipes est prévu avec la supervision.

## Répartition des rôles

| Équipe applicative | Équipe infra |
|---|---|
| Dockerfile, image, tests | Serveur, Docker, réseau, HTTPS |
| Route de santé, migrations au démarrage | Relecture et merge des PR `apps/` |
| Fichier `apps/<application>.yml`, noms des secrets | Clés externes (vault), sauvegardes |
| Publication du tag `latest` | Déploiement et mise à jour automatiques, alertes |
