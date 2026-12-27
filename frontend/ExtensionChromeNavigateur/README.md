# Mika · Navigateur — l'extension de navigateur

Elle laisse Mika ouvrir et lire des pages dans **ton** Chrome, avec tes connexions, sur les sites que tu lui permets
(ADR 0402). Pour les pages où il faut être connecté, ou celles qui refusent un robot : c'est ton navigateur
de tous les jours, pas un Chrome lancé pour elle.

Chrome, Edge et Brave 125 ou plus récents (Manifest V3, JavaScript sans build). Elle ne marche pas en navigation privée.
Ce que le serveur en fait, et le protocole : `backend/docs/moteur/navigateur.md`.

## Installer

1. Dans le client web de Mika : **Paramètres › Navigateur**. Crée ta clé (elle n'est montrée qu'une fois), et
   **Télécharger** l'extension ; décompresse-la. Sur la machine du dépôt, ce dossier même convient.
2. `chrome://extensions` → **Mode développeur** → **Charger l'extension non empaquetée** → le dossier
   `mika-navigateur`.
3. Ouvre sa fenêtre (l'icône de la barre) : colle l'adresse de Mika et ta clé, **Enregistrer**. La pastille dit
   « branchée ».
4. Dans **Paramètres › Navigateur**, dis où Mika peut aller : tous les sites, ou seulement ceux de ta liste.

Chrome annonce que l'extension peut « lire et modifier tes données sur tous les sites » et « accéder au débogueur ». Le
premier droit est large parce que tes sites se règlent chez Mika, et changent sans repasser par Chrome : l'extension
n'ouvre et ne lit que ceux-là. Le second ne sert que quand tu prends la main à distance.

Mettre à jour : décompresser par-dessus, puis recharger l'extension.

## Prendre la main à distance

Un contrôle ou une connexion arrête Mika : le client web le montre dans le Chat et dans Paramètres › Navigateur.
**Prendre la main** y ouvre l'onglet en direct, d'un autre ordinateur ou d'un téléphone : tu cliques, tu tapes, puis tu
rends la main. Ce que tu y fais passe par ton serveur, qui n'en garde rien ; Mika n'y voit rien.

Pendant ce temps, Chrome affiche un bandeau jaune, « … a commencé à déboguer ce navigateur » : il part avec la main.
Son bouton « Annuler » la retire aussitôt.

## Ce que tu décides ici

- **Lui prêter un onglet** déjà ouvert : elle le lit, il te revient ouvert. Les autres n'existent pas pour elle.
- **Couper Mika** : elle ne peut plus rien ouvrir ni lire, tout de suite.
- **Ses onglets** sont dans un groupe à son nom, ouverts sans prendre l'écran ; tu les fermes quand tu veux.
- « Ce qu'elle a fait ici » liste ce qu'elle a ouvert et lu depuis que Chrome est ouvert.

## Ce qu'elle voit d'une page

- **Le texte qui se voit**, le contenu d'abord, le menu ensuite. Un texte caché ne se lit pas : c'est là qu'on glisse
  une consigne pour un assistant.
- **Les liens, boutons et champs**, avec un repère (`[12→ …]`). Suivre un lien ouvre son adresse ; aucun bouton n'est
  pressé.
- **Jamais un secret** : le champ d'un mot de passe, d'un code reçu ou d'une carte bancaire se voit, pas ce qu'il
  contient.
- **Un contrôle anti-robot, une connexion** : elle s'arrête, une notification te prévient. À toi de le passer, dans
  l'onglet ou à distance ; elle ne contourne rien.

## Ses limites

- Ton ordinateur est allumé et Chrome ouvert, sinon elle ne peut rien.
- Les cadres d'un autre site dans une page (`iframe`) ne se lisent pas ; elle dit lesquels.
- Une page qui ne se dessine que devant toi peut arriver vide : ouvre son onglet une fois, elle relira.
- À distance, le menu d'une liste déroulante et les boîtes de dialogue de Chrome peuvent ne pas se voir ; un onglet dont
  les outils de développement sont ouverts ne se prend pas.
- Pas de PDF, pas d'image, pas de téléchargement, pas de page en `http://`.

## Le code

| Fichier | Son rôle |
|---|---|
| `background.js` | Le fil avec Mika, ses gestes, son groupe d'onglets, les notifications, la main à distance |
| `page/snapshot.js` | Lire une page, dans le monde isolé de l'extension : ses repères, ce qui se voit, ce qui l'arrête |
| `popup.html`, `popup.css`, `popup.js` | La fenêtre, et la page d'options (la même) |
| `lib/sites.js` | Ce qu'est un site, ce qu'il couvre, l'adresse du serveur, les raisons d'une fermeture |
| `lib/hand.js` | La main : l'en-tête d'une image, un geste traduit pour Chrome |
| `lib/language.js` | La langue : celle de l'installation de Mika, sinon celle de Chrome |

```bash
cd frontend/ExtensionChromeNavigateur && npm test     # node --test, sans dépendance
```

`tests/chrome.test.js` et `tests/chrome-hand.test.js` chargent l'extension dans un vrai Chrome jetable, sans écran, sur
des sites factices de cette machine : rien n'en sort. Sans Chrome ni `openssl`, ils sont sautés.
