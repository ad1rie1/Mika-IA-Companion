# § 5. Notifier

Quand un client notifie une parole de Mika, et ce que le serveur pousse par Firebase au téléphone fermé (ADR 0077).
Le code fait foi dans `adapters/web/push.py` (`wanted` : la règle ; `MobilePush`) et `adapters/push/seal.py` (le
chiffré, ses clairs) ; l'inscription du téléphone : `POST /auth/push` (§ 1 de `docs/protocole-chat.md`).

## Les règles à ne pas casser

- **Une parole ne se notifie que dans le fil** : une `speech` adressée à la personne, avec un `message_id` et du
  texte. Jamais une pensée à voix haute, un texte de repli, ni le sort d'une question.
- **Pas la réponse à une question posée d'un autre appareil** : on la lit là où on l'a posée. Posée du téléphone (une
  réponse depuis la notification, connexion refermée depuis), elle revient en notification.
- **Dédoublonne par `id`** : une même parole peut arriver par la connexion et par Firebase, qui ne garantit pas
  l'ordre (ne compare pas à un « dernier notifié »).
- **Une parole reçue par Firebase n'entre pas dans le fil** avant le prochain `sync` : l'y insérer avec son `id`
  ferait passer le curseur devant des messages jamais reçus.

## Par la connexion

L'application ouverte, ou quittée depuis peu, notifie une `speech` (ou une ligne `assistant` d'un rattrapage) quand
elle n'est pas au premier plan, que `voice_persona` vaut `speaking`, que `message_id` n'est pas nul, que le texte
n'est pas vide, que l'identifiant dépasse le dernier lu ou notifié, et que le `client_msg_id` n'est pas celui d'un
autre appareil. Le tout premier fil reçu (curseur à zéro) ne se notifie pas ; un rattrapage, une seule notification.

## Par Firebase

Chaque parole part à chaque téléphone inscrit du compte qui ne la regarde pas par une connexion vivante (à l'écran,
`here`, une trame reçue depuis moins de 45 s : un peu plus de deux pings, § 2). Avec un jeton `mobile` vivant, elle
peut aussi écrire la première quand tu n'es devant aucun écran (un rappel échu, une prise de nouvelles) ; ses
retenues valent toujours (pas de harcèlement, pas la nuit hors rappel).

Un message Firebase de **données**, de priorité haute :

```json
{"v": "1", "n": "<nonce, base64>", "c": "<chiffré, base64>"}
```

`c` : le clair chiffré en AES-256-GCM avec la clé du téléphone, le nonce `n` (12 octets) et les données associées
`fr.qwartz.mika/push/v1` (l'étiquette de 16 octets à la fin, comme en Java). Une autre `v`, un chiffré qui ne s'ouvre
pas, un `t` inconnu : rien n'est montré.

**Une parole** — `{"t": "speech", "id": 4242, "text": "Tu es rentrée ?", "ts": 1791000000000, "files": 0}` : `id`,
sa place dans le fil (la connexion a pu l'apporter d'abord) ; `text` sans jetons de voix, coupé (« … ») pour tenir dans
Firebase ; `ts` en ms ; `files`, le nombre de fichiers joints, à télécharger une fois connecté.

## Une réponse qu'elle propose (ADR 0120)

Une réponse qu'elle propose d'envoyer à ta place dans WhatsApp ou Messages (§ 5 bis) part à **chaque** téléphone
inscrit, l'application ouverte ou non :

```json
{"t": "phone_draft", "id": 1234, "app": "whatsapp", "thread": "<clé de conversation du téléphone>",
 "to": "Léa", "text": "Oui, j'arrive vers 20 h !", "exp": 1791007200000, "ts": 1791000000000}
```

- `id` : la proposition, à rendre dans `POST /api/phone/settled` (`docs/protocole-chat/telephone.md`).
- `thread` : la clé opaque que le téléphone a donnée à la conversation (il y retrouve l'action « Répondre » de la
  notification) ; `exp` : passé cet instant (ms), ne la montre plus ; `text` est coupé pour tenir dans Firebase.
- Montre-la comme une demande d'autorisation (« Envoyer », « Écrire autre chose », « Ignorer ») : rien ne part sans
  ton geste.
