# Le plugin `bastion` : ce que Mika fait sur les machines

Ce que Mika fait des machines de chacun : les connaître à son niveau, y lancer une commande, lire ou écrire un fichier,
rebondir sur la session ouverte d'une personne, proposer des procédures — sur l'accord du propriétaire quand il le
faut, sans jamais voir un secret. Le socle (la base, le client SSH, le masque, l'enregistreur) a sa fiche :
`docs/moteur/bastion.md`.

| | |
|---|---|
| Plugin | `plugins/bastion/` (`rights.py` : droits ; `tools.py`, `terminal_tools.py` : outils ; `presence.py` : son fil ; `cards.py` : ses capacités, leurs cartes, qui a accordé ; `relays.py`, `measures.py`, `exchanges.py` : un relais ; `actions.py` : ce que décide le propriétaire ; `schedule.py` : les procédures à leur heure ; `prompt.py` : ses sections ; `inspect*.py` : ses vues, l'opérateur) |
| Contrat | `contracts/bastion.py` (`BastionRule`, `RIGHTS_SORT`, les capacités `bastion.run`, `bastion.sensitive`, `bastion.propose`, `bastion.measure`, `bastion.exchange`, `GRANT_CHOICE`, `OP_TYPE`, `decider_key`, les événements `bastion.acted`, `bastion.granted`, `bastion.scheduled`, `bastion.strand_bound`, `DONE_REASON`) |
| Ports | `ports/bastion.py` (`BastionPort`, `BastionHands`, `Order`, `Outcome`, `OpenSessions`, `Screen`, `Typed`), `ports/exchanges.py` |
| Domaine | `app/domains/bastion/` (`hands.py` : ses mains ; `sessions.py` : le registre des sessions ouvertes ; `port.py` : qui décide, « Accorder 30 min » ; `options.py` : ses réglages d'exploitation ; `settings.py` : les tableaux de la sorte `serveurs` ; `wiring.py` : câblage, entretien, ce que le plugin reçoit des réglages ; `console/` : Outils › Serveurs, `docs/console/outils/serveurs.md`) |
| Décisions | 0165, 0311, 0316, 0331, 0332, 0333, 0334, 0342, 0343, 0344, 0392, 0394, 0395 |

Ses outils (le paquet `bastion`, en tête-à-tête) : `server_list` (ses machines, les sessions ouvertes de la personne
où elle peut rebondir), `server_run` (une commande ; deux minutes par défaut, `background` pour une longue, relue
ensuite dans l'historique), `server_read`, `server_write` et `server_edit` (SFTP), `server_procedure` (lancer une
procédure validée), `server_propose` (proposer ou changer une procédure), `server_history` (l'historique d'une
machine, cité par numéros). Dans le fil d'une machine (ADR 0343) : `terminal_read` (l'écran de la personne) et
`terminal_type` (taper dans son shell). Par un relais de la personne (ADR 0392) : `relay_ping` et `relay_scan`,
`relay_http` et `relay_talk` (ADR 0395 : une requête, un dialogue écrit d'avance).
Les fichiers ont la forme commune (ADR 0344), et c'est l'exécutant, qui a le fichier entier, qui la fait :
`server_read` découpe la plage demandée en lignes entières dans la place d'une sortie, en-tête compris (la session
garde ce qu'elle a lu, jamais coupé au milieu) ; `server_edit` est une écriture qui porte ses retouches au lieu d'un
contenu (la carte les montre, l'empreinte les compte) : le fichier est relu, retouché tout ou rien, puis récrit,
l'ancien gardé à côté. Un fragment cherché ne porte jamais une référence au coffre.

## Les règles à ne pas casser

- **Aucun secret ici** (ADR 0311, 0332). Ni un événement, ni un fait, ni ce qu'un outil rend, ni une carte ne porte
  une valeur, ni la sortie entière d'une commande. Une commande cite le coffre par `⟦coffre:<clé>⟧` ; le plugin n'ouvre
  rien (`test_vault_unseal_stays_out`). `bastion.acted` porte un résumé borné (la commande telle qu'écrite, masquée,
  son code) ; la sortie reste dans la base, masquée et bornée, et dans l'écran enregistré : sa section l'y relit. Ce
  qu'elle garde d'une machine se lit donc de son niveau (`kept_of`) : là où elle agit, ses actes en résumé, un
  souvenir personnel ; ailleurs, rien. Ce n'est pas un réglage.
- **Ses mains ouvrent au dernier moment, après le commit** (`hands.py`) : l'identifiant et le secret du compte, lus
  dans son entrée du coffre juste avant de se connecter (ADR 0342 : la base n'en garde qu'un reflet, que
  `Hands.follow_vault` recopie à chaque écriture du coffre ; un identifiant changé que personne n'a revu ne la fait
  pas partir), chaque référence juste avant d'envoyer, relues à leur niveau à ce moment-là. Le masque de ce qui revient
  couvre les valeurs envoyées, les secrets de tous les comptes de la machine et de ses rebonds, et le coffre de la
  personne pour qui elle agit et du propriétaire, anciennes versions comprises (un fichier relu peut rendre ce qu'une
  autre fois y a écrit). Ce qu'elle relit de la base (l'historique, sa section, ce qui est revenu) repasse par ce
  masque (`masker_of`) : une valeur tapée à la main dans un terminal ne revient pas, et ne s'y cherche pas.
- **Ce qui ne part jamais** (`tools.unsendable`, ADR 0332, 0344) : un texte qui porte `⟦masqué⟧` (le recopier
  remplacerait le secret sur la machine) ou la marque d'une coupure (une sortie coupée au milieu, un résultat abrégé
  pour le contexte : la recopier remplacerait ce qu'elle n'a pas lu), une référence que `placements` refuse. Le délai qu'elle demande est borné par celui du
  serveur (`run_s`, `background_s`), épinglé par la carte et montré dessus.
- **Deux portes, puis le tableau** (`rights.py`, ADR 0316) : une machine ne sert qu'à son propriétaire ou à qui l'a en
  partage, reconnus, en tête-à-tête ; puis la ligne par défaut, le niveau rangé sur la machine. Une ligne fine du
  tableau `serveurs` l'abaisse pour une personne, ne le dépasse jamais. Rien dans un salon, rien devant une inconnue ;
  « Invisible », la machine n'existe pas. Jamais un compte « réservé aux personnes » ; un partage limité à un compte
  ne donne que lui.
- **Les niveaux** : « La connaît », elle la nomme et propose ; « Sur ton accord », elle agit sur une carte ; « Seule »,
  elle agit. Une procédure à son heure lit la ligne « elle seule » (`rights.at_work`).
- **Tout se relit au moment de partir** (`cards.still_allowed`, `rights.level_now`, ADR 0333) : un acte accordé ou
  une procédure à son heure se rejuge devant le tableau de la machine (une ligne fine, un niveau baissé, un partage
  réduit à un autre compte, la machine de rebond) ; s'il ne le permet plus, rien ne part.
- **Seul le propriétaire de la machine décide**, quelle que soit la route (`port.py`, `PortPart.decides`) : la
  demande de qui l'a en partage va dans le chat du propriétaire ; un opérateur ne décide pas pour lui.
- **Les cartes** : Accorder · Accorder 30 min · Refuser ; une commande sensible (`bastion.sensitive`) n'a qu'Accorder
  · Refuser. Le filtre des commandes sensibles lit aussi l'entrée standard d'une commande qui y lit du code, les
  `-c` (même groupés), les enveloppes (`busybox`, `env`, `ssh hôte …`, `eval`, `su -c`) et les options de
  `systemctl` : un filet contre l'évident, pas une garantie. « 30 min » (`bastion.granted`) couvre la machine pour ce que demande cette personne, jamais une commande
  sensible ni une référence « Sur ton accord » du coffre (seules une carte ou une procédure validée les laissent
  partir : `Order.approved`). La commande garde comment elle a été accordée (`Order.grant` : carte, procédure,
  30 min), que le terminal, le lecteur et la console disent. Une carte échoit (`bastion.expire`). Accordée, elle dit une fois ce qui est revenu
  (`bastion_done`). En mode pro, la boucle attend la carte (ADR 0165).
- **Le rebond** (ADR 0333) : sur une session que la personne a ouverte elle-même, tenue au registre, elle ouvre son
  propre canal sur la même connexion (niveau « Sur ton accord » au moins), ou va plus loin vers une machine déclarée
  `rebond:<n>` depuis celle-ci, jamais par un compte « réservé aux personnes ». D'elle-même, passer par une machine
  de rebond est un acte sur elle : seule, ou « Sur ton accord » quand elle est au propriétaire de la machine visée
  (sa carte vaut pour les deux) ; jamais sur l'accord d'un autre. `server_list` ne nomme pas une machine de rebond
  qu'elle ne connaît pas ici. Le panneau « Mika » la montre, l'écran de la personne en garde un repère
  « Mika (rebond) ». « Couper Mika » le lui retire et interrompt ce qui tourne ; une session fermée ne prête rien.
- **Le chat du terminal** (ADR 0343). Un fil de travail du mode pro se lie à une machine pour une adresse
  (`bastion.lier_fil`, par une opératrice ; l'oubli de la personne l'efface). Sa prise ne vient que d'un message écrit
  dans le panneau d'un terminal, qui porte ce terminal (le chat le pose sur l'épisode) : c'est la **présence**
  (`presence.py`, le seul endroit qui la calcule) — cette session-là, tenue par la personne sur la machine du fil, pas
  coupée ; pas son niveau, sauf Invisible (pas de fil) et un compte « réservé aux personnes » (elle lit, ne tape pas).
  Depuis le Chat, ou d'un autre terminal, rien ne change. Ses outils du terminal ne sont offerts et en main que pour
  un tel message, et relisent la présence à chaque appel ; l'offre ne lit pas la base : une machine passée Invisible
  ou partie garde ses outils offerts, qui refusent.
- **Ce qu'elle tape** est `bastion.run` (ou `bastion.sensitive`) avec `op: "taper"`, par le registre, jamais par un
  canal à elle : la carte va à la personne dont c'est le shell (`decider_key` : le chat, l'API, la console, jamais le
  propriétaire), sans « 30 min » ; « Tout accepter » de la session (faux à chaque ouverture, et quand on lui rend la
  main) s'en passe, jamais pour une commande sensible ni pour une ligne qui rappelle l'historique du shell (`!`,
  `^a^b`, `fc`) — les alias et les fonctions de la personne, eux, ne se voient pas. Au moment de partir,
  `still_allowed` relit la présence ; le dactylo relit encore, juste avant d'écrire, la session, le compte, la machine
  visible, « Tout accepter » et les règles du moment. Partie puis coupée, l'acte rend sa commande et dit qu'elle
  tourne peut-être. Ni `⟦masqué⟧`, ni référence au coffre (« passe par `server_run` »), ni secret en clair (ce que le
  masque de la machine cacherait : il resterait dans l'historique du shell), ni caractère de contrôle ou de format. L'écran, l'invite du shell de la session et l'invite libre : `app/domains/bastion/api/screen.py` ; le
  dactylo (l'écho vérifié avant l'Entrée) : `app/domains/bastion/api/terminal.py`.
- **Un relais** (ADR 0392, `relays.py`) ne sert qu'à son propriétaire, en tête-à-tête, au niveau rangé sur lui : une
  carte par mesure à « Sur ton accord », sans « 30 min ». Une mesure n'a pas de machine (`Request.machine` vaut 0) ; ce
  qu'elle a trouvé est dans la base (`Request.measure`), le journal n'en garde qu'un résumé. Se connecter à travers un
  relais suit le niveau de la machine visée ; la carte dit alors par lequel on passe (`relay`, compté dans
  l'empreinte).
- **Un échange par un relais** (ADR 0395, `exchanges.py`) se range comme une mesure, avec les mêmes règles. À « Seule »,
  elle ne fait que lire, sur ce réseau : ce qui envoie, ou part vers Internet, prend une carte (`alone_may`). Une
  référence au coffre en prend toujours une. Chaque ligne d'un dialogue dit qui parle (« ← », « → ») : un appareil n'en
  écrit pas une à sa place.
- **Un agent à qui ses outils sont prêtés** (ADR 0394, `docs/moteur/console.md`) se reconnaît à sa demande
  (`lent_point(Request.request)`), jamais à un champ de plus. L'appel attend la carte, qui le nomme (`asker_words`,
  `agent_lines`) ; la session garde `agent:<point>` (`agent_origin`) ; son « 30 min » n'est qu'à lui (`Grant.agent`).
  Ce qu'il a fait n'entre ni dans sa section, ni dans ses initiatives : elle le lit dans l'historique.
- **Les procédures** : elle propose (`server_propose`), seul le propriétaire valide, donne une heure, retire
  (`bastion.valider_procedure`, `bastion.heure_procedure`, `bastion.retirer_procedure`). Validée, elle part à la
  demande (sur une carte au niveau « Sur ton accord »), quand son propriétaire la lance depuis Serveurs (son geste est
  l'accord : `schedule.py::run_payload`, `launched_by`) ou chaque jour à son heure sans carte (`bastion.procedures`) :
  la validation tient lieu d'accord, commandes sensibles comprises, et leurs règles s'inscrivent. Ses commandes
  s'arrêtent à la première qui échoue. Une commande changée la ramène à « proposée » et la sort de l'horaire. Pas de
  veille, pas d'alerte.
- **Chacun ses sessions** (ADR 0334) : une session de Mika garde pour qui elle agit (`person`) ; qui n'est pas
  propriétaire de la machine ne relit que les siennes et celles qu'elle a faites pour lui (`seen_by`).
- **Ce que le serveur règle lui arrive en paramètres** (`start`, `local`, en lecture seule : `wiring.py::inputs`) : la
  liste de départ des commandes sensibles, que chaque machine lit avant ses ajouts et ses retraits, et le mode du
  réseau local, d'où ses mains tirent ce que la route serveur permet (`local_reach`).
- **L'opérateur ne fait que retirer ou fermer** (ADR 0334, les actions de `inspect.py`, auditées par la console) :
  fermer une session ouverte ou toutes celles d'une machine, couper son rebond, retirer une validation de procédure,
  remettre une clé d'hôte à confirmer, retirer un partage, rendre une machine invisible pour elle, ouvrir ou refermer
  le réseau local d'une machine. Il ne donne aucun accès et ne décide aucun accord à la place du propriétaire. Les
  relais font exception (ADR 0392, `inspect_relays.py`) : il les déclare, règle leur niveau, mesure par eux, les retire.

## Pour s'y brancher

- Le terminal tient au registre (`bastion_sessions`) chaque session qu'il ouvre : `hold(session, connexion,
  panel=…, marker=recorder.marker, screen=…, typist=…)`, puis `release` à la fermeture ; « Couper Mika » appelle
  `cut(id, qui)` (`on=False` le lui rend), « Tout accepter » `trust(id, on)`. Sans session tenue, elle ne rebondit
  pas, ne lit ni ne tape. `screen(id, lignes)` rend l'écran (`Screen`), `type(id, commande, délai, …)` la commande
  tapée (`Typed`) : un travail prêté comme `lend`, que la coupure interrompt.
- Une demande de Mika est une capacité : son état se lit dans la projection du plugin (`requests`), ses cartes passent
  par `KernelPort.approval_cards` et `decide_card` / `choose_card`. L'API des serveurs les montre aussi (`GET …/serveurs/accords`, la
  trame `accords` du terminal pour celles qui passent par sa session) et les décide au nom du propriétaire
  (`runtime.decisions.decide`, ou l'action `bastion.accorder_30_min`).
