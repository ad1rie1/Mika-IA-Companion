# Le plugin `phone` : les messages du téléphone

Les messages WhatsApp, Messenger et SMS de sa propriétaire, que l'application Android lit dans ses notifications, si
elle l'a permis. Elle les lit et prépare des réponses à sa place.

| | |
|---|---|
| Plugin | `plugins/phone/` (`phone_messages`, `phone_draft`) |
| Adaptateur | `adapters/push/` (Firebase, le message scellé) |
| Domaine | `app/domains/phone/` (`desk.py` : la porte de `/api/phone/inbox`) |
| Protocole | `docs/protocole-chat.md` (§ 5 bis) ; `docs/protocole-moi.md` (§ 5) |
| Décisions | 0120, 0224, 0299 |

## Les règles à ne pas casser

- **Un `phone.received` par message**, de la forme `memory.Relayed` : textes et noms en contenus, l'expéditeur sous
  une clé `phone:<empreinte>:<nom>` avec qui personne n'a de lien ; l'oublier l'efface, comme une clé `name:`.
- **La mémoire relit la conversation** (`memory.relayed`) : ce qu'elle en garde est confié par l'expéditeur et par
  la personne qui la lui montre ; une relecture en échec attend dans ses reprises (ADR 0224). Cette personne est
  de la conversation même quand elle n'y a rien écrit : son prénom la désigne, pas une mention à part (ADR 0345).
- **Ce n'est pas une section** : elle lit par `phone_messages`, en tête-à-tête avec la personne dont c'est le
  téléphone. Tout ce qui en vient est cité. Un réglage borne le nombre montré à la fois : quand elle en demande plus,
  la réponse dit combien de plus anciens restent de côté.
- **Le geste de la personne vaut accord** : la capacité `phone.send` envoie au téléphone la réponse préparée ; son
  sort revient (`phone.settled`), et sans geste à temps elle expire.
