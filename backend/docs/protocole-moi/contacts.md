# § 12. Contacts

Ceux que Mika connaît **pour toi**, même sans leur avoir parlé — vus dans tes comptes Teams et tes boîtes, sur ton
téléphone, ou dont tu lui as parlé — et leurs organisations (ADR 0298). Le code fait foi dans
`app/domains/contacts/api.py` ; ce que le moteur en fait : `docs/moteur/plugins/contacts.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/contacts` | tes contacts, le dernier vu d'abord |
| `GET /api/moi/contacts/fiche` | la fiche d'un contact |
| `POST /api/moi/contacts/forget` | l'oublier |
| `POST /api/moi/contacts/fact/forget` | qu'elle oublie un fait compris de ses messages |

## Les règles à ne pas casser

- **Tes contacts** : un contact est à qui l'a fait connaître — vu dans un compte à toi (à ton nom, ou « à toi » si tu
  es une de ses propriétaires) ou qu'on te partage (au moins en lecture), sur ton téléphone, raconté par toi, ou par un
  compte qui n'est à personne (un compte à Mika : à tout le monde). À qui est un compte : la règle de Mail et de
  Teams (§ 3, § 4).
- **Ce qui s'en dit** : seulement ce que tes comptes en montrent (ses noms, son poste, ses identifiants, ses
  nombres). Jamais de qui d'autre c'est le contact. La valeur d'une clé du téléphone ou d'un nom raconté ne se montre
  ni ne se cherche.
- **Ta propre fiche** n'est pas parmi tes contacts. Un contact d'une autre, ou inconnu : 404, la même réponse.
- L'annuaire pas branché : 503.

## `GET /api/moi/contacts[?q=&kind=&page=&size=]`

- `q` cherche dans leurs noms et leurs identifiants (un e-mail, un numéro — « 06 71 20 33 58 » se cherche comme il se
  range, en E.164 —, un identifiant Teams). `kind` : `person` ou `org` (vide : tous ; autre chose : 400). `size` :
  100 au plus.
