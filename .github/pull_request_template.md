<!-- Déploiement d'une application : guide docs/deployer-une-application.md, modèle apps/_modele.yml -->

## Application

- [ ] Fichier `apps/<application>.yml`, avec le nom de la table « Noms et adresses » du guide
- [ ] Images publiées par le workflow commun (`ghcr.io/stud-rp/…`) : la CI vérifie qu'elles sont publiques
- [ ] Aucun secret dans le fichier (ce dépôt est public) ; secrets externes envoyés en privé à l'équipe infra
- [ ] Route de santé et migrations au démarrage en place

Variables secrètes (noms seulement, jamais les valeurs) :

Besoins en plus (Redis, autre) :
