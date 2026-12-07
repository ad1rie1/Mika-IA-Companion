# La faculté `attachments` : ce qu'on lui envoie

Photos, documents, vocaux reçus en conversation : gardés, lus de près en fond (une photo décrite, tout le texte d'un
document, la transcription d'un vocal : `attachments.kept`), reliés à ce qu'elle sait. Un PDF qu'elle lit sur le web
y entre aussi, comme une pièce **trouvée** (`mcp.fetched`, ADR 0347).

| | |
|---|---|
| Faculté | `faculties/attachments/` |
| Ports | `ports/preprocess.py` (perçus au bord) ; `attachments` (les octets) |
| Outils | `attachments_search`, `attachment_open`, `attachment_link` ; `attachment_to_bench` (dans la famille de l'établi, ADR 0335) |
| Décisions | 0106, 0205, 0215, 0312, 0335, 0347 |

## Les règles à ne pas casser

- **Un lien n'est pas une source** : la relecture de la mémoire désigne les pièces d'où vient un souvenir (`pieces`,
  en plus des messages) ; elle en relie aussi elle-même (`attachments.linked`).
- **Ses outils ne rouvrent une pièce que devant qui le verdict de sa mémoire le permet.**
- **La même pièce renvoyée par la même adresse n'en fait qu'une** (`file_id` : l'adresse et l'empreinte des octets).
- **La personne reprend sa copie dès que ses octets sont gardés** (`GET /files/<id>`, ADR 0215, 0312), sans attendre
  la lecture de près.
- Un opérateur en retire une à l'unité (action `attachments.retirer`, ADR 0205) : le même `attachments.expired` que la
  rétention ; les octets s'effacent, la ligne, sa lecture et ses liens restent.
- **Une pièce trouvée** (ADR 0347) est émise par le plugin `mcp`, qui a lu le PDF : son texte est déjà extrait, rien ne
  la relit en fond. Elle est à la personne pour qui elle l'a lu (vide : à elle, au travail), garde son adresse
  (`source`) et n'est jamais « ce que la personne t'a envoyé ». Le réglage du texte gardé se lit par le fait
  `attachments.text_max`.