- `counts` compte chaque sorte sans la recherche (les choix de l'écran).

```json
{"total": 7, "page": 1, "size": 50, "counts": {"all": 7, "person": 6, "org": 1},
 "items": [{"id": 12, "kind": "person", "name": "Alice Durand", "title": "Cheffe de projet", "department": "",
            "organisation": {"id": 3, "name": "Nordis"}, "linked": false, "talks": false, "members": 0,
            "last": 1790790000000,
            "sources": [{"source": "teams", "label": "Teams", "count": 64},
                        {"source": "mail", "account": "perso", "label": "Personnel", "count": 23},
                        {"source": "whatsapp", "label": "WhatsApp", "count": 4},
                        {"source": "told", "label": "Raconté", "count": 2}],
            "identifiers": [{"kind": "email", "value": "alice@nordis.fr"}],
            "photo": "/api/moi/teams/photo?account=equipe&person=8%3Aorgid%3A…&v=…"}]}
```

- `sources` : d'où elle le connaît, avec combien de fois (0 : un profil seul) — Teams (tous tes comptes ensemble),
  chaque boîte sous son nom (`account`), le téléphone par appli (`whatsapp`, `messenger`, `sms`, sinon `phone`), ce que tu lui as
  raconté (`told`).
- `linked` : sa fiche est reliée à une personne qui a un compte ; `talks` : cette personne a déjà écrit à Mika.
- `members` : pour une organisation, ses personnes parmi tes contacts, seulement celles dont tu vois la preuve
  qu'elles en sont (une adresse de son domaine, un profil Teams qui dit son entreprise) ; `organisation` suit la même
  règle.
- `identifiers` : quatre au plus, jamais une clé du téléphone ni un nom raconté.
- `photo` (ADR 0300) : l'adresse de sa photo de profil Teams (`GET …/teams/photo`, § 4), quand un compte Teams où tu
  lis la garde ; `null` sinon (ses initiales).

## `GET /api/moi/contacts/fiche?id=`

Les champs d'une ligne (`photo` compris), plus :

- `first`, `last` : la première et la dernière fois qu'elle l'a vu.
- `identifiers` : `kind` (`teams`, `email`, `phone`, `domain`, `company`, `tenant`, `phone_app`), `label` (« E-mail »,
  « Contact WhatsApp »…), `value` (vide pour `phone_app` : sa clé ne se dit pas, `name` dit le nom que lui donne ton
  carnet), `where` (d'où elle le tient : « Teams », le nom d'une boîte, « ton téléphone »…), `generic` (une adresse sans
  personne derrière, rangée à son organisation). Un nom raconté n'y paraît pas.
- `facts` : ce que l'annuaire tient — `title` (« Poste »), `department` (« Service »), `organisation` (avec son `id`),
  chacun avec `label`, `value` et `from` (« son profil Teams », « son adresse e-mail »).
- Puis, dans `facts`, ce qu'elle a compris de ses derniers messages (`kind` : `note`, une personne seulement),
  **seulement les faits d'un compte que tu vois** : `id`, `value` (une phrase), `sort` (`role`, `topic`, `relation`,
  `expectation`, `manner`, `bond`, `other`), `confidence` (0 à 1), `from` (« ses messages dans Teams »…), `place` (où
  était le message qui le fonde), `at`, `forget` (il vient d'un de tes comptes : tu peux le faire oublier).
- Enfin, dans `facts`, ce que sa mémoire garde de la personne (`kind` : `memory`, ADR 0356) — ses souvenirs et ses
  croyances, **seulement ce que tu lui as confié ou montré toi-même**, jamais un secret : `value` (son texte), `sort`
  (`souvenir`, `belief`), `from` (« raconté par toi » ; « lu dans WhatsApp », « lu sur ton téléphone » quand un
  expéditeur du téléphone est de ceux qui l'ont dit), `at`. Huit au plus, les plus importants, du plus récent au plus
  ancien ; `kept_more` dit combien il en reste. Aucun ne s'oublie un à un depuis l'écran.
- `ties`, `ties_more` : son entourage (ADR 0358), parmi ce que sa mémoire en garde ainsi — **une entrée par croyance
  qui dit un lien de la personne**, qui ne se répète pas dans `facts` : `id`, `value` (la phrase), `from`, `at` (la
  dernière fois que tu l'as dit), et `people`, ceux qu'elle relie à la personne — seulement par les liens que tu as
  dits toi-même (ce qu'un autre a ajouté à ta phrase reste à lui) : `you` (c'est toi : ta personne, ou une de tes
  propres fiches), `name` (vide pour toi ; sinon le nom du contact, ou celui que la croyance lui donne), `id` (sa
  fiche, quand il est un de tes contacts ; `null` sinon — la fiche reliée à quelqu'un qui lui parle ne se dit que
  devant une propriétaire), `kind` (`family`,
  `partner`, `friend`, `colleague`, `acquaintance`, `hostile`) et `label` (« famille », « en couple », « amitié »,
  « travail », « connaissance », « en froid »), `status` (`active`, `ended`, `uncertain`) et `state` (« fini »,
  « incertain », vide sinon). Une adresse ou un identifiant Teams ne se nomment que par une fiche que tu vois ; une
  clé que rien ne nomme pour toi ne paraît pas (sa phrase reste alors dans `facts`). La famille et le couple d'abord,
  puis le dernier dit ; douze au plus, `ties_more` dit combien il en reste. Une organisation n'en a pas. Un client
  qui ne lit pas `ties` ne montre plus ces phrases : le serveur et les clients se mettent à jour ensemble.
- `places` : où vous vous croisez, le plus récent d'abord, **seulement là où tu lis**, chacun avec sa `source` :
  `teams` (`conversation`, la clé de `GET …/teams/thread`, `account`, `title`, `kind`, `count`, `last`), `mail`
  (`box`, `box_name`, `count`, `last`, `ref` et `subject` : son dernier mail reçu dans cette boîte, vides sinon),
  `phone` (`conversation`, la clé de `GET …/phone/thread`, `app`, `app_name`, `title`, `group`, `count`, `last`). Un
  compte à Mika se dit dans `where`, sans y mener.
- `members`, `members_total` : une organisation, ses personnes parmi tes contacts (`id`, `name`, `title`,
  `department`, `last`, `linked`, `talks`, `photo`), les premières seulement.
- `write` (`{"address", "name"}`, ou `null`) : sa première adresse non générique, si une de tes boîtes peut envoyer ;
  `teams` : sa conversation Teams (le tête-à-tête, sinon la plus récente) ; `message` : sa conversation de ton
  téléphone ; vides sinon.
- `privacy` : `mine` (tout ce qu'elle en sait vient de tes comptes : elle n'en parle qu'à toi) ou `shared` (aussi d'un
  compte qu'on te partage, ou à elle).
- `forget` (`{"allowed", "reason"}`) : peux-tu l'oublier d'ici — jugé, comme `privacy`, sur ce que tu en vois
  seulement.

## Oublier

- **`contacts/forget`** `{"id"}` → `{"ok", "message"}`. Permis quand tout ce que tu en vois vient de tes comptes (à
  ton nom, « à toi », ton téléphone, ce que tu lui as raconté). S'il ne vient de rien d'autre, c'est l'oubli de la
  console : la fiche et tout ce qui le désigne, dans Teams, le courrier, le téléphone et sa mémoire. Sinon, seulement
  ta part de l'annuaire : la réponse est la même. Audité `moi.oublier.contact`.
- Une part qui vient d'un compte qu'on te partage ou d'un de ses comptes à elle : 403 (une opératrice l'oublie depuis
  la console). Un contact qui n'est pas à toi : 404.
- **`contacts/fact/forget`** `{"id"}` (l'`id` d'un fait `note`) → `{"ok", "message", "deduped", "id"}`. Le fait part, et
  ne se réapprend pas, même reformulé (l'action de la console `contacts.oublier_fait`, auditée
  `moi.contacts.oublier_fait`). Seulement un fait d'un de tes comptes : d'un compte qu'on te partage ou à Mika, 403 ;
  un fait que tu ne vois pas, ou déjà oublié : 404.
- `GET …/mail/contacts` reste pour proposer des destinataires quand on écrit (§ 3).
