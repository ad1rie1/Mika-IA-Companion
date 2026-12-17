# L’apparence de Mika

Après un premier téléchargement du dépôt, commence par [installer l’atelier](#installer-ou-mettre-à-jour-latelier).
Ouvre la console avec un compte opérateur, puis **Réglages › Personnage › Apparence**.
Tu peux aussi ouvrir [l’atelier local](http://localhost:8001/admin/reglages/apparence) si le moteur utilise son port habituel.

![Aperçu de l’atelier dans la console](apparence.png)

## Faire un essai

1. Choisis **Silhouette**, **Visage**, **Cheveux** ou **Tenue**. Les modifications restent dans l’aperçu.
   La silhouette comporte 21 zones. Pour les membres, choisis la gauche de Mika, sa droite ou les deux.
   La masse du modèle se recalcule comme dans Multiverse selon la taille, les proportions et la chevelure.
2. Fais glisser le modèle pour le tourner. La molette, les boutons ou les touches + et − règlent le zoom.
   Les flèches gauche et droite tournent le personnage. Les boutons de cadrage rétablissent le zoom.
3. Choisis un mouvement, mets-le en pause ou déplace le curseur pour examiner une pose précise.
   **Comparer** montre la dernière apparence appliquée. En son absence, tu retrouves le modèle libre initial.
4. Les deux flèches de la barre d’outils annulent et rétablissent les modifications de cet essai.
   **Revenir au début** rappelle l’apparence active. Une variante enregistrée reste disponible.
5. Pour garder une variante, sélectionne l’un des quatre emplacements et clique sur **Sauvegarder**.
   Un point vert identifie les emplacements occupés. **Charger** rappelle la copie dans l’aperçu.
6. **Appliquer au chat** change l’avatar 3D de tous les utilisateurs sur le Web et sur Android. Les fenêtres
   connectées reçoivent le changement en direct. **Reprendre le modèle habituel** rétablit le choix de chaque client.
   Sauvegarde ton essai dans un emplacement pour le réutiliser ensuite.

Les quatre emplacements sont communs aux opérateurs. L’activation copie le profil. Modifier ou effacer une
variante ne change donc pas le chat. Si quelqu’un a enregistré une autre révision entre-temps, exporte ton
essai, recharge la page puis importe ton fichier. L’historique d’annulation reste en mémoire dans cet onglet.

## Utiliser un profil de Multiverse

**Exporter** produit un fichier `Mika.json` au format `ProfilMika` de l’atelier Unity. **Importer** attend
un profil JSON individuel, limité à 128 Kio. Les profils avec 115 entrées sont complétés avec les deux zones
supplémentaires du bassin. Les emplacements Unity restent indépendants de ceux de Mika.
Le fichier ne contient ni modèle, ni textures, ni conversations.

Le Web et Android reproduisent l’apparence habillée du modèle libre. Les mouvements des cheveux et la déformation des tissus
sont adaptés à Three.js. Les vues de mannequin et la simulation physique complète restent dans Multiverse.
Le profil respecte les indices des options de sous-vêtements lors d’un échange. Les portraits fixes gardent
le modèle préparé à leur construction.

## Installer ou mettre à jour l’atelier

Sur la machine de construction, installe Node.js (version 24 testée) et npm. Depuis la racine du dépôt,
lance ces commandes si tu souhaites utiliser l’atelier sans démarrer le chat Web.

```bash
cd frontend/Web
npm ci --include=dev
npm run atelier
```

Les commandes `npm run dev` et `npm run build` construisent aussi l’atelier.
Le script `tools/buildAppearance.mjs` écrit dans
`backend/src/mika/inspector/static/dist/appearance/`. Il ne prend que le modèle libre, ses textures,
les 21 mouvements de [l’atelier](../../Assets/animations/README.md) et le code du lecteur.
Le serveur de la console sert ces fichiers directement. Si tu construis sur une autre machine,
copie le dossier `appearance/` complet au même emplacement sur le serveur. Aucune connexion à Unity
n’est nécessaire. [Démarre le moteur](../../../backend/README.md) et ouvre l’atelier avec JavaScript et WebGL 2 activés.

Si la page reste sur « Ouverture de l’atelier 3D… », vérifie que la console sert
`/admin/static/dist/appearance/editor.mjs`. Si l’aperçu reste vide, vérifie aussi `avatar.gltf`,
`avatar.bin` et les textures dans le même dossier. Derrière un mandataire HTTPS, ajoute l’origine
de la console à `--origin` et conserve son en-tête `Host` pour enregistrer les modifications.

En production, vérifie aussi que le serveur du **chat** sert `/ext/models/mika-libre.vrm` et les mouvements de
`/ext/motions/` comme dans [le guide de déploiement](../../../backend/deploy/docs/mandataire.md).
Le chat choisit le modèle libre pendant l’activation, même si une autre adresse était configurée.
Une fois le profil désactivé, la priorité de `VITE_MIKA_VRM_URL` et du modèle local est rétablie.
Sur [Android](../../Android/docs/mika-dans-le-chat.md#le-modèle-et-le-repli), le modèle et les animations
sont inclus dans l’APK. Seuls les réglages du profil viennent du serveur.
