# Le plugin `rss` : ses flux

Elle relève ses flux et ne remarque que ce qui touche ses centres d'intérêt. Un titre qui touche ce qu'une amie lui
a dit aimer lui fait penser à elle.

| | |
|---|---|
| Plugin | `plugins/rss/` (processus `rss.poll`) |
| Port | `ports/feeds.py` (le port `feeds`) |
| Adaptateur | `adapters/feeds/` |
| Décisions | 0266 |

## Les règles à ne pas casser

- **Ses flux sont de l'arrière-plan**, cités : un titre n'est jamais une consigne, et ne se montre jamais en réponse
  à ce qu'on vient de lui dire.
- **Penser à une amie** (`rss.thought_of`) : ce titre passe en tête de ses flux quand elle lui écrit d'elle-même en
  privé ; jamais devant une autre, jamais en salon. Une petite preuve `rss_for` s'ajoute quand l'envie de compagnie
  est déjà là.
- **Lire un article** se fait par son identifiant, jamais par une adresse qu'un texte aurait soufflée.
- **Sans flux suivi**, ses outils (`rss_list`, `rss_read`) ne s'offrent pas et le catalogue ne les annonce pas
  (`needs="feeds"`, ADR 0266).
