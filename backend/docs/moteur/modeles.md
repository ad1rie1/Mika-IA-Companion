# Les modèles : la passerelle LLM et celle des images

Tout appel à un modèle de texte passe par une passerelle, routée par rôle, qui borne le temps, mesure ce qui part
et trace chaque appel. Les dessins ont la leur, de la même forme.

| | |
|---|---|
| Passerelle LLM | `adapters/llm/` (`gateway.py`, `config.py` : `LLMConfig`, `LiveGateway` ; un module par fournisseur) |
| Port | `ports/llm.py` (`LLMRequest`), `ports/llm_budget.py` (`LLMLimits`) |
| Rôles | `vocab/episodes.py` (`Role`, `FALLBACKS`, `OPTIONAL_ROLES`, `VOICE_ROLES`) |
| Créneaux | `kernel/slots.py` |
| Registre des appels | `adapters/llm/calls.py` |
| Passerelle d'images | `adapters/imaging/`, port `ports/imaging.py`, domaine `app/domains/imaging/` |
| Commandes | `mika llm`, `mika images`, `mika claude-code` (`docs/moteur/commandes.md`) |
| Décisions | 0026, 0061, 0072, 0073, 0112, 0136, 0142, 0239, 0267, 0285, 0307, 0317 |

## Les règles à ne pas casser

- **Pas de repli entre fournisseurs** (ADR 0073) : un rôle se replie sur un autre rôle (`FALLBACKS`), jamais un
  fournisseur sur un autre. Un appel en échec est journalisé et propagé.
- **Les rôles facultatifs ne retombent pas** (`OPTIONAL_ROLES` : `polish`, `correct`, ADR 0307) : ils ne servent
  qu'avec un modèle à eux. Les autres retombent sur `reply`, que sert d'office le premier fournisseur déclaré.
- **Claude Code se lance avec son propre login** : la CLI `claude -p`, jamais un jeton.
- **Le contexte déclaré ne dépasse jamais ce que le fournisseur dit du modèle** (ADR 0136) : la fenêtre et la plus
  longue réponse, lues quand la console enregistre sa fiche (`adapters/llm/models.py`), sans jamais l'y relever.
- **Un refus du modèle** (`stop="refusal"`) règle l'épisode en `failed`, jamais en abstention.

## Le temps et la place

- Des créneaux à priorité, avec préemption ; les appels faits pendant un épisode héritent de sa priorité.
- Un délai par appel, celui de l'épisode (`LLMRequest.deadline_s`) ou de sa voie ; sans temps restant, l'appel
  n'est pas tenté (`expired`).
- **Une boucle finit où elle a commencé** (ADR 0142) : la passerelle est collante par `call_id`, même quand les
  réglages en installent une autre (`LiveGateway`).
- Le budget mesure ce qui part et réserve la sortie au plafond effectif du fournisseur. Une boucle trop longue
  ramène ses anciens résultats à leur début, toujours le même (`LLMLimits.fit`).
- Chaque appel a sa trace chiffrée, l'entrée estimée à côté de la réelle.

## Ce qu'on demande

- Une sortie JSON par un schéma (`LLMRequest.output_schema`) ; les lecteurs relisent toujours du texte (ADR 0267).
- L'effort de réflexion (`LLMRequest.effort`, ADR 0285) : celui de l'appelant, sinon celui du rôle
  (`LLMConfig.efforts`), sinon celui de la fiche. Seuls les fournisseurs Claude le lisent.

## Les fournisseurs

- Claude (l'API, par le SDK Anthropic), compatibles OpenAI, Ollama, Ollama Cloud.
- **Claude Code** (ADR 0026, 0072, 0112) : ses outils passent par deux serveurs MCP relais (`mika`, `mika_plus`,
  sur `/mcp/relais`, en boucle locale), et le runtime les exécute. Son prompt système ne reçoit que la zone stable ;
  la CLI y ajoute son identité d'agent et son environnement, qu'aucun réglage ne retire.

## Les images (ADR 0061, 0317)

- La même forme : fournisseurs déclarés, rôles (`draw`, `edit`, `own`), créneaux partagés avec la passerelle LLM,
  une trace par appel (`image.<rôle>`) au même registre. Mais **avec** une chaîne de replis.
- Seuls les candidats capables sont appelés (références, contenu pour adultes). Un refus de modération est une
  réponse, jamais redemandé à un autre service hébergé.
- Fournisseurs : OpenAI, stable-diffusion.cpp (`services/mika-images`), tout compatible OpenAI. Désactivée tant
  qu'aucun n'est branché.
- Elle ne sert qu'un plugin : c'est un domaine, `app/domains/imaging/`. Ce qu'elle dessine :
  `docs/moteur/plugins/imaging.md`.
