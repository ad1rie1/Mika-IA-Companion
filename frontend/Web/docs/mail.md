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
  le remontre pas (`format.ts::keptRows`) ; ce que le serveur refuse revient.
- **Une boîte qui n'est plus à toi** ramène à « Toutes les réceptions », sans « Introuvable ».
- **Une sélection cochée retient la relecture de la liste** : ce qu'on a coché ne bouge pas sous les doigts.

## Lire et ranger

- Les boîtes et leurs dossiers, chacune avec son non-lu (une boîte partagée le dit à côté de son niveau) ; « Toutes
  les réceptions », Suivis, Envoyés, « Ses brouillons », « Réponse attendue » (ce qu'elle juge appeler une réponse).
- La liste : la recherche, les filtres, dont « Où Mika est passée » ; sur chaque ligne, ce que son tri en a fait (le
  champ `triage`, ADR 0240).
- La liseuse : ce qu'elle en sait, le mail, ses pièces ; elle se ferme quand la vue ne montre plus ce qu'elle lit. Un
  mail se marque lu à l'ouverture selon `read_on_open`.
- Ranger un mail ou la sélection : archiver, suivre, déplacer dans un dossier, corbeille (Suppr : la sélection, sinon
  le mail ouvert).

## Écrire

- Nouveau message, réponse, transfert : les destinataires proposés depuis ses correspondants, une copie cachée, des
  pièces jointes bornées en taille (ADR 0214).
- **« Préremplir avec Mika »** (ADR 0306, 0308) : elle s'y met tout de suite ; où elle en est se suit sur une ligne de
  « Ce qu'elle en sait », relue par `GET …/mail/work` à chaque étape poussée (`mika/work.ts`).
- **« Corriger »** (ADR 0307, `shared/compose.ts::correctField`) : les fautes, sans changer les mots ; le texte
  corrigé remplace le tien, « Annuler » dans le toast ; éteint tant qu'aucun modèle ne corrige (`correct` de
  `GET /api/moi`).
- `#mail/messages/ecrire/<adresse>[/<nom>]` ouvre un mail nouveau, le destinataire posé (« Écrire » de Contacts).

## Ses brouillons et ses correspondants

- Envoyer, retoucher, refuser ; une réponse à un mail : « Lui demander de le reprendre », « Le reprendre dans ta
  réponse ». `#mail/messages/brouillon/<id>` ouvre le brouillon même. La pastille ne compte que ses brouillons qui
  attendent ta décision, dans tes boîtes.
- Ses correspondants sont dans Contacts (ADR 0298) : l'ancien `#mail/contacts` y mène. Ils gardent leurs initiales :
  l'API du courrier ne dit pas leur photo de Teams (ADR 0300).

## Les réglages (Paramètres › Comptes mail, `settings.ts`)

- Une fiche par boîte, en sous-onglets : la boîte, la connexion, ce que Mika en fait (ses consignes de tri, ADR 0243 ;
  « Tout garder en local », ADR 0249 ; comment part ce qu'elle y prépare, ADR 0207), le partage. Celles qu'on te
  partage, en lecture.
- Ajouter une boîte par mot de passe ou par un compte Microsoft et son code d'appareil (ADR 0166), la tester, la
  relever, la retirer. La connexion Microsoft est la seule lecture qui garde son rythme : elle attend Microsoft, que
  rien du journal ne dit (`settings.ts::watchSignin`).
