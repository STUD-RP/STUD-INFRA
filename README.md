# STUD-INFRA

Infrastructure du projet STUD'RP, maintenue par l'**équipe 7 (infrastructure, hébergement, sécurité)**.

Ansible installe et sécurise le serveur, puis déploie les applications des autres équipes à partir de leurs
images Docker. Le dépôt est construit étape par étape : on commence par le minimum qui fonctionne, puis on
ajoute ce qui est utile au projet (voir [Feuille de route](#feuille-de-route)).

**Équipes applicatives** : pour mettre votre application en ligne, lisez [Déployer une application](docs/deployer-une-application.md).

## Prérequis

- [Docker](https://docs.docker.com/get-docker/) avec Docker Compose : Ansible tourne dans un conteneur, rien
  d'autre à installer.
- Ta clé SSH dans `~/.ssh/`. Sa clé publique doit être déclarée dans l'inventaire pour accéder au serveur.
- Le mot de passe Ansible Vault de l'équipe (voir [Secrets](#secrets)).

## Installation (une fois par poste)

```bash
make init    # .env (UID, dossier personnel), hook git, crée ~/.vault_pass_studrp vide s'il manque
# coller le mot de passe vault de l'équipe dans ~/.vault_pass_studrp
make start   # build l'image et ouvre un shell avec Ansible
```

## Utilisation

Dans le shell du conteneur :

```bash
ansible all -m ping
ansible-playbook playbook/<playbook>.yml -e target=<hostname>
```

Les playbooks ciblent `-e target=<hostname>` (un serveur ou `all`). Sans ce paramètre ils ne ciblent aucun
serveur : on ne peut pas lancer un playbook sur tout l'inventaire par accident.

## Accès au serveur

- **Serveur** : la VM `vm-erp` (Ubuntu 26.04) fournie par Tom, joignable **uniquement à travers son VPN**
  (profil OpenVPN personnel, à demander à Tom ; ne jamais le commiter).
- **Compte Ansible** : `ansible`, connexion par clé SSH uniquement, sudo sans mot de passe. Les clés autorisées
  sont celles de `team_ssh_keys` dans `inventory/group_vars/all.yml`. Cette liste fait foi : une clé retirée
  de la liste est supprimée du serveur au passage suivant.
- **Ajouter ou retirer quelqu'un** : modifier `team_ssh_keys`, puis

  ```bash
  ansible-playbook playbook/access.yml -e target=vm-erp
  ```

- **Première installation** (le compte `ansible` n'existe pas encore) : passer par un compte existant qui a
  sudo ; son mot de passe sudo est demandé au lancement (`-K`) et n'est stocké nulle part.

  ```bash
  ansible-playbook playbook/access.yml -e target=vm-erp -e ansible_user=admin -K
  ```

## Secrets

Chaque serveur a deux fichiers dans `inventory/host_vars/<hostname>/` :

- `main.yml` : configuration non sensible, commitée en clair ;
- `secrets.yml` : mots de passe, tokens, clés, chiffré avec Ansible Vault (AES-256) et commité chiffré.

Le dépôt est **public** : un `secrets.yml` en clair poussé sur GitHub doit être considéré comme divulgué.

```bash
make encrypt                   # chiffre les secrets.yml encore en clair
make decrypt                   # déchiffre les secrets.yml
make encrypt host=<hostname>   # un seul serveur (idem pour decrypt)
make edit host=<hostname>      # édite un secrets.yml sans le laisser en clair sur le disque
```

Les secrets internes des applications (clé `secrets:` de `apps/<application>.yml`) et les mots de passe de
base et de Redis ne passent pas par le vault : le serveur les génère une fois et les garde, lisibles par root seulement,
dans `/etc/studrp/apps/<application>/` et `/etc/studrp/shared/` (secrets partagés, autorisés par
`app_shared_secrets` dans `host_vars`). Le vault ne sert qu'aux clés externes, ou à imposer une valeur.
Pour changer un secret généré, supprimez son fichier sur le serveur puis lancez `sudo studrp-deploy --force`.
Ces fichiers n'existent que sur le serveur : ils devront faire partie des sauvegardes, comme les volumes
`<application>-redis-data` (données Redis des applications qui ont `redis: true`).

Garde-fous :

- le hook `.githooks/pre-commit` (installé par `make init`) refuse un commit qui contient un `secrets.yml`
  non chiffré ;
- le mot de passe vault est dans `~/.vault_pass_studrp`, hors du dépôt. Il se partage entre membres de
  l'équipe par un gestionnaire de mots de passe, jamais par git ni par une messagerie.

## Clés d'hôte SSH

Ansible vérifie l'identité du serveur : à la première connexion, sa clé est enregistrée dans `known_hosts`
(à la racine du dépôt, à commiter pour que toute l'équipe ait la même). Ensuite, une clé différente est
refusée, ce qui protège contre une interception de la connexion. Si le serveur est réinstallé, retirer son
ancienne clé :

```bash
ssh-keygen -f known_hosts -R '[<hôte>]:<port>'
```

## Structure

```text
ansible.cfg              configuration Ansible (inventaire, vault, SSH)
Dockerfile               image Ansible
docker-compose.yml       montage du dépôt, des clés SSH et du mot de passe vault dans le conteneur
Makefile                 raccourcis : init, start, shell, encrypt, decrypt, edit
scripts/vault.sh         chiffrement / déchiffrement des secrets.yml
scripts/check_apps.py    vérification des fichiers apps/*.yml (lancée par la CI sur chaque PR)
apps/                    une application par fichier (apps/_modele.yml : modèle pour les équipes)
.githooks/pre-commit     refuse un secrets.yml non chiffré
known_hosts              clés d'hôte SSH des serveurs (voir ci-dessus)
inventory/hosts.yml      serveurs gérés
inventory/group_vars/    variables communes (compte Ansible, clés SSH de l'équipe)
playbook/                playbooks, tous lancés avec -e target=<hostname>
roles/                   rôles appelés par les playbooks
```

| Playbook | Rôle |
|---|---|
| `access.yml` | compte `ansible` et clés SSH de l'équipe |
| `general.yml` | réglages système de base (fuseau horaire Europe/Paris) |
| `fail2ban.yml` | fail2ban, prison SSH : ban de 1h après 8 échecs |
| `firewall.yml` | pare-feu nftables : SSH seulement depuis `firewall_ssh_sources`, conteneurs injoignables depuis le réseau |
| `ssh_hardening.yml` | SSH : clé uniquement (sauf comptes de `ssh_password_users`), pas de root, pas de X11 |
| `cloudflared.yml` | connecteur du tunnel Cloudflare (jeton dans le vault, routes réglées dans le tableau de bord Cloudflare) |
| `apps.yml` | services communs (PostgreSQL, relais SMTP vers Brevo), applications de `apps/*.yml` (avec leur Redis si `redis: true`), mise à jour automatique des images toutes les 5 min, Keycloak et son relais `/auth` provisoire (voir plus bas). **Appliqué automatiquement par le serveur à chaque commit sur `main`** |
| `deploy.yml` | déploiement continu (`studrp-deploy`) et alertes e-mail ; à lancer une fois, puis après une modification du rôle `deploy` ou du mot de passe vault |

## Déploiement continu

Le serveur applique lui-même `playbook/apps.yml` à chaque nouveau commit sur `main`. C'est le cas d'un merge
de PR `apps/<application>.yml`, d'une modification des rôles `postgres`, `smtp`, `auth_relay`, `app` et `keycloak`, ou d'un secret ajouté au vault.
Il n'est joignable ni depuis GitHub ni depuis internet, c'est donc lui qui interroge GitHub toutes les 5 minutes.
Le pare-feu, SSH, fail2ban et cloudflared restent appliqués à la main, depuis un poste sur le VPN.

```text
PR ── CI (check.yml) ── relecture ── merge ──▶ main ──▶ vm-erp : studrp-deploy (toutes les 5 min)
                                                         └─ ansible-playbook playbook/apps.yml -c local
```

- **Prérequis** (owner de l'organisation) : protéger `main` dans les réglages du dépôt, avec une PR et une
  relecture obligatoires et la vérification `check` exigée. Tout ce qui arrive sur `main` est appliqué en root sur le serveur.
- **Installation** : `ansible-playbook playbook/deploy.yml -e target=vm-erp`. Le playbook installe Ansible sur le
  serveur, copie le mot de passe vault dans `/etc/studrp/vault_pass` (lisible par root seulement) et
  clone le dépôt dans `/opt/studrp/infra`.
- **En cas d'échec** : alerte e-mail aux adresses `alert_emails` du vault. Le commit fautif n'est retenté
  qu'après une heure, ou dès qu'un commit correctif arrive. Les mises à jour d'images qui échouent
  (retour arrière) sont aussi alertées.

```bash
sudo journalctl -u studrp-deploy -e          # derniers déploiements
sudo studrp-deploy --force                   # appliquer main tout de suite
sudo systemctl stop studrp-deploy.timer      # suspendre (ex. avant de lancer apps.yml à la main)
sudo systemctl start studrp-deploy.timer     # reprendre
```

## Keycloak

Keycloak commun ([keycloak-auth](https://github.com/STUD-RP/keycloak-auth), realm `studrp`) : rôle `keycloak`, appliqué par
`apps.yml` quand `keycloak_image` est défini dans host_vars. La configuration reprend `compose.prod.yaml` de keycloak-auth.

- **Adresses** : `http://keycloak:8080/auth` sur le réseau `studrp`, pour les services et la gateway ;
  `https://stud-api.tompr.fr/auth` pour les navigateurs, relayé par la gateway (en attendant : relais provisoire,
  ci-dessous), qui bloque `/auth/admin`.
  Émetteur des jetons : `https://stud-api.tompr.fr/auth/realms/studrp`.
- **Base et secrets** : base `keycloak` dans le PostgreSQL commun. Les mots de passe de la base et du compte de démarrage
  sont dans `/etc/studrp/keycloak/`. Les secrets des clients `<service>-service` et `gateway` sont des secrets partagés
  (`/etc/studrp/shared/keycloak-*`), que les applications demandent dans `secrets:`. Tout est à sauvegarder.
- **Realm importé au premier démarrage seulement.** Ensuite, les URL des fronts, les secrets des clients et les rôles se
  changent dans Keycloak (`kcadm.sh` ou console, procédure dans `docs/architecture.md` de keycloak-auth), plus dans ce
  dépôt. Supprimer un fichier `/etc/studrp/shared/keycloak-*` ne change pas le secret connu de Keycloak.
- **Mise à jour** : changer `keycloak_image` (toujours une version figée) par une PR, après une sauvegarde de la base :
  Keycloak migre sa base au démarrage.

Console d'administration, depuis un poste sur le VPN, sur http://localhost:8090/auth/admin/ :

```bash
ssh -N -L 8090:127.0.0.1:8090 ansible@192.168.3.10  # tunnel vers la console (publiée sur 127.0.0.1 du serveur)
sudo cat /etc/studrp/keycloak/bootstrap-admin       # sur le serveur : mot de passe du compte bootstrap-admin
```

Au premier accès, dans le realm `master` : créer un compte administrateur nominatif (rôle `admin`, OTP), se reconnecter
avec, puis supprimer `bootstrap-admin`. Les comptes `STUDRP_ADMIN` se créent ensuite dans le realm `studrp`
(groupe `/staff`, voir keycloak-auth).

**Relais `/auth` provisoire** (rôle `auth_relay`, `auth_relay_enabled` dans host_vars) : la gateway de l'équipe 6 n'existe
pas encore. Un nginx occupe donc son port (`stud-api.tompr.fr`) et fait seulement la partie « Relais `/auth` » de
`keycloak-auth/docs/integration/gateway.md` :

- `/auth/*` relayé vers Keycloak, avec les en-têtes `X-Forwarded-*` du relais (ceux du visiteur sont écrasés) ;
- `/auth/admin` et le realm `master` en 404, variantes comprises (casse, `;`, encodage, `..`) ;
- routes de connexion (`login-actions`, `token`) limitées à 10 requêtes par minute et par IP (adresse du visiteur
  donnée par Cloudflare) ;
- tout le reste en 503 « Gateway pas encore déployée ».

À retirer dans la PR qui ajoute `apps/gateway.yml` : `auth_relay_enabled: false` (même port ; la CI refuse sinon).
Le serveur arrête alors le relais avant de démarrer la gateway.

## Pare-feu

Règles nftables dans une table dédiée, `inet studrp` (fichier `/etc/studrp-firewall.nft`, service
`studrp-firewall`), à côté des tables de Docker et de fail2ban qui ne sont pas touchées :

- **entrant** : SSH seulement depuis `firewall_ssh_sources` (VPN et réseau local), ping ; tout le reste refusé ;
- **vers les conteneurs** : aucune connexion depuis le réseau, même pour un port publié sur toutes les
  interfaces par erreur. Les applications sont publiées sur `127.0.0.1` et exposées par le tunnel Cloudflare,
  qui sort vers Cloudflare : aucun port à ouvrir ;
- **sortant** : libre (mises à jour, images, Cloudflare, relais SMTP).

Le playbook refuse de s'appliquer si l'adresse d'où Ansible se connecte ne serait plus autorisée, et coupe
le pare-feu tout seul au bout de 3 minutes si une nouvelle connexion SSH ne passe pas après le chargement.

```bash
sudo nft list table inet studrp            # règles et compteurs de refus
sudo journalctl -k -g studrp-pare-feu      # échantillon des connexions refusées
```

Ne pas activer `ufw` ni `nftables.service` sur ce serveur : `ufw` ajouterait un second pare-feu sans règle
SSH, et l'arrêt de `nftables.service` vide toutes les règles, y compris celles de Docker.

## Feuille de route

| Étape | Contenu | État |
|---|---|---|
| 0. Socle du dépôt | Ansible en conteneur, vault, hook, inventaire vide | fait |
| 1. Serveur durci | compte Ansible et clés SSH, durcissement SSH, fuseau horaire, fail2ban | fait |
| 2. Docker et HTTPS | Docker, Cloudflare Tunnel (HTTPS sans ouvrir de port), pare-feu | fait |
| 3. Première application en ligne | rôles `postgres`, `smtp` et `app` (compose + secrets + base + route du tunnel) | fait (application de test `calculator`) |
| 4. CI/CD | workflow commun `docker-publish.yml`, mise à jour automatique des images, déclaration par PR vérifiée (`check.yml`), déploiement automatique au merge (`studrp-deploy`) | en cours (images et PR faites ; déploiement au merge écrit) |
| 5. Sauvegardes | dump des bases, sauvegarde chiffrée hors serveur, test de restauration | à faire |
| 6. Supervision | métriques, logs, sondes `/health` des applications, alertes | à faire |
