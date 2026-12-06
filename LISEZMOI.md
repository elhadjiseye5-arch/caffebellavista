# Caffe Bella Vista — commande en ligne

Site de commande rapide pensé pour Dakar : menu du jour, commande en une seule page sans créer de compte, paiement Wave, Orange Money ou à la livraison, écran cuisine qui se met à jour tout seul, espace livreur et caisse des livreurs.

| Page | Adresse | Pour qui |
|---|---|---|
| Site client | `/` | Les clients |
| Espace gérant | `/gerant.html` | Le restaurant (code PIN par défaut : **1234**) |
| Espace livreur | lien personnel envoyé depuis l'onglet « Livreurs » | Chaque livreur |

## Hébergement sur Vercel

Le site tourne sur Vercel. Les pages sont dans `public/` et le serveur est une fonction Python dans `api/index.py`. Les commandes, le menu, les photos et les vocaux sont enregistrés dans une base **Upstash Redis**, qui a une version gratuite.

### Connecter la base de données (une seule fois)

1. Sur vercel.com, ouvrez le projet **caffebellavista**.
2. Ouvrez l'onglet **Storage**, cliquez sur **Create Database** (ou *Browse Marketplace*) et choisissez **Upstash → Redis**.
3. Choisissez la formule gratuite et la région la plus proche (par exemple *Frankfurt*). Créez la base, puis **connectez-la au projet caffebellavista**, pour tous les environnements.
4. Vercel ajoute alors tout seul les variables `KV_REST_API_URL` et `KV_REST_API_TOKEN`. Les noms `UPSTASH_REDIS_REST_URL` et `UPSTASH_REDIS_REST_TOKEN` fonctionnent aussi.
5. Ouvrez l'onglet **Deployments**, puis sur le dernier déploiement choisissez **⋯ → Redeploy**.

Tant que la base n'est pas connectée, le site affiche « Base de données non connectée ».

### Réglages du projet Vercel

- *Framework Preset* : **Other**
- *Build Command* et *Install Command* : laisser vides
- *Output Directory* : `public`. C'est déjà indiqué dans `vercel.json`.

## Tester sur son ordinateur

```bash
python3 dev.py
```

Ouvrez ensuite http://localhost:8080. En local, les données sont enregistrées dans `data/db.json`. Pour repartir de zéro, supprimez ce fichier.

## À faire avant d'ouvrir au public

1. **Changer le code PIN** dans *Réglages*.
2. **Supprimer les livreurs d'exemple** (Moussa, Ibou) et créer les vrais. Chacun reçoit un lien secret, à lui envoyer par WhatsApp.
3. Renseigner le vrai téléphone, le numéro WhatsApp, les numéros Wave et Orange Money, et le **lien de paiement Wave Business** si vous en avez un.
4. Remplacer le menu, les prix et les zones d'exemple. Ajoutez vos photos en touchant la vignette d'un plat dans *Menu du jour* : elles sont réduites automatiquement pour rester rapides en 3G.

## Les paiements

- **À la livraison** (choix par défaut) : le livreur encaisse le client, garde ses frais et reverse le reste. L'onglet *Caisse livreurs* calcule ce que chaque livreur doit. On appuie sur « Versement reçu » quand l'argent est remis.
- **Wave / Orange Money** : le client voit le montant et le numéro (ou le lien Wave), paie, puis appuie sur « J'ai payé ». Le gérant vérifie et confirme avec « Paiement reçu ».

## Historique et bilan comptable

Dans *Commandes*, le bouton **Historique & bilan** affiche les comptes d'une période :

- raccourcis **Aujourd'hui, Hier, 7 derniers jours, Cette semaine, Ce mois, Mois dernier, Cette année** ;
- ou deux calendriers **Du / Au** pour choisir n'importe quelles dates, puis **Afficher**.

On y trouve :
- le nombre de commandes, les ventes des plats, les frais de livraison et le panier moyen ;
- les **encaissements** par moyen de paiement (espèces, Wave, Orange Money), avec ce qui est payé et ce qui reste à confirmer ;
- les **versements des livreurs** : total par livreur, puis le détail de chaque versement (date, nombre de courses, montant versé, frais gardés) ;
- les ventes jour par jour (ou mois par mois sur une longue période), les plats les plus vendus et les commandes par zone ;
- le détail des commandes, avec **Exporter pour Excel** (fichier .csv qui s'ouvre dans Excel) et **Imprimer le bilan**.

Les versements comptent à partir de cette mise à jour : ceux enregistrés avant apparaissent aussi, dans la limite des 200 derniers.

## La page d'accueil

- Le **logo** (dossier `public/img/`) apparaît en grand dans l'accueil, dans la barre du haut quand on fait défiler la page, dans l'onglet du navigateur et sur l'écran d'accueil du téléphone.
- Le fond de l'accueil est une photo du restaurant, retouchée et en deux formats : `public/img/hero-tall` pour les téléphones, `public/img/hero-wide` pour les ordinateurs. Le message d'accueil change selon l'heure.
- Le premier plat coché « Plat du jour » est mis en vedette dans l'assiette. Les autres apparaissent dans « Aussi au menu aujourd'hui ».
- Dans *Réglages*, vous pouvez changer le **délai de livraison affiché** et ajouter une autre **photo d'accueil**, qui remplace alors la photo par défaut.
- Le nombre de commandes du jour s'affiche à partir de 3 commandes.

## Application sur téléphone et ordinateur

Le site s'installe comme une vraie application, sans passer par Play Store ni App Store. Elle a son icône, s'ouvre en plein écran et démarre vite, même avec une connexion faible.

| Appareil | Comment installer |
|---|---|
| **Android** (Chrome, Samsung Internet, Edge) | Bouton **Installer** sur la page d'accueil, ou menu ⋮ puis **Installer l'application** |
| **iPhone / iPad** (Safari) | Bouton **Installer** : un petit guide s'affiche. Ensuite : **Partager**, puis **Sur l'écran d'accueil**, puis **Ajouter** |
| **Windows / Mac** (Edge, Chrome) | Icône d'installation dans la barre d'adresse, ou menu puis **Installer Café Bella Vista** |

Trois applications distinctes, chacune avec sa couleur d'icône :
- **Bella Vista** (brun) : les clients, depuis `/`
- **BV Gérant** (caramel) : à installer depuis `/gerant.html`, par exemple sur la tablette de la cuisine
- **BV Livreur** (bleu) : le livreur ouvre une fois son lien personnel, puis installe. L'application se souvient de son lien.

Sans réseau, l'application affiche quand même le dernier menu. Les commandes, elles, ont toujours besoin d'une connexion.

Après une grosse mise à jour, changez la valeur `VERSION` en haut de `public/sw.js`. Les téléphones remplaceront alors l'ancien cache à leur prochaine ouverture.

## Bon à savoir

- L'écran gérant se met à jour **toutes les 6 secondes** et sonne à chaque nouvelle commande. Touchez une fois le bandeau jaune pour activer la sonnerie : c'est une règle des navigateurs.
- Les vocaux des clients sont effacés automatiquement après 30 jours.
- L'écran gérant affiche les commandes des 3 derniers jours. La caisse des livreurs, elle, garde tout ce qui n'a pas été versé.
