<!-- Déploiement d'une application : guide docs/deployer-une-application.md, modèle apps/_modele.yml -->

## Application

- [ ] Fichier `apps/<application>.yml`, avec le nom de la table « Noms et adresses » du guide
- [ ] Images publiées par le workflow commun (`ghcr.io/stud-rp/…`) : la CI vérifie qu'elles sont publiques
- [ ] Aucune valeur secrète dans le fichier (ce dépôt est public) : secrets internes dans `secrets:`, clés externes envoyées en privé à l'infra
- [ ] Route de santé et migrations au démarrage en place

Clés externes envoyées en privé (noms seulement, jamais les valeurs) :

Besoins en plus (autre que la base, Redis et les e-mails, déjà fournis) :
