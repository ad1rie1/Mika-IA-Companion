"""Un échange par un relais, en mots (ADR 0395) : ce qu'elle demande, tel que sa carte le montre ; ce qui est revenu, tel
qu'elle le lit ; pourquoi rien.

Ce qu'un appareil a répondu vient d'un autre réseau : masqué une première fois avant la base, une seconde à la lecture
(``mask_of`` : une valeur gardée au coffre entre-temps l'est aussi), borné, rendu inerte. Chaque ligne d'un dialogue dit
qui parle (« ← » l'appareil, « → » elle) : un appareil ne peut pas écrire une ligne à sa place."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

from mika.contracts.bastion import for_model
from mika.kernel.translate import localized
from mika.plugins.bastion.excerpt import bounded
from mika.ports.bastion import CERTIFICATE, UNREACHABLE
from mika.ports.exchanges import HTTP, Ask, Step, fingerprint_said, in_clear
from mika.ports.preprocess import html_text, inert, visible
from mika.ports.relays import Measure
from mika.vocab.phrasebook import phrase

Mask = Callable[[str], str]
#: ce qu'une carte montre au plus d'une adresse, d'un corps, d'une étape (comme une commande : ``cards.py``)
URL_SHOWN, BODY_SHOWN, STEP_SHOWN = 2_000, 1_500, 400
#: ce qu'elle lit au plus des en-têtes d'une réponse, et ceux qui ne lui apprennent rien
HEADERS_SHOWN = 1_200
_DULL = frozenset({"date", "connection", "keep-alive", "content-length", "transfer-encoding", "accept-ranges", "etag",
                   "vary", "cache-control", "expires", "pragma", "age", "content-encoding", "last-modified"})


def mask_of(ports: Mapping[str, Any], person: str) -> Mask:
    """Le masque à la lecture : les valeurs du coffre de cette personne, maintenant ; sans rien pour les ouvrir, les
    formes connues d'un secret."""
    exchanges = ports.get("bastion_exchanges")
    return exchanges.masker(person) if exchanges is not None else for_model


# ── ce qu'elle demande ──────────────────────────────────────────────────────


def _bare(url: str) -> str:
    """Une adresse sans sa requête, où une clé se met souvent : ce qui s'en garde dans un résumé."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}" + ("?…" if parts.query else "")


def asked_words(ask: Ask) -> str:
    """« une requête GET à http://… », « un dialogue en telnet avec switch.lan:23 » : pour un résumé."""
    if ask.kind == HTTP:
        return phrase("bastion.relays.what.http", method=ask.method, url=inert(_bare(ask.url), 200))
    return phrase("bastion.relays.what.talk", protocol=ask.protocol, target=inert(ask.target, 200))


def _shown(text: str, limit: int) -> str:
    """Ce qu'une carte montre d'un texte qui part ; trop long, elle dit combien elle en tait."""
    whole = inert(text, len(text) * 2 + 1)
    if len(whole) <= limit:
        return whole
    return whole[:limit] + " " + phrase("bastion.relays.cards.more", n=len(whole) - limit)


def _step_line(n: int, step: Step) -> str:
    send = _shown(step.send, STEP_SHOWN)
    if step.wait and step.send:
        return phrase("bastion.relays.cards.step_both", n=n, wait=_shown(step.wait, STEP_SHOWN), send=send)
    if step.send:
        return phrase("bastion.relays.cards.step_send", n=n, send=send)
    return phrase("bastion.relays.cards.step_wait", n=n, wait=_shown(step.wait, STEP_SHOWN))


def card_lines(ask: Ask, keys: tuple[str, ...]) -> list[str]:
    """Exactement ce qui partirait, en lignes. ``keys`` : les entrées du coffre dont elle se sert."""
    if ask.kind == HTTP:
        lines = [phrase("bastion.relays.cards.http", method=ask.method, url=inert(ask.url, URL_SHOWN))]
        lines += [phrase("bastion.relays.cards.header", name=k, value=_shown(v, STEP_SHOWN)) for k, v in ask.headers]
        if ask.user:
            lines.append(phrase("bastion.relays.cards.login", user=inert(ask.user, 200), auth=ask.auth,
                                password=_shown(ask.password, 200) or "—"))
        if ask.body:
            lines.append(phrase("bastion.relays.cards.body", body=_shown(ask.body, BODY_SHOWN)))
    else:
        lines = [phrase("bastion.relays.cards.talk", protocol=ask.protocol, target=inert(ask.target, 300))]
        lines += [_step_line(n, s) for n, s in enumerate(ask.steps, 1)]
        if not any(s.send for s in ask.steps):
            lines.append(phrase("bastion.relays.cards.listens"))
    if ask.certificate:
        lines.append(phrase("bastion.relays.cards.certificate", fingerprint=fingerprint_said(ask.certificate)))
    if keys:
        lines.append(phrase("bastion.relays.cards.vault", keys=", ".join(keys), host=inert(ask.host, 200)))
    if in_clear(ask) and (keys or ask.password):
        lines.append(phrase("bastion.relays.cards.clear"))
    return lines


