# Mika · Teams — l'extension de navigateur

Elle fait lire à Mika tes conversations **Teams web** (discussions privées, groupes, canaux, réunions) et lui permet
d'y répondre. Elle regarde ce que le client web de Teams reçoit déjà et l'envoie au plugin Teams du serveur de Mika
(`backend/`) ; dans l'autre sens, elle reçoit ce que Mika a écrit et le pose dans Teams. Elle ne se connecte nulle
part en ton nom : elle n'utilise que ta session, dans l'onglet que tu as ouvert. ADR 0069, 0251.

Chrome, Edge et Chromium 120 ou plus récents (Manifest V3, JavaScript sans build). Firefox n'est pas pris en charge.

Ce README dit comment l'installer et la brancher, ce qui part où, ses limites ; le reste est dans ses fiches, à
n'ouvrir que pour le sujet qu'on touche. Ce que le serveur en fait : `backend/docs/moteur/plugins/teams.md`.

| Fiche | Ce qu'on y trouve |
|---|---|
| `docs/recevoir.md` | Ce que Mika reçoit : les messages et leurs lots (`POST /api/teams/inbox`), les réactions, les citations, les images, les profils et leurs photos ; ce qui est neuf, la pause, les exclusions |
| `docs/ecrire.md` | Ce que Mika écrit : la connexion en direct et le relevé, le brouillon et l'envoi, les trois voies d'envoi, les issues sûres ou douteuses, la citation |
| `docs/capter.md` | Comment elle capte (le worker de Teams, la base locale, le réseau), l'historique, les versions d'un message ; comment la page pose un texte ou rejoue un envoi ; le relais et le service |
| `docs/quand-teams-change.md` | Le diagnostic, quel fichier adapter quand Teams change, ce qui n'est éprouvé qu'à la main, ce que gardent les tests |

## Installer

Dans le chat Web de Mika, ouvre **Paramètres › Teams**. Si la liste est vide, choisis **Ajouter un compte Teams**.
Dans la console, l’opérateur peut aussi déclarer ce compte dans **Teams › Paramètres** et l’attribuer à son
propriétaire. Vérifie que Teams et le compte sont actifs. Utilise un profil de navigateur par compte Teams.

1. La prendre : dans le client web, Paramètres › Teams › ton compte › L'extension › **Télécharger** (un zip que le
   serveur fait depuis ce dossier, tel qu'il est déployé, ADR 0246), puis le décompresser ; ou, sur la machine du
   dépôt, ce dossier même (`frontend/ExtensionChromeTeams/`).
2. `chrome://extensions` → activer **Mode développeur** (en haut à droite).
3. **Charger l'extension non empaquetée** → choisir le dossier `mika-teams` décompressé (ou ce dossier-ci).
4. **Recharger l'onglet Teams** s'il était déjà ouvert : le script n'entre que dans une page chargée après.

**La mettre à jour** : décompresser le nouveau zip par-dessus, puis ↻ (Recharger) sur sa carte dans
`chrome://extensions`. Chrome relit sa fenêtre sur le disque à chaque ouverture mais garde son service d'arrière-plan
tant qu'on ne la recharge pas. La fenêtre voit l'écart (la version du `manifest.json` sur le disque n'est pas celle
que Chrome a chargée, ou le service répond « demande inconnue ») et propose **Recharger l'extension et l'onglet
Teams**.

Le zip emporte les fichiers du dossier tels qu'ils sont, sauf `tests/`, `node_modules/`, `package.json`,
`package-lock.json`, ce `README.md` et ses fiches `docs/` (`LEFT_OUT`,
`backend/src/mika/app/domains/teams/extension.py`) : un fichier qu'elle charge se range ailleurs.

## Brancher sur Mika

L’extension appelle `/api/teams/…` avec la **clé Teams** du compte (préfixe `mtk_`, ADR 0186).
Dans le chat Web, ouvre **Paramètres › Teams › ton compte › L’extension › Nouvelle clé**.
L’opérateur peut aussi passer par **Relations & échanges › Teams › Extension** dans la console.
Copie la clé dès sa création. Elle s’affiche une seule fois et remplace immédiatement la précédente.

En ligne de commande, arrête d’abord le moteur. Depuis `backend/`, remplace `principal` par le nom court
du compte déjà déclaré, puis relance le moteur une fois la clé copiée.

```bash
.venv/bin/python -m mika --data data/v2 teams key --compte principal
```

Avec systemd, utilise plutôt [l’environnement du service](../../backend/deploy/README.md#les-commandes-à-la-main)
et la commande `mika teams key --compte principal` pour écrire dans les bonnes données.

Dans la fenêtre de l'extension, colle l'adresse de Mika (`http://127.0.0.1:8001` par défaut) et la clé, puis
**Enregistrer** et **Tester**. « Tester » enregistre d'abord ce qu'on voit, puis relève la boîte d'envoi de Mika sans
rien y changer, et dit ce qu'il en est : la clé acceptée ou refusée, Teams coupé chez Mika, pas de plugin Teams à cette
adresse, l'accès que Chrome n'a pas donné, ou l'erreur réseau.

Si Mika est sur un autre ordinateur, utilise l’adresse HTTPS du serveur, par exemple `https://mika.example.org`.
Le mandataire doit relayer les requêtes `/api/teams/…`, y compris la WebSocket `/api/teams/live`.
Cette extension utilise la session de Teams Web. L’[inscription Microsoft pour le courrier et les agendas](../../backend/deploy/docs/microsoft.md)
ne sert pas à la connecter.

- La clé n'est jamais réaffichée (le champ dit seulement qu'elle est définie). Une clé refusée arrête tout envoi
  jusqu'à ce que les réglages changent.
