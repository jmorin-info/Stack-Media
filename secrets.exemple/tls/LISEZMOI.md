# secrets/tls/

Attendus par le conteneur `demandes` (HTTPS de la page « Mes demandes », nécessaire au micro et au service worker) :

- `ca.crt` : certificat d'une autorité locale à installer sur les téléphones ;
- `demandes.crt`, `demandes.key` : certificat du serveur, émis par cette autorité pour l'adresse IP du serveur.

La clé de l'autorité (`ca.key`) reste dans ce dossier et n'est jamais montée dans un conteneur. `scripts/tls-maison.sh` renouvelle le certificat du serveur avec une autorité existante ; la création initiale de l'autorité se fait à la main (`openssl`).
