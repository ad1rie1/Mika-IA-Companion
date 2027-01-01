"""Prix d'un appel en dollars, d'après une table par famille de modèles.

Tarifs par million de jetons (entrée, sortie). Les modèles OpenAI ont un nom exact ou daté.
Un identifiant Claude absent retombe sur la famille du plus long préfixe (``claude-opus-4-7`` → ``claude-opus-4`` →
``claude-opus``). Aucune famille → 0 $ et un avertissement par modèle : un 0 $
muet se confond avec un modèle local. Tout fournisseur ``ollama*`` coûte 0 $
(local : l'électricité ; hébergé : un abonnement, pas l'usage).

Cache (familles Claude) : lecture à 0,1× l'entrée, sauf tarif publié à part ;
écriture à 1,25× (TTL 5 min) ou 2× (TTL 1 h). Ailleurs, faute de tarif de cache
dans la table, les jetons de cache se paient au tarif d'entrée (jamais sous-estimé).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from mika.adapters.api_endpoint import undated
from mika.ports.llm import Usage

log = logging.getLogger("mika.llm.pricing")

#: (entrée, sortie) en $ par million de jetons. Claude : tarifs publiés par Anthropic (vérifiés le
#: 2026-10-01, Haiku 5.5 le 2026-10-26, y compris les identifiants datés et les modèles 3.x retirés : un registre
#: peut encore en porter). Les autres serveurs compatibles (GLM,
#: DeepSeek…) changent de grille trop souvent pour une table figée : non chiffrés, et dits (un avertissement par
#: modèle).
PRICING_PER_MILLION: dict[str, tuple[float, float]] = {
    # Fable / Mythos — même palier
    "claude-fable": (10.0, 50.0),
    "claude-fable-5": (10.0, 50.0),
    "claude-fable-5-1": (10.0, 50.0),
    "claude-mythos": (10.0, 50.0),
    "claude-mythos-5": (10.0, 50.0),
    "claude-mythos-5-1": (10.0, 50.0),
    # Opus — 5 $/25 $ depuis 4.5 ; 4.0/4.1 gardent l'ancien tarif (identifiant daté compris) ; 5.5 moins cher
    "claude-opus": (5.0, 25.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-4": (5.0, 25.0),
    "claude-opus-4-0": (15.0, 75.0),
    "claude-opus-4-20250514": (15.0, 75.0),
    "claude-opus-4-1": (15.0, 75.0),
    "claude-opus-4-5": (5.0, 25.0),
    "claude-opus-4-6": (5.0, 25.0),
    "claude-opus-4-7": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    # Sonnet — 5.x à 2 $/10 $, la génération 4.x à 3 $/15 $
    "claude-sonnet": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-4": (3.0, 15.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    # Haiku — 5.5 à 0,10 $/0,50 $ (jusqu'à 100 k jetons de prompt : au-delà, 0,50 $/2,50 $, non chiffré ici) ; la
    # génération 4.x à 1 $/5 $
    "claude-haiku": (1.0, 5.0),
    "claude-haiku-5": (0.10, 0.50),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4": (1.0, 5.0),
    "claude-haiku-4-5": (1.0, 5.0),
    # génération 3 (retirée ou dépréciée)
    "claude-3-opus": (15.0, 75.0),
    "claude-3-7-sonnet": (3.0, 15.0),
    "claude-3-5-sonnet": (3.0, 15.0),
    "claude-3-5-haiku": (0.8, 4.0),
    "claude-3-haiku": (0.25, 1.25),
    # OpenAI, tarif Standard, https://developers.openai.com/api/docs/pricing (2026-12-29).
    "gpt-6.3-astra": (8.0, 40.0),
    "gpt-6.2-astra": (8.0, 40.0),
    "gpt-6.2-sol": (2.0, 10.0),
    "gpt-6.1-sol": (2.0, 10.0),
    "gpt-6.1-terra": (1.0, 5.0),
    "gpt-6-astra": (10.0, 50.0),
    "gpt-6-sol": (2.0, 10.0),
    "gpt-6-luna": (0.1, 0.5),
    "gpt-5.5": (5.0, 30.0),
    "gpt-5.4": (2.5, 15.0),
    "gpt-5.4-pro": (30.0, 180.0),
    "gpt-5.4-mini": (0.75, 4.5),
    "gpt-5.4-nano": (0.2, 1.25),
    "gpt-5.2": (1.75, 14.0),
    "gpt-5.1": (1.25, 10.0),
    "gpt-5": (1.25, 10.0),
    "gpt-5-mini": (0.25, 2.0),
    "gpt-5-nano": (0.05, 0.4),
    "gpt-5-pro": (15.0, 120.0),
    "gpt-4o": (2.5, 10.0),
    "gpt-4o-mini": (0.15, 0.6),
    "gpt-4.1": (2.0, 8.0),
    "gpt-4.1-mini": (0.4, 1.6),
    "gpt-4.1-nano": (0.1, 0.4),
    "o1": (15.0, 60.0),
    "o1-mini": (1.1, 4.4),
    "o1-pro": (150.0, 600.0),
    "o3": (2.0, 8.0),
    "o3-mini": (1.1, 4.4),
    "o3-pro": (20.0, 80.0),
    "o4-mini": (1.1, 4.4),
}

#: Lectures de cache publiées à part ($ par million) : Fable 5.1 / Mythos 5.1 à 0,025×, Opus 5.5 à 0,05×.
CACHE_READ_PER_MILLION: dict[str, float] = {
    "claude-fable-5-1": 0.25,
    "claude-mythos-5-1": 0.25,
    "claude-opus-5-5": 0.20,
}
OPENAI_CACHE_READ = {
    "gpt-6.3-astra": 0.4, "gpt-6.2-astra": 0.4, "gpt-6.2-sol": 0.1, "gpt-6.1-sol": 0.1,
    "gpt-6.1-terra": 0.05, "gpt-6-astra": 1.0, "gpt-6-sol": 0.2, "gpt-6-luna": 0.01,
    "gpt-5.5": 0.5, "gpt-5.4": 0.25, "gpt-5.4-mini": 0.075, "gpt-5.4-nano": 0.02,
    "gpt-5.2": 0.175, "gpt-5.1": 0.125, "gpt-5": 0.125, "gpt-5-mini": 0.025, "gpt-5-nano": 0.005,
    "gpt-4o": 1.25, "gpt-4o-mini": 0.075, "gpt-4.1": 0.5, "gpt-4.1-mini": 0.1, "gpt-4.1-nano": 0.025,
    "o3": 0.5, "o4-mini": 0.275, "o3-mini": 0.55, "o1": 7.5, "o1-mini": 0.55,
}
_LONG_CONTEXT = {"gpt-5.4", "gpt-5.4-pro", "gpt-5.5"}
CACHE_READ_MULTIPLIER = 0.1
CACHE_WRITE_MULTIPLIER = {"5m": 1.25, "1h": 2.0}
_CACHE_PRICED_FAMILY = "claude-"

_unpriced_warned: set[tuple[str, str]] = set()


def _family(table: Mapping[str, object], model: str) -> str | None:
    """Clé exacte, sinon le plus long préfixe ; None quand rien ne correspond."""
    if model in table:
        return model
    if not model.startswith("claude-"):
        dated = undated(model)
        return dated if dated in table else None
    matches = [k for k in table if model.startswith(k)]
    return max(matches, key=len) if matches else None


#: payés autrement qu'au jeton (Claude Code sur l'abonnement de l'utilisateur, ChatGPT par Codex)
FREE_PROVIDERS = frozenset({"claude_code", "codex"})


def known_openai_price(model: str) -> bool:
    norm = model.strip().lower()
    return not norm.startswith("claude-") and _family(PRICING_PER_MILLION, norm) is not None


def price_usd(model: str, usage: Usage, *, provider: str = "", cache_ttl: str = "5m") -> float:
    """Coût en dollars d'un appel ; ``provider`` est le nom du fournisseur (``ollama*`` et Claude Code
    sur l'abonnement : gratuits au jeton)."""
    if cache_ttl not in CACHE_WRITE_MULTIPLIER:
        raise ValueError(f"cache_ttl inconnu : {cache_ttl!r}")
    if provider.strip().lower().startswith("ollama") or provider.strip().lower() in FREE_PROVIDERS:
        return 0.0
    norm = model.strip().lower()
    key = None if provider == "openai_compatible" else _family(PRICING_PER_MILLION, norm)
    if provider == "openai" and norm.startswith("claude-"):
        key = None
    if key is None:
        if (provider, norm) not in _unpriced_warned:
            _unpriced_warned.add((provider, norm))
            log.warning("aucun tarif connu pour %r (fournisseur %r) : compté 0 $", model, provider or "?")
        return 0.0
    in_rate, out_rate = PRICING_PER_MILLION[key]
    if norm.startswith(_CACHE_PRICED_FAMILY):
        override = _family(CACHE_READ_PER_MILLION, norm)
        read_rate = CACHE_READ_PER_MILLION[override] if override else in_rate * CACHE_READ_MULTIPLIER
        write_rate = in_rate * CACHE_WRITE_MULTIPLIER[cache_ttl]
    else:
        read_rate = OPENAI_CACHE_READ.get(key, in_rate)
        write_rate = in_rate * (1.25 if key.startswith("gpt-6") else 1.0)
        if ((key.startswith("gpt-6") or key in _LONG_CONTEXT)
                and usage.input_tokens + usage.cache_read + usage.cache_write > 272_000):
            in_rate *= 2
            read_rate *= 2
            write_rate *= 2
            out_rate *= 1.5
    # Pour les GPT-6, une écriture conservée 12 h coûte deux fois celle de 30 min.
    extra_writes = min(usage.cache_write, usage.cache_write_12h) if key.startswith("gpt-6") else 0
    return (
        usage.input_tokens * in_rate
        + usage.output_tokens * out_rate
        + usage.cache_read * read_rate
        + (usage.cache_write + extra_writes) * write_rate
    ) / 1_000_000
