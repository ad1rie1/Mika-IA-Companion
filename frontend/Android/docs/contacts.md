# L'écran Contacts : ceux que Mika connaît pour toi

Une rubrique du tiroir après Téléphone (ADR 0298), sans pastille (rien n'y attend ta décision) : tous ceux que Mika
connaît pour toi, vus dans ton Teams, tes boîtes, ton téléphone ou dont tu lui as parlé, et leurs organisations, le
dernier vu d'abord (l'ordre du serveur). Il sert aussi les destinataires proposés de Mail et de l'Agenda.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/contacts/` : `ContactsScreen.kt` (la liste), `ContactSheetScreen.kt` (la fiche, `Route.Contact`), `ContactsUi.kt` |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/contacts/` (`ContactsApi`, `ContactsRules`, `RecipientSuggester`) |
| Protocole | `backend/docs/protocole-moi/contacts.md` (§ 12) |
| Le web | `frontend/Web/docs/contacts.md` |
| Maquette | `maquette/ecrans/contacts.js` ; son entourage : `maquette/ecrans/contacts-liens.js` |
| Décisions | 0298, 0308, 0356, 0358 |

## Les règles à ne pas casser

- **Rien n'y est recalculé** : le serveur ne dit que ce que tes comptes en montrent. Écrire, Teams et Message ne
  s'offrent que s'il les donne (`write`, `teams`, `message`).
- **Un contact du téléphone se dit par le nom de ton carnet**, jamais par sa clé.
- **Oublier se confirme**, un contact comme un fait, dans une feuille ; un fait oublié ne se réapprend pas. Quand le
  serveur ne le permet pas d'ici (`forget.allowed` faux), la feuille dit pourquoi avec ses mots, et rien ne part ; un
  cadenas dit pourquoi un fait d'un compte qui n'est pas à toi ne s'oublie pas.
- **La fiche naît de ce que tu lui racontes** : « Lui présenter quelqu'un » ouvre le chat, une phrase à compléter
  dans le champ ; l'écran ne crée rien.
- **Un geste à la fois**, chacun sa clé d'envoi. Une relecture en panne garde ce qui était montré.

## La liste et la fiche

- La liste : la recherche au serveur, après une pause de frappe (un numéro se cherche comme il se range) ; Tous ·
  Personnes · Organisations et leurs nombres ; d'où elle connaît chacun (une icône par source). La suite se lit en fin
  de liste ; une relecture discrète garde la suite déjà lue si rien n'a changé devant.
- La fiche : Écrire (un mail nouveau, son adresse posée), Teams, Message ; une organisation, ses personnes parmi tes
  contacts. « Ce qui l'identifie » (une adresse générique le dit ; ✉ écrit à une adresse, un appui long copie).
  « Son entourage », pour une personne, en rose juste avant ce que Mika en sait, et seulement s'il y a quelque chose
  (ADR 0358) : une entrée par phrase qui dit un lien, jamais par personne. En tête, ceux qu'elle relie à la personne,
  chacun avec la sorte du lien dans les mots du serveur (« fini », « incertain » en pointillé) ; un de tes contacts
  ouvre sa fiche, « Toi » et un nom seul non. Dessous, la phrase et sa source, comme un fait de sa mémoire ; sans
  croix. Ce que tu lui as dit ou montré toi-même, rien d'autre ; une phrase montrée là ne se répète pas plus bas.
  « Ce que Mika en sait », en rose, pour une personne : son profil, puis ce qu'elle a compris de ses derniers
  messages, chaque fait avec sa source ; enfin ce que sa mémoire en garde et que tu lui as confié ou montré toi-même
  (ADR 0356 : « raconté par toi · hier », sans croix). « Où vous vous croisez » mène à chaque écran. Puis « Oublier
  ce contact ».
- Oublié (ou déjà parti), il quitte la liste aussitôt et l'écran y revient. La liste et la fiche suivent le direct
  (`contacts`) et se relisent à chaque retour.

## Ce qui diffère du web

- Comme le web pour la liste et la fiche : `frontend/Web/docs/contacts.md`.
- « Son entourage » est juste avant « Ce que Mika en sait », et en rose comme lui ; sur le web, sous « Ce qui
  l'identifie » (ADR 0358).
- Pas de photo de Teams (ADR 0300 n'est pas posée sur Android) : les initiales restent, un carré pour une
  organisation.
- Pas d'« Ouvrir la console » dans la feuille d'un refus (le serveur n'en donne pas l'adresse) ; pas de ligne
  « Contacts » dans la feuille des boîtes de Mail.
