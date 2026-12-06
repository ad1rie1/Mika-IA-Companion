# Le plugin `agenda` : les agendas

Les agendas de chacun : celui du système, et ceux qu'on branche (Google Agenda, Outlook.com / Microsoft 365, CalDAV,
un abonnement iCal), chacun à quelqu'un, partagés agenda par agenda. Elle les lit, y écrit sur accord, rappelle les
rendez-vous et prépare les réponses aux invitations.

| | |
|---|---|
| Plugin | `plugins/agenda/` (`sync.py`, `rights.py`, `tools.py`, `prompt.py`, `watch.py`, `remind.py`, `tasks.py`, `actions.py`, `when.py`) |
| Port | `ports/agenda.py` (`AgendaPort`, `CalendarProvider`, `AgendaDesk`) |
| Adaptateur | `adapters/agenda/` (la base `agenda.db`, les fournisseurs) |
| Domaine | `app/domains/agenda/` (réglages, `her.py`, API par personne, console) |
| Protocole | `docs/protocole-moi.md` (§ 13) ; la console : `docs/console-carte.md` |
| Décisions | 0166, 0199, 0238, 0308, 0309, 0316, 0318, 0328 |

## Les règles à ne pas casser

- **Le monde, pas sa vie.** Les événements vivent dans `agenda.db`, hors du journal : ceux du système y font foi,
  ceux d'un fournisseur en sont la copie, que `agenda.sync` tient à jour. Au journal, ce qu'elle a proposé d'écrire
  va en contenus (`agenda.written`) ; ses rappels et ses invitations n'y portent ni titre ni lieu.
- **Un compte est à quelqu'un** (`owner_of`, la règle de `vocab/ownership.py`). Chaque personne qui a un compte a le
  sien dans le système sans rien faire (`system_account`), avec « Mon agenda ».
- **Écrire est une capacité** (`agenda.write`), après le commit. L'empreinte de l'aperçu porte l'état de l'événement :
  changé ailleurs, l'accord est refusé.
- **Répondre à une invitation est toujours sur l'accord de la personne invitée**, quoi que dise le tableau.
- **Un événement privé d'une autre personne se lit « Occupé »** (`ports.agenda.masked`), pour ses outils comme pour la
  console.
- **La marque de Mika ne part jamais chez un fournisseur** : elle reste dans la copie, même quand le fournisseur
  redit l'événement sans elle.
- **Rien n'est gardé tel quel** (`Event.raw` reste vide) : une adresse oubliée n'y survivrait pas.
- **Ses paramètres sont journalisés** (`AgendaConfig.params`) : à qui, la sorte, les partages, les rappels ; jamais
  un identifiant ni une adresse.
- **Le temps qu'ils lisent et disent est dans `plugins/agenda/when.py`, pur** ; `midnight` est la seule écriture de
  minuit local, que tout le reste lit. Ce que dure un rendez-vous au plus y est écrit une fois (`TIMED_DAYS`,
  `WHOLE_DAYS`) : ses outils et les gestes de l'écran le lisent, elle n'écrit pas moins long que la personne.

## Les sous-fiches

| Fiche | Ce qu'elle dit |
|---|---|
| `docs/moteur/plugins/agenda/fournisseurs.md` | Le port, la base, la synchronisation, iCalendar, les fournisseurs (Système, iCal, CalDAV, Google, Microsoft) et leurs connexions |
| `docs/moteur/plugins/agenda/droits.md` | Le tableau de droits de chaque agenda, ses outils, écrire, ce qu'elle en sait en parlant |
| `docs/moteur/plugins/agenda/d-elle-meme.md` | Ce qu'elle voit venir : les rappels, les invitations préparées, ce qui tombe |

## Les réglages

- Les comptes et leurs agendas (`adapters/agenda/config.py`, rangés par `app/domains/agenda/settings.py`, mot de
  passe et adresse d'un abonnement scellés) : à qui, la sorte, comment le joindre ; par agenda sa couleur, s'il est
  masqué (Mika ne s'en sert plus), le rappel de Mika, s'il est suivi, ses partages. Le nom donné dans Mika et à quoi
  il sert (écrit pour elle, ADR 0328) vivent dans `agenda.db`, hors des réglages : une synchronisation n'y touche pas.
- Les fournisseurs relisent les réglages à chaque usage (le port `agenda_providers`, câblé par
  `app/domains/agenda/wiring.py`).
- Ce qui change les réglages depuis la console passe par le port `agenda_desk` (`app/domains/agenda/store.py`).

## L'oubli

- `AgendaStore.forget` : une adresse (`mail:<adresse>`) ou une personne part des participantes ; un événement qu'elle
  organisait garde son créneau, vidé (`ports.agenda.blanked` : « Occupé »).
- Jamais dans l'agenda d'un compte à elle, qui part avec son compte. L'empreinte de l'adresse et l'instant de l'oubli
  restent : une synchronisation ne la ramène pas.

## « L'agenda de Mika »

- `app/domains/agenda/her.py::her_agenda` : ses promesses datées, les moments de la vie des gens et ce qu'elle voit
  venir, lus dans sa mémoire par sa porte, rendus comme des événements, sans copie.
- Pour une personne, seulement ce qui la concerne et qu'elle a confié elle-même, rien de secret, chaque élément passé
  au verdict de sa mémoire (`vocab.lineage.admits`). Pour la console, tout, avec à qui.
- L'API par personne (`app/domains/agenda/api.py`) et la console le lisent ; son nom est `title_of`.

## Pour une personne, dans la console

- **Ses gestes** (`plugins/agenda/actions.py`, appelés par `app/domains/agenda/api.py` et
  `app/domains/agenda/account_settings.py`) : créer, modifier, dupliquer, répondre, renommer, dire à quoi sert un
  agenda, synchroniser… au nom de
  qui agit, chacun relisant ce qu'elle a de l'agenda (le sien, ou un partage encore ouvert). « Mika te le rappelle »,
  à quoi il sert et répondre à une invitation privée restent au propriétaire.
- Ajouter soi-même ce que Mika proposait s'écrit `agenda.written` (`edited`) et retire la proposition.
- **La console** (`plugins/agenda/inspect/views.py`, ses dessins dans `app/domains/agenda/console/`) : un opérateur
  agit sur la fiche d'un compte (`agenda.relire`, `reconnecter`, `finir_google`, `deconnecter`, `retirer`) ; aucune
  action n'y écrit dans un agenda.
- Un événement privé s'y lit « Occupé · privé » pour qui n'en est pas propriétaire : la console pose qui regarde
  (`kernel.inspect.VIEWER`), que `views.sees_private` compare au propriétaire. « À toi » est à ses propriétaires, pas
  à tout opérateur.
