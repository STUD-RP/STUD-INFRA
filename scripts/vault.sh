#!/bin/sh
# Chiffre ou déchiffre les secrets.yml de l'inventaire avec Ansible Vault.
# Lancé dans le conteneur Ansible par le Makefile (make encrypt / make decrypt).
#
# Usage : sh scripts/vault.sh encrypt|decrypt [hostname]
#   sans hostname : tous les inventory/host_vars/*/secrets.yml
#   un fichier déjà dans l'état voulu est ignoré (pas d'erreur, pas de double chiffrement)
set -eu

action="${1:-}"
host="${2:-}"

case "$action" in
  encrypt|decrypt) ;;
  *) echo "Usage : $0 encrypt|decrypt [hostname]" >&2; exit 2 ;;
esac

if [ -n "$host" ]; then
  files="inventory/host_vars/$host/secrets.yml"
else
  files=$(find inventory/host_vars -name secrets.yml 2>/dev/null | sort || true)
fi

is_encrypted() {
  head -n 1 "$1" | grep -q '^\$ANSIBLE_VAULT'
}

if [ -z "$files" ]; then
  echo "Aucun secrets.yml dans inventory/host_vars/"
  exit 0
fi

for f in $files; do
  if [ ! -f "$f" ]; then
    echo "Introuvable : $f" >&2
    exit 1
  fi
  if [ "$action" = encrypt ]; then
    if is_encrypted "$f"; then echo "Déjà chiffré : $f"; else ansible-vault encrypt "$f"; fi
  else
    if is_encrypted "$f"; then ansible-vault decrypt "$f"; else echo "Déjà en clair : $f"; fi
  fi
done
