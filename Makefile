.PHONY: help init start shell encrypt decrypt edit check-vault-file

.DEFAULT_GOAL := help

VAULT_PASS_FILE := $(HOME)/.vault_pass_studrp
COMPOSE_RUN := docker compose run --rm ansible

# host=<hostname> (ou HOST=) : ne traiter qu'un seul serveur
HOST := $(or $(HOST),$(host))

help:
	@echo "Usage : make <commande> [host=<hostname>]"
	@echo ""
	@echo "Initialisation"
	@echo "  init       À faire une fois par poste : .env (UID), hook git, fichier du mot de passe vault"
	@echo "  start      Build l'image Ansible et ouvre un shell dans le conteneur"
	@echo "  shell      Ouvre un shell dans le conteneur (image déjà buildée)"
	@echo ""
	@echo "Secrets (Ansible Vault)"
	@echo "  encrypt    Chiffre les inventory/host_vars/*/secrets.yml en clair  [host=<hostname>]"
	@echo "  decrypt    Déchiffre les secrets.yml                               [host=<hostname>]"
	@echo "  edit       Édite un secrets.yml chiffré sans le laisser en clair   host=<hostname>"

# .env : UID de l'hôte, pour que les fichiers créés dans le conteneur appartiennent à l'utilisateur,
#        et chemin du dossier personnel (monté dans le conteneur, voir docker-compose.yml).
# Hook git : refuse de commiter un secrets.yml en clair.
# Fichier du mot de passe vault : créé vide s'il manque, sinon Docker créerait un dossier à sa place.
init:
	@printf 'DOCKER_UID=%s\nHOST_HOME=%s\n' "$$(id -u)" "$(HOME)" > .env
	@echo "✓ .env initialisé (DOCKER_UID=$$(id -u), HOST_HOME=$(HOME))"
	@git config core.hooksPath .githooks
	@echo "✓ hook git installé (.githooks/pre-commit)"
	@if [ -e "$(VAULT_PASS_FILE)" ]; then \
		echo "✓ $(VAULT_PASS_FILE) déjà présent"; \
	else \
		install -m 600 /dev/null "$(VAULT_PASS_FILE)"; \
		echo "✓ $(VAULT_PASS_FILE) créé vide : y coller le mot de passe vault de l'équipe"; \
	fi

start:
	docker compose build
	$(MAKE) shell

shell: check-vault-file
	$(COMPOSE_RUN) sh

encrypt decrypt: check-vault-file
	$(COMPOSE_RUN) sh scripts/vault.sh $@ $(HOST)

edit: check-vault-file
	@test -n "$(HOST)" || { echo "Usage : make edit host=<hostname>"; exit 1; }
	$(COMPOSE_RUN) ansible-vault edit inventory/host_vars/$(HOST)/secrets.yml

check-vault-file:
	@test -f "$(VAULT_PASS_FILE)" || { echo "$(VAULT_PASS_FILE) manquant : lancer 'make init'"; exit 1; }
