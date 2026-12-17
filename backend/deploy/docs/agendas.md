# Connecter un agenda à Mika

Chaque personne dispose déjà de **Mon agenda**, stocké sur le serveur Mika. Pour afficher un autre
calendrier, ouvre **Paramètres › Agendas › Brancher un agenda** dans le client web ou sur Android.

## Choisir une connexion

| Source | Préparation par l’opérateur | Connexion de la personne |
|---|---|---|
| [Google Agenda](google.md) | Activer Calendar API et inscrire une application Google. En HTTPS, définir l’URI de retour exacte. | Choisir le compte Google et autoriser l’accès. En mode bureau, coller l’adresse complète de retour dans Mika. |
| [Outlook.com, Live ou Hotmail](microsoft.md#agendas) | Le client Microsoft fourni convient aux comptes personnels. | Demander un code d’appareil et l’entrer chez Microsoft. L’agenda demande une autorisation distincte du courrier. |
| [Microsoft 365 professionnel](microsoft.md) | Vérifier le client, l’annuaire et les règles de consentement avec l’organisation. | Configurer l’annuaire du compte via l’API avant de demander un code. Les assistants utilisent par défaut les comptes personnels. |
| CalDAV | Vérifier que le serveur CalDAV est accessible depuis le moteur. | Renseigner l’adresse du serveur, l’identifiant et, si nécessaire, un mot de passe d’application. |
| Abonnement iCal | Aucune application OAuth à inscrire. | Coller le lien du calendrier. L’abonnement est en lecture seule. Garder l’adresse privée. |

Pour CalDAV et iCal, seuls les opérateurs peuvent indiquer une adresse locale ou privée.
Pour les autres comptes, Mika vérifie à chaque connexion que le serveur est sur Internet.

## Vérifier la connexion

1. Attends la première synchronisation. Pour Google et Microsoft, l’étape **Choisis tes agendas**
   te permet de masquer les calendriers dont Mika ne doit pas se servir.
2. Dans **Agenda**, retrouve un événement connu et vérifie son horaire. Si le calendrier est vide,
   vérifie la sélection des calendriers et l’état du compte avant de relancer la synchronisation.
3. Vérifie les actions autorisées dans **Outils › Droits** et les partages sur la fiche du compte.

**Où décocher un agenda ?** Dans la vue **Agenda**, la case change uniquement ce que tu vois.
Dans **Choisis tes agendas**, décocher un calendrier le masque et empêche Mika de s’en servir.
Le compte reste connecté au fournisseur. Sur le Web, tu peux revenir sur ce choix dans
**Paramètres › Agendas › Régler › Ses agendas**, colonne **Dans l’Agenda**.

L’opérateur peut consulter les agendas depuis la console. Préviens les personnes concernées avant de
connecter des comptes sur une instance partagée. Les règles sont détaillées dans la
[décision sur les agendas](../../docs/decisions/0309.md) et le [protocole des comptes](../../docs/protocole-moi/agenda/comptes.md).
