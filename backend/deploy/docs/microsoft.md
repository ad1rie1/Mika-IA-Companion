# Inscrire ton application Microsoft pour Mika

Une seule inscription dans Microsoft Entra suffit pour le courrier et les agendas Outlook. Chaque personne
connecte ensuite sa boîte et ses agendas séparément. Mika demande un code pour chacun et garde deux jetons distincts.

Pour un compte personnel Outlook.com, Hotmail ou Live, tu peux garder l'application fournie avec Mika et passer
directement à l'étape 4. Inscris la tienne si tu veux gérer l'application de ton serveur ou si ton organisation
Microsoft 365 l'exige.

## 1. Créer un client public dans Microsoft Entra

Il te faut un annuaire Microsoft Entra et un compte autorisé à y inscrire des applications.

1. Ouvre le [centre d'administration Microsoft Entra](https://entra.microsoft.com/). Vérifie l'annuaire actif,
   puis ouvre **Entra ID › Inscriptions d'applications › Nouvelle inscription**.
2. Donne un nom reconnaissable à l'application, par exemple « Mika maison ». Microsoft l'affichera lors de la
   connexion. Choisis les **types de comptes pris en charge** dans le tableau ci-dessous.
3. Laisse l'**URI de redirection** vide et clique sur **Inscrire**.
4. Dans **Vue d'ensemble**, copie l'**ID d'application (client)**. L'ID d'objet ne convient pas. Si tu as choisi
   un seul annuaire professionnel, relève aussi l'**ID de l'annuaire (locataire)**.
5. Dans **Authentification › Paramètres avancés**, règle **Autoriser les flux de clients publics** sur **Oui**,
   puis enregistre.

| Comptes à connecter | Public choisi dans Entra | Annuaire Microsoft dans Mika |
|---|---|---|
| Outlook.com, Hotmail ou Live | Comptes personnels uniquement | `consumers` (par défaut) |
| Une seule organisation Microsoft 365 | Locataire unique | ID de l'annuaire ou domaine vérifié de l'organisation |
| Plusieurs organisations Microsoft 365 | Plusieurs locataires Entra ID | `organizations` ou l'ID de l'annuaire concerné |
| Comptes personnels et professionnels | Tout locataire Entra ID et comptes Microsoft personnels | `consumers` pour les premiers, `organizations` pour les seconds |

Mika utilise le [code d'appareil](https://learn.microsoft.com/fr-fr/entra/identity-platform/v2-oauth2-device-code).
Ce flux ne demande ni secret client, ni certificat, ni adresse de retour vers ton serveur. L'identifiant du client
est public. Tu peux suivre la [procédure d'inscription de Microsoft](https://learn.microsoft.com/fr-fr/entra/identity-platform/quickstart-register-app).

## 2. Vérifier les autorisations déléguées

Mika demande les droits à la connexion. Si une organisation veut les approuver à l'avance, ouvre l'inscription,
puis **Autorisations d'API › Ajouter une autorisation › Microsoft Graph › Autorisations déléguées**.
Sélectionne les droits correspondant aux fonctions utilisées et clique sur **Ajouter des autorisations**.

| Fonction | Autorisation déléguée | Ce qu'elle permet |
|---|---|---|
| Courrier | `IMAP.AccessAsUser.All` | Lire et ranger les messages de la boîte connectée |
| Courrier | `SMTP.Send` | Envoyer des messages au nom de la personne connectée |
| Agendas | `Calendars.ReadWrite` | Lire, créer, modifier et supprimer des événements dans ses calendriers |
| Les deux | `offline_access` | Renouveler l'accès sans redemander un code à chaque synchronisation |

Pour le courrier, Mika demande toujours les deux droits IMAP et SMTP. Les
[portées Exchange](https://learn.microsoft.com/fr-fr/exchange/client-developer/legacy-protocols/how-to-authenticate-an-imap-pop-smtp-application-by-using-oauth)
sont `https://outlook.office.com/IMAP.AccessAsUser.All` et `https://outlook.office.com/SMTP.Send`.
Pour les agendas, elle demande `https://graph.microsoft.com/Calendars.ReadWrite`. Chaque demande inclut
`offline_access`. Seules les [autorisations déléguées](https://learn.microsoft.com/fr-fr/graph/permissions-reference)
sont nécessaires. Laisse les droits d'application comme `SMTP.SendAsApp` décochés.

## 3. Donner l'identifiant à Mika

Dans la console d'administration, colle l'**ID d'application (client)** dans **Courrier › Paramètres › Compte
Microsoft** ou **Agendas › Paramètres › Application Microsoft**, puis clique sur **Enregistrer**.
Les deux écrans modifient **le même réglage**.

En ligne de commande, utilise [l'environnement du service](../README.md#les-commandes-à-la-main).
Arrête le serveur avant de modifier le réglage, puis redémarre-le.

| Action | Commande |
|---|---|
| Afficher le client utilisé par le serveur | `mika mail application` |
| Définir ton client en remplaçant le texte entre chevrons | `mika mail application <ID-application>` |
| Revenir au client fourni avec Mika | `mika mail application --defaut` |

Un identifiant défini sur une boîte ou un compte d'agenda a priorité sur celui du serveur. Laisse ce champ
vide pour hériter du réglage commun. Si tu changes de client ou d'annuaire, reconnecte chaque compte concerné.

## 4. Connecter la boîte ou les agendas

Pour chaque connexion, ouvre la page Microsoft indiquée par Mika et saisis uniquement le code que tu viens
de demander. Vérifie le nom de l'application et le compte sélectionné avant d'accepter. Ton mot de passe et
la seconde vérification restent chez Microsoft. Si le code expire ou si Mika redémarre, demande un nouveau code.

### Courrier

1. Pour Outlook.com, active **IMAP** dans **Paramètres › Courrier › Transfert et IMAP**. Cet accès est désactivé
   par défaut. Pour Microsoft 365, vérifie avec l'administrateur que la boîte accepte IMAP et SMTP authentifié.
2. Dans le client web de Mika, ouvre **Paramètres › Comptes mail › Ajouter un compte › Microsoft**.
   Renseigne ton adresse complète et le nom de la boîte. Sous **Avancé**, choisis l'annuaire du tableau
   si tu utilises Microsoft 365. Le champ **Application Microsoft** permet de réserver un client à cette boîte.
3. Clique sur **Ajouter la boîte** et suis les instructions de Microsoft. Pour une boîte déjà créée, ouvre
   **Connexion › Se connecter à Microsoft**.
4. Dans **Connexion**, vérifie les serveurs. Le préréglage Microsoft du client web utilise le SMTP d'Outlook.com.
   Pour Microsoft 365, remplace-le dans **Envoyer (SMTP)** par celui d'Exchange Online.
5. Enregistre et lance **Tester la connexion**. Vérifie que le résultat indique **Lecture : ok** et
   **envoi : ok**. Ce test liste les dossiers IMAP et vérifie l’authentification SMTP sans envoyer de message.

| Service | IMAP avec SSL/TLS, port 993 | SMTP avec STARTTLS, port 587 |
|---|---|---|
| [Outlook.com](https://support.microsoft.com/fr-fr/outlook/pop-imap-and-smtp-settings-for-outlook-com) | `outlook.office365.com` | `smtp-mail.outlook.com` |
| [Microsoft 365](https://learn.microsoft.com/fr-fr/exchange/clients-and-mobile-in-exchange-online/pop3-and-imap4/pop3-and-imap4) | `outlook.office365.com` | `smtp.office365.com` |

### Agendas

**Compte personnel.** Dans le client web, ouvre **Paramètres › Agendas › Brancher un agenda › Outlook.com / Microsoft 365**.
Saisis ton adresse et clique sur **Obtenir un code**.

**Compte professionnel Microsoft 365.** Choisis une application Entra qui accepte les comptes professionnels
et configure l'annuaire du compte avant de demander un code.
À la création, les assistants web et Android utilisent `consumers` et ne proposent pas le choix de l'annuaire.
Pour définir l'annuaire dans Mika, utilise
[l'API par personne](../../docs/protocole-moi/agenda/comptes.md) avec
[la session du propriétaire](../../docs/protocole-moi.md#1-qui-demande).
Voici le corps d'un `POST /api/moi/agenda/account/save` pour une application qui accepte plusieurs organisations.

```json
{
  "kind": "microsoft",
  "values": {
    "label": "Travail",
    "address": "prenom@example.org",
    "oauth_tenant": "organizations"
  }
}
```

Remplace l'adresse et, pour une application à locataire unique, mets l'ID de l'annuaire dans `oauth_tenant`.
Ajoute `oauth_client_id` dans `values` si le compte a son propre client. Si tu as déjà créé le compte dans
l'assistant, retrouve sa clé `key` dans la réponse de `GET /api/moi/agenda/accounts`. Dans le corps du
`POST`, remplace `"kind": "microsoft"` par `"account": "clé-du-compte"` et garde uniquement les champs
à modifier dans `values`. Dans **Paramètres › Agendas**, ouvre ensuite ce compte et choisis **Se connecter**
ou **Se reconnecter** pour obtenir le code.

**Pour les deux types de comptes**, entre le code chez Microsoft et attends la liste des calendriers.
Dans **Choisis tes agendas**, décoche ceux que Mika ne doit pas utiliser, puis valide avec **Terminé**.
Tu peux [modifier cette sélection](agendas.md#vérifier-la-connexion) ensuite.

## Si Microsoft refuse la connexion

| Symptôme | Vérification |
|---|---|
| `AADSTS7000218` ou demande d'un secret client | Vérifie les [flux de clients publics](https://learn.microsoft.com/fr-fr/troubleshoot/entra/entra-id/app-integration/confidential-client-application-authentication-error-aadsts7000218) à l'étape 1. |
| `AADSTS700016` ou `AADSTS50020` | Vérifie l'ID d'application, le type de compte et l'annuaire du compte dans Mika. |
| Consentement administrateur demandé | Demande à l'administrateur de vérifier les autorisations déléguées de l'étape 2. |
| `AADSTS53003` | L'organisation peut [bloquer le code d'appareil](https://learn.microsoft.com/fr-fr/entra/identity/conditional-access/policy-block-authentication-flows). Fais vérifier la politique d'accès conditionnel. |
| Lecture possible, envoi refusé | Vérifie le serveur et le port SMTP, puis l'autorisation [SMTP authentifié de la boîte](https://learn.microsoft.com/fr-fr/exchange/clients-and-mobile-in-exchange-online/authenticated-client-smtp-submission). |
