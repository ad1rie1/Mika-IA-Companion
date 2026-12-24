"""Une mesure par un relais, en mots (ADR 0392) : ce qu'un ping ou un scan a trouvé, tel qu'elle le lit, et le résumé
d'une ligne qu'elle en garde.

Le nom d'un appareil et la bannière d'un service viennent d'un autre réseau : rendus inertes, bornés, et passés par le
masque des secrets (``contracts/bastion.py::for_model``) — une donnée, jamais une consigne."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mika.contracts import runtime as rt
from mika.contracts.bastion import for_model
from mika.kernel.text import clipped
from mika.plugins.bastion import Request
from mika.plugins.bastion.exchange_words import asked_words, exchange_lines, refusal_words, short_answer
from mika.ports.bastion import FAILED, REFUSALS
from mika.ports.exchanges import EXCHANGES, kept_ask
from mika.ports.preprocess import inert
from mika.ports.relays import PING, Measure, Seen, ports_text, service
from mika.vocab.phrasebook import phrase

#: ce qu'on lit au plus d'un nom, d'une bannière, d'une liste de cibles
NAME_SHOWN, BANNER_SHOWN, TARGETS_SHOWN = 120, 80, 200
#: au plus tant de ports montrés par appareil
PORTS_SHOWN = 40


def why_words(code: str) -> str:
    """Pourquoi une mesure n'est pas allée au bout (un code de ``REFUSALS``)."""
    return phrase(f"bastion.refused.{code if code in REFUSALS else FAILED}")


def _ping_line(h: Seen) -> str:
    host = inert(h.host or h.address, NAME_SHOWN)
    where = f"{host} ({inert(h.address, 64)})" if h.address and h.address != h.host else host
    if h.why == "unknown_host":
        return phrase("bastion.relays.result.unknown_host", host=host)
    if not h.received:
        return phrase("bastion.relays.result.silent", host=where, sent=h.sent)
    return phrase("bastion.relays.result.answers", host=where, received=h.received, sent=h.sent, ms=f"{h.ms:.1f}")


def _port(port: int, banner: str) -> str:
    name = service(port)
    said = inert(for_model(banner), BANNER_SHOWN) if banner else ""
    return " ".join(x for x in (str(port), name, f"« {said} »" if said else "") if x)


def _scan_line(h: Seen) -> str:
    who = ", ".join(x for x in (inert(h.name, NAME_SHOWN), inert(h.mac, 32)) if x)
    host = f"{inert(h.address, 64)} ({who})" if who else inert(h.address, 64)
    if not h.ports:
        return phrase("bastion.relays.result.closed", host=host)
    shown = "; ".join(_port(p.port, p.banner) for p in h.ports[:PORTS_SHOWN])
    if len(h.ports) > PORTS_SHOWN:
        shown += f"; +{len(h.ports) - PORTS_SHOWN}"
    return phrase("bastion.relays.result.open", host=host, ports=shown)


def answered(m: Measure) -> int:
    """Combien d'hôtes ont répondu."""
    return sum(1 for h in m.seen if m.kind != PING or h.received)


def measure_lines(m: Measure, limit: int) -> list[str]:
    """Ce qu'une mesure a trouvé, borné à ``limit`` caractères en lignes entières ; ce qui manque est dit."""
    lines, size = [], 0
    for i, h in enumerate(m.seen):
        line = "- " + (_ping_line(h) if m.kind == PING else _scan_line(h))
        size += len(line) + 1
        if size > limit:
            lines.append(phrase("bastion.relays.result.more", n=len(m.seen) - i))
            break
        lines.append(line)
    if m.kind != PING:
        lines.append(phrase("bastion.relays.result.total", tried=m.tried, answered=answered(m)))
    if m.refused:  # arrêtée en route : ce qui avait répondu reste
        lines.append(phrase("bastion.relays.result.stopped", why=why_words(m.refused)))
    return lines


def relay_name(store: Any, relay: int) -> str:
    found = store.relay(relay) if store is not None else None
    return inert(found.name, NAME_SHOWN) if found is not None else "—"


def failed_words(name: str, req: Request, found: Measure | None) -> str:
    """Pourquoi ce qui passait par un relais n'a pas abouti ; d'un échange, ce que l'appareil en a laissé voir."""
    why = refusal_words(found) if found is not None and found.kind in EXCHANGES else ""
    return phrase("bastion.relays.failed", relay=name, why=why or why_words(req.why))


def measure_words(store: Any, req: Request, limit: int, mask: Callable[[str], str] = for_model) -> tuple[str, str]:
    """(Le nom du relais, ce que sa mesure ou son échange a donné ou pourquoi rien) : ce que sa section en dit."""
    name = relay_name(store, req.relay)
    found = store.measure(req.measure) if req.measure else None
    if req.status == rt.ANSWERED and found is not None:
        return name, "\n".join(exchange_lines(found, limit, mask) if found.kind in EXCHANGES
                               else measure_lines(found, limit))
    if req.status == rt.FAILED:
        return name, failed_words(name, req, found)
    return name, ""


def what_said(args: dict[str, Any]) -> str:
    """Ce qu'elle a demandé : « un ping de nas.lan », « un scan de 192.168.1.0/24 », « une requête GET à http://… »."""
    asked = kept_ask(args.get("ask"))
    if asked is not None:
        return asked_words(asked)
    hosts = inert(clipped(", ".join(str(h) for h in args.get("hosts") or ()), TARGETS_SHOWN), TARGETS_SHOWN)
    if args.get("op") == PING:
        return phrase("bastion.relays.what.ping", hosts=hosts)
    return phrase("bastion.relays.what.scan", hosts=hosts)


def measure_summary(store: Any, req: Request, measure: int, ok: bool, refused: str) -> str:
    """Ce qu'elle garde d'une mesure : ce qu'elle a demandé, par quel relais, combien ont répondu — jamais la liste."""
    what, name = what_said(rt.proposal_args(req.args_json)), relay_name(store, req.relay)
    found = store.measure(measure) if measure else None
    if ok and found is not None and found.kind in EXCHANGES:
        return phrase("bastion.relays.acted.exchange", relay=name, what=what, answer=short_answer(found))
    if ok and found is not None:
        return phrase("bastion.relays.acted.ok", relay=name, what=what, answered=answered(found))
    return phrase("bastion.relays.acted.failed", relay=name, what=what, why=why_words(refused))


def ports_said(args: dict[str, Any]) -> str:
    return clipped(ports_text([int(p) for p in args.get("ports") or ()]), 400)


__all__ = ["answered", "failed_words", "measure_lines", "measure_summary", "measure_words", "ports_said", "relay_name", "what_said",
           "why_words"]
