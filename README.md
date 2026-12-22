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
| `apps.yml` | services communs (PostgreSQL, relais SMTP vers Brevo), applications des équipes (`apps` dans `host_vars`), mise à jour automatique toutes les 5 min |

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
| 3. Première application en ligne | rôles `postgres` et `app` (compose + secrets + base + route du tunnel) | en cours (PostgreSQL et rôle `app` en service, testés ; aucune application déployée) |
| 4. CI/CD | workflow commun `docker-publish.yml` (build et push sur GHCR), mise à jour automatique sur le serveur | en cours (mise à jour et retour arrière testés sur le serveur ; workflow à essayer par une équipe) |
| 5. Sauvegardes | dump des bases, sauvegarde chiffrée hors serveur, test de restauration | à faire |
| 6. Supervision | métriques, logs, sondes `/health` des applications, alertes | à faire |
