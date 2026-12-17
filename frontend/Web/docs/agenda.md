# L'écran Agenda : tous tes agendas en un écran

Celui du système (« Mon agenda »), ceux que tu branches (Google, Outlook, CalDAV, un abonnement iCal), ceux qu'on te
partage, et « L'agenda de Mika », sa mémoire montrée comme un agenda (ce qu'elle t'a promis, ce qu'elle retient de ta
vie), en rose et en lecture seule. Trois autres écrans en montrent une part : Paramètres › Agendas, Outils › Droits et
la carte d'accord du chat ; leur code est dans ce dossier.

| | |
|---|---|
| Code | `src/screens/agenda/` : `index.ts` (la route, les lectures gardées, le direct, les gestes), `view.ts` (le dessin), `model.ts` et `dates.ts` (purs), `form.ts` (la fenêtre d'un événement), `share.ts`, `display.ts` ; ailleurs : `settings.ts` (Paramètres), `rights.ts` (Outils), `chat.ts` (le chat) |
| API | `src/api/agenda.ts` |
| Protocole | `backend/docs/protocole-moi/agenda.md` (§ 13) et ses sous-fiches (`lire.md`, `ecrire.md`, `comptes.md`) |
| Le moteur | `backend/docs/moteur/plugins/agenda.md` |
| Maquette | `maquette/ecrans/agenda.js` et ses suites (`agenda-chat.js`, `agenda-droits.js`, `agenda-parametres.js`, `agenda-description.js`) |
| Décisions | 0166, 0188, 0238, 0308, 0309, 0328 |

## Les règles à ne pas casser

- **Chaque bouton n'existe que si le serveur l'ouvre** (`can`) ; sans pouvoir répondre (un partage, le privé d'une
  autre, un CalDAV qui ne transmet pas les réponses), pas de boutons, la ligne `respond_why`.
- **Décocher un agenda ne change que l'affichage**, retenu par ce navigateur (`display.ts`) ; le masquer, dans
  Paramètres, coupe aussi Mika.
- **Les dates se lisent au fuseau du serveur** (`dates.ts`), quel que soit celui du navigateur ; les jours se
  comptent sans heure d'été.
- **Une modification n'envoie que ce qui a changé** (`form.ts::fieldsOf`) : une description que la zone de texte a
  seulement relue ne repart pas. Une série demande sa portée ; refusée, la fenêtre revient telle quelle.
- **Le rose n'est qu'à Mika** : ce qu'elle a ajouté, ce qu'elle propose (hachuré), son agenda.
- **Ce que l'API ne sert pas ne se montre pas** : « Ce que Mika en sait » d'un événement, une visio créée chez le
  fournisseur, « Trouver un créneau », la visibilité « Publique », « Déjà répondu », « Voir sur la carte ».

## L'écran

- À gauche : « Créer », le mini-mois, les agendas par groupe et leur menu (« Pour Mika » : à quoi il sert, le tien avec
  « Modifier », celui qu'on te partage en lecture, ADR 0328 ; n'afficher que lui, sa couleur, le partager, ses
  paramètres), un compte en panne, « Brancher un agenda ».
- Jour et Semaine en grille horaire (un créneau vide touché crée un événement à son heure), Mois (le vide d'une
  case crée ce jour-là), Planning ; la recherche, dans les agendas cochés (aucun coché : elle le dit sans rien
  demander au serveur).
- Une invitation sans réponse est en pointillés, un refus disparaît ; ce que Mika propose d'ajouter est hachuré de
  rose, dans la grille et en tête de la vue : Refuser · Modifier · Ajouter.
- Sur un téléphone : Planning d'abord, le mois sous le titre, les agendas dans un menu, « + », la fiche en page.
- La pastille : tes invitations, et ce que Mika propose dont tu décides (`counts.agenda`).

## Un événement

- Sa fiche, dans un volet : quand, où, la répétition en mots, les participants et leur réponse, les rappels, « Mika
  te le rappelle », « Ajouté par Mika » ; un lien de visio (http ou https, dans un autre onglet).
- Répondre à une invitation, ou envoyer la réponse que Mika a préparée, en changer le mot, « Non merci ».
- Modifier, Dupliquer ou « Copier dans mes agendas », Supprimer (ou Retirer une invitation : la refuser), « Demander
  à Mika ».
- Sa fenêtre (`form.ts`) : quand (journée entière, le fuseau), la répétition et « Personnalisée » (une règle
  RFC 5545, `model.ts`), le lieu, la visio, la description, l'agenda, les participants (`shared/recipients.ts`), les
  rappels du fournisseur (aucun pour le système, où Mika rappelle), occupé ou disponible, privé.
- Partager un agenda (`share.ts`) : seul son propriétaire, avec une personne qui a un compte ; ça ne change rien chez
  Google ou Microsoft.

## Les adresses et le direct (ADR 0308)

- `#agenda/<vue>`, `#agenda/evenement/<n°>[/<occurrence>]`, `#agenda/proposition/<n°>`, `#agenda/memoire/<réf>`,
  `#agenda/invitations`, `#agenda/nouveau`, `#agenda/modifier/…`, `#agenda/partager/<agenda>`.
- « L'agenda de Mika » n'est pas poussé : il se relit à l'ouverture de l'écran.

## Ailleurs

- **Paramètres › Agendas** (`settings.ts`) : ses comptes, ce qu'on lui partage et l'agenda de Mika ; la fiche d'un
  compte (se reconnecter, déconnecter, synchroniser, le retirer) et de ses agendas (le nom : celui du système change
  pour de bon, un agenda branché en prend un ici seulement ; sous lui, « À quoi il sert », écrit pour Mika, ADR 0328 ;
  la couleur, « Dans l'Agenda », « Mika te le rappelle », les partages). Le nom et « À quoi il sert » partent quand on
  quitte leur champ ; ce qu'on y tape et le curseur survivent à un nouveau dessin.
- **« Brancher un agenda »**, un parcours par sorte : ce serveur, Google (l'adresse de retour collée, ou le retour
  direct), Outlook.com / Microsoft 365 (un code, sa fin poussée par le direct, ADR 0166, 0238), CalDAV (essayé, puis
  choisi), un abonnement iCal (`#parametres/agendas/brancher[/<sorte>[/<compte>]]`).
  Consulte les guides [Google Agenda](../../../backend/deploy/docs/google.md) et
  [Microsoft 365](../../../backend/deploy/docs/microsoft.md#agendas). Pour un agenda professionnel Microsoft,
  configure l’annuaire via l’API avant de demander un code.
- **Outils › Droits, « Tes agendas »** (`rights.ts`, `#outils/droits/ag:<agenda>`) : le tableau de chaque agenda à
  toi, réglé case par case ; qui, par où, quand et l'ordre des lignes restent à la console. Un agenda qu'on te
  partage n'y est pas : son tableau est à son propriétaire.