# ── ce qui est revenu ───────────────────────────────────────────────────────


def short_answer(m: Measure) -> str:
    """Ce que son résumé garde d'une réponse : son code, ou qu'il a répondu — jamais ce qu'il a dit."""
    said = m.said
    if said is None or not (said.status or said.size):
        return phrase("bastion.relays.exchange.silent_short")
    return phrase("bastion.relays.exchange.status_short", status=said.status) if said.status \
        else phrase("bastion.relays.exchange.spoke_short")


def _http_lines(m: Measure, limit: int, mask: Mask) -> list[str]:
    ask, said = m.asked, m.said
    assert ask is not None and said is not None
    lines = [phrase("bastion.relays.exchange.answer", method=ask.method, url=inert(mask(ask.url), URL_SHOWN),
                    status=said.status, reason=inert(mask(said.reason), 80), address=inert(said.address, 64) or "—",
                    size=said.size)]
    heads = [f"{inert(k, 80)}: {inert(mask(v), 300)}" for k, v in said.headers if k.lower() not in _DULL]
    if heads:
        lines.append(phrase("bastion.relays.exchange.headers", headers=inert(" ; ".join(heads), HEADERS_SHOWN)))
    if 300 <= said.status < 400 and any(k.lower() == "location" for k, _ in said.headers):
        lines.append(phrase("bastion.relays.exchange.redirect"))
    page = any(k.lower() == "content-type" and "html" in v.lower() for k, v in said.headers)
    text = mask(said.text)
    if page and not ask.source:
        text = html_text(text)
    if text.strip():
        lines.append(visible(bounded(text, limit)))
    elif page and said.size:
        lines.append(phrase("bastion.relays.exchange.page_empty"))
    elif ask.method != "HEAD":
        lines.append(phrase("bastion.relays.exchange.empty"))
    if said.cut:
        lines.append(phrase("bastion.relays.exchange.cut"))
    return lines


def _talk_lines(m: Measure, limit: int, mask: Mask) -> list[str]:
    ask, said = m.asked, m.said
    assert ask is not None and said is not None
    lines = [phrase("bastion.relays.exchange.talked", protocol=ask.protocol, target=inert(ask.target, 300),
                    address=inert(said.address, 64) or "—")]
    room = max(300, limit // max(1, sum(1 for t in said.turns if not t.sent)))
    for turn in said.turns:
        text = visible(mask(turn.text))
        if turn.sent:
            lines.append("→ " + inert(text, STEP_SHOWN))
        else:
            lines += ["← " + line.rstrip() for line in bounded(text, room).splitlines() if line.strip()]
    if not said.turns:
        lines.append(phrase("bastion.relays.exchange.silent"))
    if said.unsent and said.missed:
        lines.append(phrase("bastion.relays.exchange.missed", n=said.unsent, wait=inert(mask(said.missed), STEP_SHOWN)))
    elif said.unsent:
        lines.append(phrase("bastion.relays.exchange.closed", n=said.unsent))
    if said.cut:
        lines.append(phrase("bastion.relays.exchange.cut"))
    return lines


def exchange_lines(m: Measure, limit: int, mask: Mask = for_model) -> list[str]:
    """Ce qu'un échange a rendu, borné à ``limit`` caractères environ."""
    if m.asked is None or m.said is None:
        return [phrase("bastion.relays.exchange.gone")]
    return _http_lines(m, limit, mask) if m.asked.kind == HTTP else _talk_lines(m, limit, mask)


def refusal_words(m: Measure) -> str:
    """Pourquoi un échange n'a pas abouti, avec ce que l'appareil en a laissé voir : l'empreinte d'un certificat qu'une
    personne peut accepter, pourquoi il ne se joint pas. Vide : le code suffit."""
    said, ask = m.said, m.asked
    if said is None:
        return ""
    if m.refused == CERTIFICATE and said.certificate:
        seen = fingerprint_said(said.certificate)
        if ask is not None and ask.certificate:
            return phrase("bastion.relays.exchange.other_certificate", fingerprint=seen)
        return phrase("bastion.relays.exchange.certificate", why=inert(said.distrust, 120), fingerprint=seen)
    if m.refused == UNREACHABLE and said.reason:
        return inert(localized(said.reason), 300)
    if said.turns:  # arrêté par le délai : ce qu'il avait dit reste
        return phrase("bastion.refused.delai") + "\n" + "\n".join(_talk_lines(m, 2_000, for_model))
    return ""


__all__ = ["asked_words", "card_lines", "exchange_lines", "mask_of", "refusal_words", "short_answer"]
