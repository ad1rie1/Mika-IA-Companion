# L'écran Mail : tes boîtes et ce qu'elle en fait

Tes boîtes et celles qu'on te partage, la liste et la liseuse, ce que son tri en a fait, ses brouillons ; écrire,
répondre, ranger. Ses réglages (Comptes mail) s'écrivent ici et se montrent dans Paramètres.

| | |
|---|---|
| Code | `src/screens/mail/` : `mail.ts` (l'état, les gestes), `markup.ts` (le rendu), `compose.ts` (écrire), `live.ts` (ce que le direct fait relire), `format.ts` ; ses réglages : `settings.ts`, `words.ts` |
| Partagé | `shared/compose.ts` (le compte d'un texte borné, « Corriger »), `shared/recipients.ts`, `shared/sendrules.ts`, `mika/work.ts` |
| API | `src/api/mail.ts` |
| Protocole | `backend/docs/protocole-moi/mail.md` (§ 3) et ses sous-fiches `lire.md`, `ecrire.md` ; les réglages : `backend/docs/protocole-moi/parametres.md` |
| Maquette | `maquette/ecrans/mail.js` |
| Décisions | 0166, 0169, 0187, 0191, 0200, 0207, 0214, 0240, 0243, 0249, 0298, 0300, 0302, 0306, 0307, 0308 |

## Les règles à ne pas casser

- **Une boîte qu'on ne fait que lire reste hors de « Toutes les réceptions » et de la pastille** (ADR 0200).
- **Le mail HTML s'affiche dans un cadre isolé** (`iframe` en `sandbox`, sans référent, ADR 0169) ; ses images
  distantes ne viennent que sur demande.
- **Un brouillon d'elle se relit ici, exactement tel qu'il partira** (ADR 0191) : le chat n'en montre qu'un lien.
- **Ranger se voit aussitôt** (ADR 0302) : un mail rangé quitte la liste, et une lecture qui ne le sait pas encore ne
  le remontre pas (`format.ts::keptRows`) ; ce que le serveur refuse revient. Les Suivis et « Réponse attendue »
  traversent les dossiers (`markup.ts::spansFolders`) : un mail rangé ailleurs y reste, sa ligne ne part pas.
- **Ce qu'on écrit ne se perd pas sans qu'on l'ait voulu.** La fenêtre d'un mail commencé demande avant de se fermer
  (Échap, le fond, « Annuler ») ; fermée pendant l'envoi, elle revient s'il est refusé. Un repeint du direct garde un
  destinataire à moitié tapé. Quitter la page avec un mail commencé ou un envoi en route, le navigateur demande.
- **Un envoi garde sa clé tant qu'on ne sait pas s'il est parti** (une coupure, un 5xx) : le redire ne le refait pas.
  Elle est neuve après un refus (4xx, `format.ts::refusedForSure`), qui la consomme côté serveur, et dès que ce qui part
  change (`SendKey`) : retouché, c'est un autre mail, qui part au lieu d'un « déjà envoyé ».
- **Une entrée qui n'est pas une adresse se dit et bloque l'envoi**, jamais écartée en silence
  (`shared/people.ts::splitAddresses`). Au plus 100 adresses par champ : au-delà, rien ne part.
- **Une boîte qui n'est plus à toi** ramène à « Toutes les réceptions », sans « Introuvable ».
- **Une sélection cochée retient la relecture de la liste** : ce qu'on a coché ne bouge pas sous les doigts.

## Lire et ranger

- Les boîtes et leurs dossiers, chacune avec son non-lu (une boîte partagée le dit à côté de son niveau) ; « Toutes
  les réceptions », Suivis, Envoyés, « Ses brouillons », « Réponse attendue » (ce qu'elle juge appeler une réponse).
- La liste : la recherche, les filtres, dont « Où Mika est passée » ; sur chaque ligne, ce que son tri en a fait (le
  champ `triage`, ADR 0240).
- La liseuse : ce qu'elle en sait, le mail, ses pièces ; elle se ferme quand la vue ne montre plus ce qu'elle lit, ou
  quand le serveur dit que le mail n'est plus là (le toast le dit ; une réponse commencée la garde ouverte). Un mail se
  marque lu à l'ouverture selon `read_on_open` (dès qu'il s'ouvre par défaut, ADR 0349), seulement sous tes yeux : l'onglet caché, le délai reprend au retour.
- Un cadre HTML qui ne se sert pas (une erreur, le serveur injoignable) laisse place au texte du mail. Un lien
  `mailto:` du cadre ouvre la fenêtre d'écriture d'ici, quand le cadre est de la même origine que la page (d'une
  autre, il ne s'écoute pas : le navigateur le suit).
- Ranger un mail ou la sélection : archiver, suivre, déplacer dans un dossier, corbeille (Suppr : la sélection, sinon
  le mail ouvert), sauf dans la corbeille même.
- La recherche de la liste ne voit que ce qui est gardé ici ; Mika, elle, cherche aussi sur le serveur (ADR 0249).

## Écrire

- Nouveau message, réponse, transfert : les destinataires proposés depuis ses correspondants, une copie cachée, des
  pièces jointes bornées en taille (ADR 0214). « De » montre ce que la boîte annonce pour ce qu'on écrit soi-même
  (`from` de la boîte, quelle que soit sa voix ; à défaut, son adresse) ; ce qui part par un brouillon d'elle (le
  retoucher, ta réponse qui le reprend sans pièce ni copie cachée), sa voix (`draftSender` : son `from`, sinon son
  aperçu). Un mail trop lourd pour le serveur (413) dit ses bornes.
- **« Préremplir avec Mika »** (ADR 0306, 0308) : elle s'y met tout de suite ; où elle en est se suit sur une ligne de
  « Ce qu'elle en sait », relue par `GET …/mail/work` à chaque étape poussée (`mika/work.ts`).
- **« Corriger »** (ADR 0307, `shared/compose.ts::correctField`) : les fautes, sans changer les mots ; le texte
  corrigé remplace le tien, « Annuler » dans le toast ; éteint tant qu'aucun modèle ne corrige (`correct` de
  `GET /api/moi`).
- `#mail/messages/ecrire/<adresse>[/<nom>]` ouvre un mail nouveau, le destinataire posé (« Écrire » de Contacts).

## Ses brouillons et ses correspondants

- Envoyer (le bouton attend pendant l'envoi), retoucher, refuser ; une réponse à un mail : « Lui demander de le reprendre », « Le reprendre dans ta
  réponse ». `#mail/messages/brouillon/<id>` ouvre le brouillon même. La pastille ne compte que ses brouillons qui
  attendent ta décision, dans tes boîtes.
- Ses correspondants sont dans Contacts (ADR 0298) : l'ancien `#mail/contacts` y mène. Ils gardent leurs initiales :
  l'API du courrier ne dit pas leur photo de Teams (ADR 0300).

## Les réglages (Paramètres › Comptes mail, `settings.ts`)

- Une fiche par boîte, en sous-onglets : la boîte, la connexion, ce que Mika en fait (ses consignes de tri, ADR 0243 ;
  « Tout garder en local », ADR 0249 ; comment part ce qu'elle y prépare, ADR 0207), le partage. Celles qu'on te
  partage, en lecture.
- Ajouter une boîte par mot de passe ou par un compte Microsoft et son code d'appareil (ADR 0166), la tester, la
  relever, la retirer. Les préréglages de Gmail, Microsoft et DavMail décochent « Copier les envois dans Envoyés » :
  leur serveur le fait déjà. « Ton nom » se montre quelle que soit sa voix : ce que tu écris part sous ce nom (vide :
  l'adresse seule), la voix ne règle que ce qu'elle écrit (ADR 0339). La connexion Microsoft est la seule lecture qui garde son rythme : elle attend Microsoft, que
  rien du journal ne dit (`settings.ts::watchSignin`).
