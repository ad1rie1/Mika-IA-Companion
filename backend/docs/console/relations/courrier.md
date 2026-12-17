# La console : le Courrier

Ses boîtes aux lettres, lues comme dans un client de messagerie : ce qu'on lit à gauche, la liste, la liseuse à côté.
Tous les onglets partagent le même espace.

| | |
|---|---|
| Adresses | `/admin/courrier/reception`, `/admin/courrier/brouillons`, `/admin/courrier/envoyes` ; la roue `/admin/courrier/parametres` ; les fiches `compte` (une boîte), `mail`, `brouillon` |
| Dessin | `app/domains/mail/console/tabs.py` (les onglets, la liseuse), `subject.py` (les fiches), `settings.py` (Paramètres) |
| Moteur | `docs/moteur/plugins/email.md` |
| Décisions | 0027, 0169, 0172, 0173, 0174, 0175, 0185, 0238, 0298 |

## Les règles à ne pas casser

- **« Non lu » est le tien** (le drapeau du serveur) ; ce qu'elle a lu se dit à part, « lu par elle » (ADR 0175).
- **Consulter n'envoie rien et ne marque rien comme lu**, sauf si le réglage « Ouvrir un mail le marque lu » le demande.
- **Un mail HTML se lit dans un cadre isolé** (ADR 0169) : ni script, ni formulaire, ni image distante, sauf si on les
  affiche pour ce mail ou « Toujours pour cet expéditeur » ; ses images `cid:` s'y montrent (ADR 0172).
- **Ses pièces jointes se téléchargent depuis le cache**, sans le serveur (« Récupérer ses pièces » sinon).
- **Ses brouillons ne se confondent pas avec ceux du serveur** (« Brouillons (serveur) ») ; l'accord d'un envoi se
  donne dans À valider › Courriers à envoyer.
- **Ses contacts sont dans l'Annuaire** de Personnes (ADR 0298).

## Les onglets

- **Réception**, **Envoyés** : une ligne par message, avec sa case ; la liseuse (`?lire=`) à côté ou dessous, le
  précédent et le suivant (j, k, Échap), ce qu'elle en sait en tête.
- La colonne : Réception, À traiter, Suivis (deux vues qui sont aussi des filtres), Ses brouillons, Envoyés ; « Les
  boîtes de » (`?qui=`) ; les comptes et leurs dossiers. Au-dessus : écrire, relever, chercher ; la barre de la liste
  range sur le serveur ce qu'on a coché (lu, non lu, archiver, suivre, corbeille).
- **Ses brouillons** : « À décider » en enveloppes, « Déjà décidés » en lignes.

## Les fiches

- **Une boîte** : son état, ses dossiers ; Sa voix (l'expéditeur tel qu'il partira, la signature, le texte qu'elle lit).
- **Un mail** : Message, Fil, Ce qu'elle en sait. **Un brouillon** : ce qui partira ; Pourquoi, Historique ; disparu
  de la boîte, il garde sa fiche et, s'il attend, « Le refuser ».

## Paramètres (la roue, ADR 0173, 0206)

L'onglet **Compte Microsoft** explique comment remplacer l'application commune au courrier et aux agendas.
Le [guide Microsoft Entra](../../../deploy/docs/microsoft.md) détaille les droits délégués et les comptes professionnels.

- Ses boîtes en cartes (à qui — un prénom, jamais une clé), une boîte sur sa page (la connexion, lire, envoyer, sa
  voix ; une adresse courante propose ses serveurs, ADR 0174), l'application Microsoft de l'instance (ADR 0238), les
  paramètres généraux. Ce qu'elle prépare d'elle-même se règle dans Réglages › Canaux.
