# L'écran Paramètres : ce que tu règles pour toi, et ce téléphone

Une rubrique du tiroir (ADR 0235) : une page racine en groupes, une ligne par page, chaque ligne disant où en est ce
qu'elle règle. Ton compte ; ce que Mika touche pour toi (boîtes, comptes Teams, agendas, téléphones, partages,
services MCP) ; ce téléphone. En bas, « Se déconnecter », confirmé.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/settings/` : `SettingsScreen.kt` (la racine, et `SettingsPageScreen`, l'aiguillage des pages), `AccountPage.kt`, `SharesPage.kt`, `ThisPhonePages.kt` |
| Les pages des domaines | dans le paquet de leur domaine, `app/src/main/java/fr/qwartz/mika/ui/<domaine>/` : `BoxPages.kt`, `TeamsPages.kt`, `AgendaSettingsPages.kt`, `PhonesPage.kt`, `McpPages.kt` |
| Le kit | `app/src/main/java/fr/qwartz/mika/ui/components/SettingsParts.kt` (la barre « Enregistrer », les champs), `SettingsPages.kt` (les noms des pages) |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/settings/` (`SettingsApi`, `SettingsRules`) et les règles de chaque domaine (`MailSettingsRules`, `TeamsSettingsRules`…) ; ce téléphone : `app/src/main/java/fr/qwartz/mika/data/settings/SettingsStore.kt` |
| Protocole | `backend/docs/protocole-moi/parametres.md` (§ 7), `backend/docs/protocole-moi/services-mcp.md` (§ 8), `backend/docs/protocole-moi/partages.md` (§ 9), `backend/docs/protocole-moi/telephone.md` (§ 5) |
| Le web | `frontend/Web/docs/parametres.md` |
| Décisions | 0207, 0235, 0236, 0238, 0308 |

## Les règles à ne pas casser

- **Une page de domaine vit dans le paquet de son domaine** ; Paramètres n'a à lui que Compte, Partages et « Ce
  téléphone ». Une page neuve s'inscrit dans `SettingsPageScreen` et nomme sa route dans `SettingsPages`.
- **Un formulaire ne se relit jamais sous ta saisie** ; la racine et les listes suivent le direct.
- **Une seule barre « Enregistrer »**, qui paraît dès qu'une valeur change ; « Annuler » remet celles d'avant ; ce qui
  n'est pas enregistré se perd en quittant la page. Un refus se dit sous son champ (`fields`).
- **Un enregistrement fige en partant tout ce qu'il envoie** : quitté avant la réponse pour une autre page de la même
  sorte, il va au bout pour la sienne, son sort se dit en toast avec son nom, et rien ne se pose sur la page ouverte.
- **Une création porte une clé d'envoi** : redite après une coupure, elle ne fait pas de doublon. La règle d'envoi
  changée ailleurs entre-temps (409) se relit, sa version comprise, le reste du formulaire gardé.
- **Un secret laissé vide reste gardé** ; une connexion qui change le redemande, une adresse de service qui mène à un
  autre serveur redemande ses en-têtes (ADR 0236), dit sous le champ avant l'envoi.
- **La clé d'une extension Teams se montre une seule fois**, marquée sensible pour le presse-papiers, jamais gardée
  sur le téléphone ; quitté avant la réponse, elle attend sur la page de son compte, en mémoire, jusqu'à « J'ai
  collé ».
- **Ce téléphone se reconnaît par l'identifiant de son jeton** ; une session plus ancienne le reconnaît à son nom et
  ne propose pas « Révoquer » sur un autre du même nom (« peut-être celui-ci »). Révoquer celui-ci, c'est se
  déconnecter.

## Les pages

- **Compte** : changer le mot de passe ferme toutes tes sessions et révoque tes téléphones ; celui-ci se déconnecte
  en rendant quand même son jeton, et l'écran de connexion dit pourquoi.
- **Boîtes mail** : une boîte Microsoft montre son code d'appareil, relu jusqu'à la connexion, la seule relecture à
  intervalles qui reste (`docs/direct.md`) ; avec l'application Microsoft du serveur (`microsoft_app`, ADR 0238),
  elle ne demande que son adresse et son nom. « Exchange pro » n'est offert qu'à une opératrice.
- **Comptes Teams**, **Agendas** (`docs/agenda.md`), **Téléphones**, **Partages**, **Services MCP** : comme le web.
  Partages lit aussi ceux du Coffre, avec leurs niveaux à eux et un lien vers l'entrée (`docs/coffre.md`), et ceux
  des machines (Se connecter, Administrer), avec un lien vers la fiche (`docs/serveurs.md`).
  « Retirer » un partage vise celui qu'on a touché, même si la liste se relit pendant la confirmation.
- **Serveurs** : tes clés SSH, les commandes sensibles en lecture, ce que le bastion garde (`docs/serveurs.md`).
- **Ce téléphone** : Notifications (`docs/notifications.md`), Position et Ses messages
  (`docs/position-et-messages.md`), Apparence (le thème, « Mika dans le chat », les couleurs dynamiques), Données
  (« Effacer les messages de ce téléphone »).

## Ce qui diffère du web

- Comme le web pour ce que règle chaque page : `frontend/Web/docs/parametres.md` et la fiche web de chaque domaine.
- Propre au téléphone : les pages de « Ce téléphone », où vit aussi le thème (le web le règle dans Compte).
- Pas fait : « Lu à l'ouverture » d'une boîte (commun à toutes, l'API par personne ne le règle pas), la liste des
  sessions du web et « Tout fermer » (aucune route), le téléchargement de l'application (le web le fait), une
  notification « Ses brouillons à relire » (le serveur n'envoie rien par Firebase quand un brouillon attend).