- `http://` n'est accepté que pour cette machine (`127.0.0.1`, `localhost`, `[::1]`) ; ailleurs, `https://`, et une
  permission de plus que Chrome demande à l'enregistrement.
- En IPv6 : `http://[::1]:8001` vaut la machine locale si le serveur écoute en IPv6 (`serve --host ::1`, ou `::`) ;
  une IPv6 littérale s'écrit entre crochets (`https://[2001:db8::1]:8443`), mais le certificat d'un mandataire est
  celui de son nom : derrière Caddy, garder le nom. Un nom qui n'a qu'une adresse IPv6 ne répond que d'un réseau qui a
  l'IPv6 (sinon « Mika injoignable »).

Dans ses réglages encore : la **pause** (rien ne part, rien ne s'écrit), les **conversations exclues**, « Repartir de
maintenant », « Charger tout l'historique » et le « Diagnostic de l'onglet Teams ».

## Sa langue

Elle parle la langue de Mika, français ou anglais (`MIKA_LANGUAGE` sur le serveur, ADR 0381), pas celle du navigateur.
Mika la dit avec sa boîte d'envoi (`language`) ; l'extension la retient et change aussitôt. Avant la première réponse,
ou avec un serveur qui ne la dit pas encore, la langue du navigateur en tient lieu. La description que Chrome montre
dans `chrome://extensions` suit toujours le navigateur.

- **Un texte neuf s'écrit dans les deux langues** : `either("…", "…")` de `lib/language.js` dans le JavaScript, appelé
  au moment de dire (jamais dans une constante lue au chargement) ; deux éléments `lang="fr"` et `lang="en"` côte à
  côte dans `options.html` ; `_locales/` pour ce que Chrome montre lui-même.
- **`content/relay.js` a sa propre copie** d'`either` : Chrome n'injecte qu'une fois un même fichier dans un cadre.
- Les codes échangés entre ses scripts (« demande inconnue », les raisons d'écart) et les journaux techniques restent en
  français.

## Ce qui part où

- Le texte des messages va de l'onglet Teams au serveur de Mika (local par défaut). De là, quand elle les lit, il part
  chez le **fournisseur du modèle** qu'elle utilise, comme tout ce qu'elle lit.
- Le profil des personnes dont un message part va au même serveur, et leur photo de profil (64 px).
- Dans le navigateur, l'extension garde (`chrome.storage.local`) la clé, les messages en attente d'envoi, les
  identifiants déjà vus et leur dernière version (24 heures), les profils des personnes et l'empreinte de ceux déjà
  partis, l'empreinte des photos parties et à demander (jamais leurs octets), ce que Mika veut écrire et les dernières
  issues (« Effacer » les retire), et le modèle d'envoi par le worker de Teams (une commande sans texte, sans
  conversation, sans identifiant : ADR 0301). Ce modèle ne quitte jamais le navigateur. La langue de Mika aussi.
- L'authentification du service de chat de Teams ne quitte jamais l'onglet.
- Une conversation exclue ne quitte jamais le navigateur, ni ses messages, ni son nom.

Si c'est le Teams de ton travail, ce sont des échanges internes, et les messages de tes collègues, qui sortent de
l'entreprise vers un système personnel et vers un fournisseur de modèle ; et ce sont des messages écrits par une IA qui
partent en ton nom. Vérifie ce que la charte informatique en dit.

## La connexion en direct

Tant qu'un onglet Teams est ouvert, l'extension tient une WebSocket sur `/api/teams/live` (ADR 0251). Elle s'y
présente par un premier message de type `hello`, sa clé dans le champ `key` ; Mika lui pousse alors ces deux trames :

- `{"type": "outbox", "items": […], "language": "fr"}` — sa boîte d'envoi, aussitôt puis à chaque changement ; les
  éléments tels que les rend `GET /api/teams/outbox`, et la langue de Mika (`fr` ou `en`) ;
- `{"type": "ping"}` — un signe de vie, quand rien ne change.

Les codes de fermeture, le relevé qui sert de filet et les issues rendues en HTTP : `docs/ecrire.md`.

## Ses limites

- **Ce qui est neuf seulement** : rien d'avant l'installation, ni de plus de 24 heures, sauf « Charger tout
  l'historique » pour une première mise en service.
- **L'envoi sans ouvrir la conversation** passe par le worker de Teams, son fonctionnement interne, que Microsoft
  change sans prévenir : une mise à jour peut le casser. Il a été sondé à la main ; il ne vaut que pour un tête-à-tête
  ou un groupe (pas un canal, pas une réunion) ; il faut qu'un message soit parti une fois de la page depuis
  l'installation pour qu'il apprenne son modèle. Sinon, tout part par la zone de saisie, la conversation ouverte.
- Les sélecteurs de la zone de saisie et du bouton « Envoyer », et la requête au service de chat, sont à recalibrer si
  Teams change : `docs/quand-teams-change.md`.
- Les images de groupe (la photo d'un groupe) ne partent pas.

## Tests

```bash
cd frontend/ExtensionChromeTeams && npm test     # node --test, sans dépendance
```

Ce que garde chaque fichier de `tests/` : `docs/quand-teams-change.md`.
