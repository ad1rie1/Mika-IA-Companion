# L'écran Agenda : tous tes agendas, comme un agenda de téléphone

Une rubrique du tiroir après Teams (ADR 0309) : tes agendas (celui du système, ceux que tu branches, ceux qu'on te
partage) et « L'agenda de Mika », sa mémoire montrée comme un agenda, en lecture seule. Trois autres écrans en
montrent une part, dont le code est dans ce paquet : Paramètres › Agendas, Outils › Droits et la carte d'accord du
chat.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/agenda/` : `AgendaScreen.kt` et `AgendaViews.kt` (la barre, les vues), `AgendaSheets.kt`, `AgendaFicheScreens.kt` (un événement, une proposition, une date de sa mémoire), `AgendaFormScreen.kt`, `AgendaPages.kt` ; ailleurs : `AgendaSettingsPages.kt` (Paramètres), `AgendaRightsScreen.kt` (Outils) |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/agenda/` : `AgendaApi`, `AgendaRules`, `AgendaDates`, `AgendaForm` (purs), `AgendaPrefs` (ce que retient le téléphone) |
| Le canal « Agenda » | `app/src/main/java/fr/qwartz/mika/service/AgendaNotifier.kt` |
| Protocole | `backend/docs/protocole-moi/agenda.md` (§ 13) et ses sous-fiches (`lire.md`, `ecrire.md`, `comptes.md`) |
| Le web | `frontend/Web/docs/agenda.md` ; ses règles, portées sans les réinventer : `frontend/Web/src/screens/agenda/` |
| Maquette | `maquette/ecrans/agenda.js` et ses suites (`agenda-edition.js`, `agenda-chat.js`, `agenda-droits.js`, `agenda-parametres.js`, `agenda-crochet.js`) |
| Décisions | 0166, 0238, 0308, 0309 |

## Les règles à ne pas casser

- **Rien n'y est recalculé** : un bouton n'existe que si le serveur l'ouvre (`can`), un refus se dit avec ses mots.
  Sans réponse possible d'ici (un partage, le privé d'une autre, un CalDAV qui ne transmet pas les réponses), pas de
  barre « Participer ? », la ligne `respond_why`.
- **Les instants se lisent à l'heure du serveur** (`zone`), quel que soit le fuseau du téléphone (`AgendaDates`).
- **Décocher un agenda ne change que l'affichage**, retenu sur ce téléphone et pour cette session (`AgendaPrefs`) :
  Mika s'en sert toujours. Le masquer dans Paramètres › Agendas la coupe.
- **Une modification n'envoie que ce qui a changé** ; une occurrence d'une série demande sa portée d'abord ; la fin
  avant le début ne part pas ; une clé d'envoi par contenu. Changer d'agenda ramène les rappels à ce qu'il porte
  (`fitAlerts`) : rien d'invisible ne part.
- **Ce qu'elle propose et sa réponse préparée partent telles qu'elles ont été lues** (leur `digest`).
- **Le rose est à Mika** : ce qu'elle a ajouté (✦), ce qu'elle propose (hachuré, contour rose), sa mémoire.
- **Rien ne se relit à intervalles**, ni l'attente d'un code Microsoft : la fin arrive par le direct (`agenda`, clé
  `calendars`).

## L'écran

- **La barre**, celle d'un agenda de téléphone : ☰, le mois en titre (le toucher déplie le mini-mois), chercher,
  « Aujourd'hui », ⋮ (les cinq vues **Planning · Jour · 3 jours · Semaine · Mois**, « Agendas à afficher », les
  invitations, les paramètres). La vue de départ est la dernière choisie. On balaie de côté pour changer de période.
- Dans la grille horaire, une heure vide touchée crée un événement à cette demi-heure ; une tête de colonne ou un jour
  du mois ouvre son Jour.
- **« À décider »** en tête des vues (déplié en Planning, une ligne rose ailleurs) : ce que Mika propose d'ajouter
  (Refuser · Modifier · Ajouter), puis les invitations. La pastille : `counts.agenda`.
- **« Agendas à afficher »**, une feuille : les cases de leur couleur, par groupe ; un compte en panne ; « Brancher un
  agenda ». ⋮ d'une ligne : sa couleur, l'afficher seul, le partager, ce que Mika en fait (Outils), ses paramètres.
