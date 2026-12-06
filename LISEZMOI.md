# Caffe Bella Vista — commande en ligne

Site de commande rapide pensé pour Dakar : menu du jour, commande en une seule page sans créer de compte, paiement Wave, Orange Money ou à la livraison, écran cuisine en temps réel, espace livreur et caisse des livreurs.

## Lancer le site

Il faut seulement **Python 3**, déjà installé sur Mac et Linux. Aucune autre installation n'est nécessaire.

```bash
python3 server.py
```

| Page | Adresse | Pour qui |
|---|---|---|
| Site client | `http://localhost:8080/` | Les clients |
| Espace gérant | `http://localhost:8080/gerant.html` | Le restaurant (code PIN par défaut : **1234**) |
| Espace livreur | lien personnel envoyé depuis l'onglet « Livreurs » | Chaque livreur |

Les données (commandes, menu, zones) sont enregistrées dans `data/db.json`. Pour repartir de zéro, il suffit de supprimer ce fichier.

## À faire avant la mise en ligne

1. **Changer le code PIN** dans *Réglages*.
2. **Supprimer les livreurs de démo** (Moussa, Ibou) et créer les vrais : chacun reçoit alors un lien secret unique.
3. Renseigner le vrai téléphone, le numéro WhatsApp, les numéros Wave et Orange Money, et le **lien de paiement Wave Business** si vous en avez un.
4. Mettre en ligne sur un petit serveur (VPS à environ 5 €/mois, ou Railway, Render…) avec un nom de domaine **en HTTPS**. Le HTTPS est obligatoire pour que « Ma position » et le message vocal fonctionnent sur les téléphones.
5. Ajouter vos photos (voir ci-dessous).

## Les photos

Dans *Menu du jour*, touchez la vignette d'un plat pour choisir une photo. Elle est réduite automatiquement à 900 px, pour que le site reste rapide en 3G. Les photos de la page Instagram du restaurant peuvent être enregistrées sur le téléphone puis ajoutées ici.

## Les paiements

- **À la livraison** (choix par défaut) : le livreur encaisse le client, garde ses frais et reverse le reste au gérant. L'onglet *Caisse livreurs* calcule ce que chaque livreur doit verser. On appuie sur « Versement reçu » quand l'argent est remis.
- **Wave / Orange Money** : le client voit le montant et le numéro (ou le lien Wave), paie, puis appuie sur « J'ai payé ». La commande affiche alors « à vérifier » chez le gérant, qui confirme avec « Paiement reçu ».
- Pour une confirmation **automatique**, il faut un compte marchand Wave Business ou Orange Money avec accès à leur API. Cela pourra être ajouté plus tard au serveur.
