# La console : Connexions extérieures

« Que perçoit-elle du dehors, qui la fait agir ? » : Ses sens, les Réveils par API, le jeton de ses dépôts Git. Dans
la barre du haut : « Connexions ».

| | |
|---|---|
| Adresses | `/admin/sens/<onglet>` ; `/admin/reveils/reveils`, la fiche d'un réveil (`reveil`) ; `/admin/reglages/depots` |
| Dessin | `app/domains/senses/console/tabs.py` (avec `app/domains/phone/console/messages.py`, `app/domains/maps/console/location.py`), `app/domains/senses/console/settings.py` ; `app/domains/wakeup/console/` |
| Moteur | `docs/moteur/plugins/` : `rss.md`, `camera.md`, `imaging.md`, `sensors.md`, `phone.md`, `location.md`, `wakeup.md` |
| Décisions | 0068, 0117, 0119, 0120, 0206 |

## Les règles à ne pas casser

- **Les réglages de Ses sens sont derrière sa roue** (ADR 0206) : Flux suivis (`sens/parametres-flux`), Accès des
  appareils (`sens/parametres-appareils`), Transcription vocale (`sens/parametres-transcription`). Les liens d'un
  onglet vers d'autres réglages restent dans sa barre de titre, avant la roue.
- **La caméra ne montre jamais l'image.**
- **Un secret se montre une fois** (la clé d'un réveil, le jeton des appareils) ; le jeton des dépôts Git n'est jamais
  réaffiché ni écrit au journal.
- **Les consignes d'un réveil priment sur le texte d'un appel**, qui reste cité.
- Messages du téléphone et Localisation partagent leurs morceaux avec les onglets Son téléphone et Sa position d'une
  personne.

## Ses sens (`/admin/sens`)

- Flux RSS (`flux`) : le relevé, les articles, ses flux, ce qui lui a fait penser à ses amies. Caméra (`camera`) : ce
  qu'elle voit, appareil par appareil. Dessins (`dessins`) : où en est chacun, pour qui, pourquoi il a raté. Appareils
  (`appareils`) : ses appareils et ce qu'ils lui ont signalé.
- Messages du téléphone (`messages`, ADR 0120) : les conversations de chaque téléphone, en bulles (`?personne=`), et
  les réponses qu'elle a proposées. Localisation (`positions`, ADR 0119) : une ligne par personne, puis ce que ses
  téléphones lui ont dit.

## Réveils par API (`/admin/reveils`, ADR 0068, 0117)

- Ses réveils en tuiles, leurs derniers appels en fil ; « Déclarer un réveil » dans la barre de titre. Sa fiche : État
  (sa clé, `wakeup.nouvelle_cle`, `wakeup.retirer_cle`), Appels (`wakeup.annuler`).
- La roue (`reveils/parametres`) : une page par réveil — à quoi il sert (obligatoire), ses consignes, son projet, ses
  outils, ses bornes ; son nom est fixe (la fin de son URL).

## Dépôts Git (`/admin/reglages/depots`)

- Le jeton avec lequel ses projets poussent vers leur dépôt distant : une page de Réglages que le menu range ici.