- **Chercher** (`Route.AgendaSearch`) : au serveur, dans les agendas cochés ; aucun coché, l'écran le dit sans rien
  demander.

## Un événement

- **La fiche** (`Route.AgendaEvent`) : « Demander à Mika » (une phrase dans le champ du chat), Modifier (pas une
  invitation), Supprimer (une invitation : la retirer, c'est la refuser), ⋮ (Dupliquer, ou « Copier dans mes
  agendas »). La réponse que Mika a préparée : l'envoyer, en changer le mot, « Non merci ». « Participer ? » en barre
  du bas ; pour une série, `answerNote`. La visio s'ouvre dans le navigateur.
- **Ce que Mika propose** (`Route.AgendaProposal`) et **une date de sa mémoire** (`Route.AgendaHer`, en lecture seule,
  « Lui en parler »).
- **Le formulaire** en plein écran (`Route.AgendaForm` : nouveau, modifier, dupliquer, sa proposition) : la date dans
  le calendrier d'Android, l'heure dans une liste de demi-heures ; les participants tirés de tes contacts comme dans
  Mail (`RecipientSuggester`) ; les rappels du fournisseur (le système n'en a pas : Mika rappelle). Fini, la fiche de
  ce qui est écrit le remplace.
- **Partager un agenda** (une feuille) : seul son propriétaire, à une personne qui a un compte ; ça ne change rien chez
  Google ou Microsoft.

## Ailleurs

- **Paramètres › Agendas** (`AgendaSettingsPages.kt`) : tes comptes, ce qu'on te partage, l'agenda de Mika ; la page
  d'un compte et celle d'un agenda ; « Notifications de l'agenda » ouvre le canal dans les réglages d'Android.
  « À quoi il sert, pour Mika » (ADR 0328) s'écrit sur la page d'un agenda, sous son nom, par son propriétaire
  (`can.describe`), et s'enregistre avec lui ; sous un agenda qu'on te partage, ce que son propriétaire a écrit, en
  lecture.
- **Brancher un agenda** propose Google, Outlook par code (ADR 0166, 0238), CalDAV et iCal.
  Avec un client de bureau Google, colle l’adresse locale complète dans Mika. Avec un client Web en HTTPS,
  colle celle de la page « Encore une étape » si le navigateur n’a pas de session Mika (`googleReturn`).
  Consulte les guides [Google Agenda](../../../backend/deploy/docs/google.md) et
  [Microsoft 365](../../../backend/deploy/docs/microsoft.md#agendas). Pour un agenda professionnel Microsoft,
  configure l’annuaire via l’API avant de demander un code.
- **Outils › Droits, « Tes agendas »** (`Route.CalendarRights`) : le tableau de chaque agenda à toi, en cartes, une par
  ligne, chaque case réglée dans une feuille par son propriétaire.
- **Dans le chat** : la carte d'accord d'un ajout (`capability: agenda.write`) montre l'événement ; seuls ses boutons
  décident. Son rappel d'un rendez-vous est un message d'elle, notifié comme les autres.
- **Le canal « Agenda »** (`AgendaNotifier`, un seul canal) : une invitation qui arrive, un ajout qu'elle propose,
  pendant que l'app est ouverte ailleurs que dans l'Agenda. Chacun une fois ; ce qui n'attend plus retire sa
  notification ; la toucher ouvre sa fiche, le volet n'a aucun bouton qui accepte. App fermée, rien : le serveur
  n'envoie rien de l'agenda par Firebase.

## Ce qui diffère du web

- Comme le web pour ce que montrent les vues, la fiche, le formulaire et les partages : `frontend/Web/docs/agenda.md`.
- Propre au téléphone : la vue 3 jours, le balayage entre périodes, le mini-mois sous le titre, la fiche et le
  formulaire en page, le retour de Google collé à la main, le canal de notifications.
- Pas fait, faute d'être servi : « Ce que Mika en sait » d'un événement, une visio créée chez le fournisseur,
  « Trouver un créneau », la visibilité « Publique », « Déjà répondu », « Voir sur la carte » d'un lieu, le conflit
  d'une invitation, « Ajouter une ligne » à un tableau de droits, le choix « À qui » d'un compte, les réglages propres
  à une personne (fuseau, premier jour, rappel de départ), décider depuis le volet des notifications.
