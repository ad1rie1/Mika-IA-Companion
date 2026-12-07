# L'écran Contacts : ceux que Mika connaît pour toi

Les personnes et les organisations vues dans tes comptes Teams et tes boîtes (les tiens et ceux qu'on te partage),
sur ton téléphone, ou dont tu lui as parlé. Il remplace l'onglet Contacts du courrier.

| | |
|---|---|
| Code | `src/screens/contacts/` : `index.ts` (l'état, la liste lue par pages, la fiche ouverte, les gestes), `view.ts` (la liste, la fiche, ses adresses vers Mail, Teams et Téléphone : pur) |
| API | `src/api/contacts.ts` |
| Protocole | `backend/docs/protocole-moi/contacts.md` (§ 12) |
| Maquette | `maquette/ecrans/contacts.js` ; son entourage : `maquette/ecrans/contacts-liens.js` |
| Décisions | 0298, 0300, 0308, 0356, 0358 |

## Les règles à ne pas casser

- **L'écran ne dit que ce que le serveur sert** : jamais de qui d'autre c'est le contact (il ne le sait pas), jamais
  la clé d'un contact du téléphone (il ne la reçoit pas : il se dit par le nom que lui donne ton carnet).
- **Oublier se confirme**, un contact comme un fait. Un contact qui ne vient pas que de tes comptes ne s'oublie pas
  d'ici : le serveur dit pourquoi (une part vient d'un compte qu'on te partage, ou d'un compte à elle ; une
  opératrice l'oublie depuis la console). S'il est aussi vu ailleurs, seule ta part s'efface.
- **Un fait oublié ne se réapprend pas** (`fact/forget`).
- **La fiche naît de ce que tu lui racontes** : « Lui présenter quelqu'un » ouvre le chat avec une phrase à
  compléter, l'écran ne crée rien.
- **Tout texte venu d'ailleurs est échappé** (`view.ts`, pur).

## La liste

- `#contacts`, entre Téléphone et Carte dans les deux barres.
- La recherche (un nom, un e-mail, un numéro), Tous / Personnes / Organisations avec leurs nombres, la liste par
  pages (« Afficher les suivants »).
- Chaque contact : sa photo de Teams quand un compte Teams où tu lis la garde (ADR 0300 ; sinon ses initiales, une
  organisation son carré), son organisation (sinon son poste), d'où il vient (Teams, chaque boîte, WhatsApp, SMS,
  raconté).

## La fiche (`#contacts/<n°>`)

- Son nom, son poste, son organisation, « parle aussi à Mika » (relié à une personne qui lui a écrit) ou « a un
  compte ».
- Écrire (Mail, le destinataire posé, si une de tes boîtes envoie : `#mail/messages/ecrire/<adresse>`), Teams (sa
  conversation), Message (son fil du téléphone) ; d'où il vient et le dernier échange.
- « Ce qui l'identifie » : chaque identifiant, et d'où elle le tient. Pour une organisation, « Ses personnes parmi
  tes contacts ».
- « Son entourage » (ADR 0358), sous « Ce qui l'identifie », pour une personne et seulement s'il y a quelque chose :
  une entrée par phrase qui dit un lien, jamais par personne. En tête, ceux qu'elle relie à la personne, chacun avec
  la sorte du lien dans les mots du serveur (« fini », « incertain » en pointillé) ; un de tes contacts ouvre sa
  fiche, « Toi » et un nom seul non. Dessous, la phrase et sa source, comme un fait de sa mémoire ; sans croix. Ce
  que tu lui as dit ou montré toi-même, rien d'autre — pas même ce qu'un autre a ajouté à ta phrase ; une phrase
  montrée là ne se répète pas dans « Ce que Mika en sait ».
- « Ce que Mika en sait » : ce que l'annuaire tient (son poste, son service, son organisation, d'après son profil
  Teams ou son adresse), puis ce qu'elle a compris de ses derniers messages, chaque fait avec sa source et sa
  confiance ; une croix pour ceux d'un de tes comptes. Enfin ce que sa mémoire en garde et que tu lui as confié ou
  montré toi-même (ADR 0356) : « raconté par toi », « lu dans WhatsApp », et sa date ; sans croix.
- « Où vous vous croisez » : ses conversations Teams, son dernier mail dans chaque boîte, ses fils du téléphone,
  chacun vers son écran.
- Sur un téléphone, la liste puis la fiche, avec son retour.
- Le direct : le sujet `contacts` relit la liste et la fiche ouverte.
