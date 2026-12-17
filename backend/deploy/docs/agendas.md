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

## Vérifier la connexion

1. Choisis les calendriers à afficher et laisse la première synchronisation se terminer.
2. Dans **Agenda**, retrouve un événement connu et vérifie son horaire. Si le calendrier est vide,
   vérifie la sélection des calendriers et l’état du compte avant de relancer la synchronisation.
3. Vérifie les droits accordés à Mika et les partages. Décocher un agenda dans la vue modifie seulement
   l’affichage. Masquer un agenda à Mika lui en retire l’accès.

L’opérateur peut consulter les agendas depuis la console. Préviens les personnes concernées avant de
connecter des comptes sur une instance partagée. Les règles sont détaillées dans la
[décision sur les agendas](../../docs/decisions/0309.md) et le [protocole des comptes](../../docs/protocole-moi/agenda/comptes.md).
