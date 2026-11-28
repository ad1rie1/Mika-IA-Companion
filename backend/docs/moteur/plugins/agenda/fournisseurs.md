# L'agenda : le port, la base et les fournisseurs

Comment un agenda se lit, se range et s'écrit chez chaque fournisseur. La fiche d'entrée :
`docs/moteur/plugins/agenda.md`.

| | |
|---|---|
| Port | `ports/agenda.py` (`AgendaPort`, `CalendarProvider`, les fonctions pures des séries) |
| Base | `adapters/agenda/store.py` (`AgendaStore`, `agenda.db`) |
| Synchronisation | `plugins/agenda/sync.py` (le processus `agenda.sync`) |
| iCalendar | `adapters/agenda/ics.py` |
| Réseau | `adapters/agenda/http.py` (`Web`) ; `adapters/agenda/cloud.py` (`Api`, Google et Graph) |
| Fournisseurs | `adapters/agenda/system.py`, `ical.py`, `caldav.py`, `google.py`, `graph.py` |
| Connexions | `adapters/agenda/oauth.py`, sur `adapters/signin/` |
| Décisions | 0166, 0238, 0308, 0309, 0318 |

## Les règles à ne pas casser

- **Après une écriture chez un fournisseur**, réussie ou refusée (un conflit, un événement disparu), la copie se relit
  aussitôt (`sync.reread`).
- **Une seule lecture et une seule écriture d'iCalendar** (`ics.py`), partagées par iCal et CalDAV. Écrire une
  ressource, c'est la relire chez le fournisseur et la changer sur place (`Resource`), en gardant ce qu'on n'y touche
  pas.
- **Le mot de passe ne part que vers l'hôte du compte** ou un hôte de son domaine (iCloud). Une redirection qui quitte
  l'hôte ne mène qu'à une machine publique (`adapters/addresses.py`). Pour qui n'est pas opératrice, l'hôte est
  vérifié (Internet seulement, `app/me/hosts.py`), à chaque requête.
- **Google et Graph : leurs hôtes seulement** ; un lien qu'une réponse donnerait ailleurs n'est pas suivi.
- **Toute panne se dit en mots** sur le compte (`AgendaError`, `failure_words`) ; l'adresse d'un abonnement n'entre
  ni dans la base ni dans une erreur.
- **« Celui-ci et les suivants »** : la suite s'écrit d'abord, et se retire si la coupe échoue. Une invitation ne se
  modifie que chez qui l'organise ; la supprimer la refuse.
- **Développer une série est borné**, quels que soient le début et la règle (`occurrences`, `expand`).
- **Deux défauts connus** (ADR 0309) : un serveur CalDAV qui ne rend pas d'ETag est écrit sans `If-Match` (la RFC en
  attend un) ; « Modifier » une proposition d'ajout pendant qu'on l'accepte ailleurs peut écrire deux fois chez le
  fournisseur (`actions._adopt` écrit avant que `still_pending` tranche : il faudrait réserver la proposition avant
  d'écrire).

## Le port et la base

- Un agenda a sa clé `<compte>~<clé courte>` (`calendar_key`) : l'identifiant du fournisseur s'il est court et sage,
  sinon son empreinte, jamais une adresse.
- Un événement a une période (`Span` : des instants UTC et le nom de son fuseau ; une journée entière à minuit UTC
  de ses dates, la fin exclue). Une série porte sa règle (`Recurrence`, RFC 5545) ; une occurrence changée est une
  exception.
- Ce qu'une synchronisation rapporte entre par `apply` : un delta, ou un lot complet qui retire ce qu'il ne nomme
  plus dans la fenêtre. `period` rend une période sur plusieurs agendas, sans ce que le compte a refusé.
- Un agenda branché peut prendre un nom à lui (`rename`), qu'une synchronisation ne touche pas.
- Chaque écriture se dit aux écrans en direct, une fois validée (ADR 0308, le sujet `agenda` de `ports/changes.py`).
- L'historique de la synchronisation (`note_sync`) garde ce qui a changé quelque chose, ni titre ni adresse.

## La synchronisation

- `agenda.sync` relit chaque compte branché à la cadence de sa sorte, dans une fenêtre autour d'aujourd'hui, depuis
  le curseur de chaque agenda suivi. Une panne recule ; un compte retiré emporte sa copie. Le système n'a rien à
  relire. Cadences et bornes sont des paramètres du plugin.
- « Synchroniser maintenant » est `agenda.sync_asked`, qui réveille `agenda.sync`.

## Les fournisseurs

- **Système** (`SystemProvider`) : ses événements font foi. Une invitation entre personnes qui ont un compte arrive
  en copie dans « Mon agenda » de l'invitée, sans e-mail ; les copies se déduisent des lignes de l'organisatrice,
  dans la même écriture.
- **Abonnement iCal** (`IcalProvider`) : en lecture seule, un agenda par adresse ; un fichier trop gros n'est pas lu
  et la copie d'avant reste.
- **CalDAV** (`CalDavProvider`) : la découverte, puis `sync-collection` ou les ETag ; les écritures avec `If-Match` sur
  l'ETag lu. Un serveur qui ne transmet pas les réponses (Radicale) les refuse en mots. Les aides par service :
  `SERVICES`.
- **Google** (`GoogleProvider`, l'API Calendar v3) : une série est une ligne, une exception la sienne.
- **Microsoft** (`MicrosoftProvider`, Graph) : une vue rend les occurrences, jamais la série ; chaque occurrence est
  une ligne. Graph ne garde qu'un rappel, une notification.
- Pour Google et Microsoft, un lien de visio donné va dans la description.

## Les connexions de Google et de Microsoft (ADR 0166, 0238, 0318)

- `microsoft_signin` et `google_signin`, sur les moteurs du cadre (`adapters/signin/`). Le jeton de renouvellement
  est scellé dans les réglages, à part des comptes, par compte et par sorte (`AgendaSettings.agenda_grant`) ; il part
  avec son compte. Une connexion révoquée laisse le compte à reconnecter (`SignInNeeded`).
- **Microsoft** : le code d'appareil du cadre, un jeton à part de celui d'une boîte IMAP, par l'application de
  l'instance (`app/connections.py`, partagée avec le courrier) ou celle que le compte déclare.
- **Google** : OAuth 2 avec PKCE (Google refuse le code d'appareil pour l'agenda), par l'application Google du
  serveur (`mika agenda google`) ; sans elle, brancher Google est refusé en mots.
- Le parcours Google a deux temps : `start` rend l'adresse de consentement ; `finish` prend l'adresse collée ou son
  code, vérifie le `state` et qui finit. Un client « Application Web » revient de lui-même (`RETURN_PATH`).
