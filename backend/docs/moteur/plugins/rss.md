# Le plugin `rss` : ses flux

Elle relève ses flux et ne remarque que ce qui touche ses centres d'intérêt. Un titre qui touche ce qu'une amie lui
a dit aimer lui fait penser à elle.

| | |
|---|---|
| Plugin | `plugins/rss/` (processus `rss.poll`) |
| Port | `ports/feeds.py` (le port `feeds`) |
| Adaptateur | `adapters/feeds/` |
| Décisions | 0266, 0406, 0418 |

## Les règles à ne pas casser

- Les intérêts en pause ou abandonnés ne guident plus le tri des titres pendant leur repos. Lire un article
  pour quelqu'un, un projet ou un réveil ne donne aucune piste personnelle à Mika (ADR 0406).
- Si le téléchargement échoue, `rss_read` distingue le résumé fourni par le flux d'un article effectivement lu.
  Le résumé seul ne constitue aucune preuve de travail.
- **Ses flux sont de l'arrière-plan**, cités : un titre n'est jamais une consigne, et ne se montre jamais en réponse
  à ce qu'on vient de lui dire.
- **Penser à une amie** (`rss.thought_of`) : ce titre passe en tête de ses flux quand elle lui écrit d'elle-même en
  privé ; jamais devant une autre, jamais en salon. Une petite preuve `rss_for` suit la pertinence du meilleur
  titre encore inédit quand une envie de parole est déjà présente (`needs.talk_drive`, ADR 0418).
  Ce soutien laisse la conversation libre et ses motivations accessibles.
- **Lire un article** se fait par son identifiant, jamais par une adresse qu'un texte aurait soufflée. Lister
  (`rss_list`) lit le cache seul (`FeedPort.entries_page`) : d'un flux, avec un mot, page par page, chaque titre
  daté ; rien ne s'y relève.
- **Sans flux suivi**, ses outils (`rss_list`, `rss_read`) ne s'offrent pas et le catalogue ne les annonce pas
  (`needs="feeds"`, ADR 0266).
