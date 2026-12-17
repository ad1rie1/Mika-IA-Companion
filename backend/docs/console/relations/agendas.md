# La console : les Agendas

Tous les agendas du système, par personne, ce qu'elle en fait, et sa mémoire montrée comme un agenda (ADR 0309).

| | |
|---|---|
| Adresses | `/admin/agendas/tous`, `/admin/agendas/comptes`, `/admin/agendas/fait`, `/admin/agendas/mika` ; la roue `/admin/agendas/parametres` ; `/admin/fiche/agenda/<compte>~<clé>` |
| Dessin | `app/domains/agenda/console/tabs.py` (lu par `reads.py`), `subject.py`, `settings.py`, `person.py`, `rights.py` ; la vue du plugin, source de la console en MCP et du repli : `plugins/agenda/inspect/views.py` |
| Moteur | `docs/moteur/plugins/agenda.md` |
| Décisions | 0206, 0210, 0238, 0309 |

## Les règles à ne pas casser

- **Un événement privé d'une personne qui n'en est pas propriétaire reste « Occupé · privé »**, titre et détail
  compris.
- **Rien ne s'y crée, ne s'y modifie ni ne s'y répond à la place de quelqu'un** ; ce qui change les réglages passe par
  le port `agenda_desk`. Chacun branche ses comptes dans son espace.
- **Décocher un agenda dans la console** (`?masques=`) change uniquement l'affichage.
  Le propriétaire peut [masquer cet agenda à Mika](../../../deploy/docs/agendas.md#vérifier-la-connexion)
  dans son espace personnel. Ce choix laisse le compte connecté et l'agenda consultable par l'opérateur.
- **« Reconnecter » un compte Google ou Microsoft est refusé si ce n'est pas le tien** : la connexion demande le compte
  de son propriétaire.

## Les onglets

- **Tous les agendas** (`tous`) : les agendas montrés, cochables ; « Les agendas de » (`?qui=`), la période (`?du=`),
  Semaine · Mois · Liste (`?vue=`) ; un événement ouvert (`?ev=`) à droite, avec ce qu'elle en a fait et « Examiner
  dans À valider ». Ce qu'elle propose d'ajouter est hachuré ; son agenda à elle, en rose.
- **Comptes** (`comptes`) : chaque compte, ses agendas, sa synchro, ses partages, « Synchroniser ».
- **Ce qu'elle en fait** (`fait`) : ses rappels, ses propositions d'ajout, ses réponses d'invitation, ce qu'elle a écrit
  seule.
- **L'agenda de Mika** (`mika`, son nom tiré de sa persona) : ses promesses datées, ce qu'elle voit venir, les dates
  qui reviennent, par personne (`app/domains/agenda/her.py`).

## La fiche d'un agenda (`subject.py`)

- Sous ses faits, à quoi il sert, tel que son propriétaire l'a écrit pour elle (ADR 0328), en lecture : il se règle
  dans le client, Paramètres › Agendas.
- Événements, Partages (« Retirer », le geste de Réglages › Droits › Partages, ADR 0210), Droits (lu ; il se règle dans
  Réglages › Droits), Synchronisation.
- Ses actions : « Synchroniser maintenant », « Reconnecter », « Finir la connexion Google » ; sous « ⋯ »,
  « Déconnecter le compte », « Supprimer de Mika » (rien chez son fournisseur).

## Paramètres (la roue, ADR 0206)

Les aides des deux onglets reprennent les étapes d'inscription.
Les procédures complètes couvrent [Google Cloud](../../../deploy/docs/google.md)
et [Microsoft Entra](../../../deploy/docs/microsoft.md).

- L'application Google du serveur, l'application Microsoft (celle du courrier, ADR 0238), la synchronisation, les
  rappels qu'elle propose d'office, les invitations, les accords.
