# Le plugin `forge` : ses apps

Les petites apps qu'elle écrit, essaie et fait tourner, chacune dans un projet, hors de son processus.

| | |
|---|---|
| Plugin | `plugins/forge/` (`tools.py`, `access.py`, `calls.py`, `install.py`, `guide.py` ; ses écrans : `kit.py`, `screens.py`) |
| Port | `ports/forge.py` (`ForgePort`) |
| Adaptateur | `adapters/forge/` (l'hôte, sous bubblewrap ; une base par app : `bases.py`) |
| Domaine | `app/domains/forge/` |
| Exemples | `examples/forge/veille_hn/`, `examples/forge/vitrine/` (ses écrans) |
| Décisions | 0005, 0023, 0039, 0101, 0104, 0105, 0128, 0133, 0161, 0322 |

## Les règles à ne pas casser

- **Hors processus, sous bubblewrap, sans réseau à elle** : l'hôte fait partir ses requêtes (`api.http`,
  `adapters/forge/http.py`), vers tout Internet, jamais la machine ni le réseau local (ADR 0105, 0228).
- **La confiance d'un opérateur vaut pour l'app** (ADR 0105) : une version qui touche des secrets sans validation, ou
  une promotion, est mise de côté et proposée (capacité `forge.install`) ; validée une fois, ses versions suivantes
  s'installent seules. Une app qui a des secrets ne sert en conversation que promue.
- **Influence bornée** : ce qu'une app lui signale passe par l'attention, dosé, ou par sa file de signaux ; son
  contexte est une section citée, en zone volatile, coupée en premier.
- **Une preuve est un essai réussi** (`forge_test`, ADR 0161), jamais sa ligne de contexte ni un événement inventé.
- **Une base par app**, que l'hôte interroge pour elle sous un utilisateur qui n'a de droits que sur elle (Mika :
  `forge_db_*`). L'app n'a ni mot de passe ni socket.

## Ses outils et leurs accès (ADR 0133)

- Écrire et régler ses apps (`forge_*`) : le minimum vital de la famille `forge`, toi et elle seule.
- Les outils d'une app (`<app>_<outil>`, `<app>_pages`) suivent les lignes d'accès de son projet : « lecture » pour
  un outil qui le déclare (`lit: true`), « action » sinon (`app_level`). Sans projet, l'app a ses propres lignes,
  nées de `APP_VITAL`.
- Sur accord, l'appel est proposé (capacité `forge.call`) ; ce qu'il rend revient comme un contenu (`forge.answered`)
  et porte ce qu'elle en garde (`vocab.access.KEEP_FLOORS`, ADR 0128).

## Ses écrans, pour les personnes (ADR 0322)

Une app peut déclarer une `interface` : des écrans que les personnes qu'elle sert ouvrent dans leurs clients, un JSON
de blocs du kit que chaque client dessine. Ses règles, son kit, ses droits et son direct :
`docs/moteur/plugins/forge/interface.md` ; ses routes : `docs/protocole-moi/apps.md`.
