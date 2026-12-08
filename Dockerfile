# Ansible dans un conteneur : toute l'équipe utilise la même version, sans rien installer sur son poste.
FROM python:3.12-alpine

# UID de l'utilisateur hôte (généré par `make init` dans .env) : les fichiers créés
# depuis le conteneur appartiennent à l'utilisateur hôte.
ARG DOCKER_UID=1000

RUN apk add --no-cache gcc musl-dev libffi-dev openssh-client \
    && pip install --no-cache-dir ansible~=13.0 passlib \
    && apk del gcc musl-dev libffi-dev \
    && adduser -D -u ${DOCKER_UID} -h /home/ansible ansible

USER ansible
WORKDIR /ansible
