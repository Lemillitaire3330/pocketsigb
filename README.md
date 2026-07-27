# PocketSIGB

Système Intégré de Gestion de Bibliothèque, en Flask + SQLite, pensé pour tourner sous Termux (Android).

## Installation (Termux)

```bash
pkg update
pkg install python
pip install -r requirements.txt
```

## Lancement

```bash
python app.py
```

L'application sera accessible sur `http://127.0.0.1:5000` (ouvre ce lien dans le navigateur du téléphone).
La base de données SQLite (`pocketsigb.db`) est créée automatiquement au premier lancement, dans le même dossier.

## Fonctionnalités

### Usagers
- Créer un usager particulier (nom, prénom, âge, adresse, email, téléphone, n° interne)
- Créer un usager entreprise (raison sociale, contact référent)
- Créer un usager staff (limite d'emprunts personnalisable, 50 par défaut)
- Modifier la limite d'emprunts simultanés de n'importe quel usager
- Emprunter / rendre un document
- Blacklister un usager (avec motif obligatoire) / le réactiver

### Documents
- Ajouter un document (titre, auteur, ISBN facultatif)
- Changer le statut : disponible, indisponible (justifié), en magasin (réservé sur place), réservé, emprunté, consultation sur place uniquement
- Réserver un document (statut `disponible` ou `en_magasin`)
- Supprimer un document (motif obligatoire, suppression logique — conservée en base pour l'historique)

## Notes techniques

- Toutes les données sont stockées en local dans `pocketsigb.db` (SQLite). Pour réinitialiser : supprime ce fichier.
- Pour accéder à l'app depuis un autre appareil du même réseau Wi-Fi, utilise l'IP locale du téléphone (visible avec `ifconfig` dans Termux) au lieu de `127.0.0.1`.
- Le mode `debug=True` est activé par défaut dans `app.py` (utile en développement) — désactive-le avant tout usage en "production" partagée.
- `SECRET_KEY` est codée en dur pour simplifier — à changer si l'app est exposée au-delà de ton propre réseau.

## Limites connues / pistes d'amélioration possibles

- Pas d'authentification (un seul niveau d'accès, pensé pour un usage perso/local)
- La réservation se fait via l'ID numérique de l'usager (visible dans l'URL de sa fiche) plutôt qu'une recherche intégrée
- Pas de gestion de dates d'échéance / retard automatique (la date de retour prévue n'est pas encore exploitée dans l'UI)
