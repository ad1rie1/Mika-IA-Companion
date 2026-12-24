"""Les échanges de Mika par un relais (``ports/exchanges.py::ExchangesPort``, ADR 0395) : une requête HTTP(S), un
dialogue en telnet, en TCP ou en TLS, faits après le commit d'une demande que son plugin a jugée.

- **Relu au moment de partir** : ce qu'elle fait sans carte se borne à lire (``alone_may``), et l'adresse vraiment jointe
  doit être de ce réseau ; chaque référence au coffre est jugée de nouveau, et ne part que sur la carte de son
  propriétaire — qui est celui du relais.
- **Les secrets s'ouvrent ici, au dernier moment**, une fois par entrée ; l'historique de l'entrée dit vers où. Une
  valeur qui casserait ce qui la porte (une ligne de plus dans un en-tête, dans une étape) ne part pas ; dans un corps en
  JSON ou en formulaire, elle est écrite comme ce format le veut.
- **Ce qui reste** : la demande et sa réponse, rangées comme une mesure. Tout passe par le masque avant la base : les
  valeurs envoyées, et toutes celles du coffre de la personne. Un cookie reçu n'y laisse que son nom.
- **Rien ne lève** : un refus ou une panne est une mesure ``refused`` ; ce qu'un dialogue avait entendu avant reste.
"""

from __future__ import annotations

import asyncio
import json
import logging
from base64 import b64encode
from collections.abc import Callable, Sequence
from typing import Any
from urllib.parse import quote_plus

from mika.adapters.ssh.exchange import (
    Distrusted,
    Line,
    NotHttp,
    NotNear,
    Speech,
    Talk,
    TlsFailed,
    fetch,
    text_of,
)
from mika.app.domains.bastion.hands import VIA, Hands, Refusal
from mika.contracts.bastion import MASK, Unplaceable, forms_of, masked, references, substitute
from mika.plugins.bastion.rights import facing
from mika.ports.bastion import (
    ASK,
    CERTIFICATE,
    CUT,
    FAILED,
    HER,
    LEVEL_RANK,
    NEEDS_CARD,
    NO_TLS,
    NOT_HTTP,
    OUTSIDE,
    REFERENCE_REFUSED,
    RELAY_AWAY,
    TOO_LONG,
    UNREACHABLE,
    BastionError,
)
from mika.ports.exchanges import (
    DIGEST,
    EXCHANGE_S,
    HTTP,
    KEPT_MAX,
    TELNET,
    Ask,
    ExchangeOrder,
    Said,
    Step,
    Turn,
    alone_may,
    ask_json,
    holders,
    kept_ask,
    others,
)
from mika.ports.relays import Measure, MeasureDraft, Relay, RelayAway, RelayRows, RelaysPort
from mika.ports.ssh import SshError
from mika.ports.vault import SENT, Act, VaultError, VaultPort
from mika.vocab.episodes import Kind

log = logging.getLogger("mika.bastion")

#: ce qu'on garde au plus des en-têtes d'une réponse : combien, et de chacun (caractères)
HEADERS_KEPT, HEADER_KEPT = 40, 500
#: les types d'un corps où une valeur du coffre s'écrit autrement que telle quelle
JSON_TYPE, FORM_TYPE = "application/json", "application/x-www-form-urlencoded"


def type_of(ask: Ask) -> str:
    """Le type du corps : celui que ses en-têtes disent, sinon ce dont il a l'air (du JSON, un formulaire)."""
    given = next((v for k, v in ask.headers if k.lower() == "content-type"), "")
    if given or not ask.body:
        return given
    return JSON_TYPE if ask.body.lstrip()[:1] in ("{", "[") else FORM_TYPE


def writer_of(kind: str) -> Callable[[str], str]:
    """Comment une valeur s'écrit dans un corps de ce type."""
    if "json" in kind.lower():
        return lambda value: json.dumps(value, ensure_ascii=False)[1:-1]
    if FORM_TYPE in kind.lower():
        return quote_plus
    return lambda value: value


def _one_line(value: str) -> str:
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise Refusal(REFERENCE_REFUSED)
    return value


def _typed(step: Step, text: str) -> bytes:
    """Les octets d'une étape : ce qu'elle écrit en hexadécimal, ou une ligne avec sa fin (sauf ``raw``)."""
    if not text:
        return b""
    if step.hexa:
        return bytes.fromhex(text)
    if step.raw:
        return text.encode()
    return (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n").encode()


class Exchanges:
    """``ports.exchanges.ExchangesPort``, sur la base du bastion, ses mains (le coffre et son masque) et les relais
    branchés."""

    def __init__(self, rows: RelayRows, vault: VaultPort, hands: Hands, relays: RelaysPort) -> None:
        self.rows = rows
        self.vault = vault
        self.hands = hands
        self.relays = relays

    def masker(self, person: str) -> Callable[[str], str]:
        return self.hands.masker(None, (person,))

    async def exchange(self, frame: Any, order: ExchangeOrder) -> Measure:
        relay = self.rows.relay(order.relay)
        if relay is None:
            raise BastionError("relais inconnu")
        ask = order.ask
        forms = forms_of(self.hands.kept_values(order.person, relay.owner))
        opened = self.rows.open_measure(MeasureDraft(
            relay=relay.id, kind=ask.kind, who=HER, targets=(masked(ask.target, forms),), ports=(ask.port,), count=0,
            person=order.person, granted_by=order.granted_by, grant=order.grant,
            asked=kept_ask(_masked(ask_json(ask), forms))))
        line = Line(self.relays.route(relay.id), ask.host, ask.port, certificate=ask.certificate,
                    near_only=not order.approved)
        said, refused = Said(), FAILED
        try:
            said, refused = await self._done(frame, order, relay, line, forms)
        except asyncio.CancelledError:
            refused = CUT
            raise
        finally:
            closed = self._closed(opened, said, refused)
        return closed

    def _closed(self, opened: Measure, said: Said, refused: str) -> Measure:
        try:
            return self.rows.close_measure(opened.id, tried=1, refused=refused, said=said)
        except BastionError:  # le relais est parti pendant ce temps, et ses mesures avec
            return Measure(opened.id, opened.relay, opened.kind, opened.who, opened.targets, opened.ports,
                           opened.person, opened.granted_by, opened.grant, opened.started, opened.started, 1,
                           refused=refused or RELAY_AWAY, asked=opened.asked, said=said)

    async def _done(self, frame: Any, order: ExchangeOrder, relay: Relay, line: Line,
                    forms: Sequence[str]) -> tuple[Said, str]:
        """(Ce qui est revenu, pourquoi ce n'est pas allé au bout ; vide : c'est allé au bout.)"""
        try:
            opened = self._opener(frame, order, relay)
            if order.ask.kind == HTTP:
                return await self._http(order.ask, line, opened, forms), ""
            return await self._talk(order.ask, line, opened, forms)
        except Refusal as exc:
            return Said(address=line.address), exc.code
        except Unplaceable:
            return Said(address=line.address), REFERENCE_REFUSED
        except Distrusted as exc:
            return Said(address=line.address, certificate=exc.seen, distrust=exc.why[:200]), CERTIFICATE
        except TlsFailed:
            return Said(address=line.address), NO_TLS
        except NotHttp:
            return Said(address=line.address), NOT_HTTP
        except NotNear:
            return Said(address=line.address), OUTSIDE
        except RelayAway:
            return Said(), RELAY_AWAY
        except TimeoutError:
            return Said(address=line.address, certificate=line.seen), TOO_LONG
        except (SshError, OSError) as exc:
            return Said(address=line.address, reason=masked(str(exc), forms)[:300]), UNREACHABLE
        except Exception:  # noqa: BLE001 — rien ne lève (le port le dit) : la panne est journalisée et dite
            log.exception("bastion : un échange par le relais %s est tombé en panne", relay.id)
            return Said(address=line.address), FAILED

    # ── ce qui part ──
    def _opener(self, frame: Any, order: ExchangeOrder, relay: Relay) -> Callable[[str], str]:
        """De quoi ouvrir ses références, jugées de nouveau. ``Refusal`` : ce qui part sans carte ne fait pas que lire ;
        une référence mal placée, sans carte, ou que son niveau ne permet plus."""
        ask = order.ask
        written = references("\n".join(holders(ask)))
        if not order.approved and (written or not alone_may(ask)):
            raise Refusal(NEEDS_CARD)
        entries = dict(order.refs)
        if references("\n".join(others(ask))) or set(written) - set(entries):
            raise Refusal(REFERENCE_REFUSED)
        judged = self.hands.references(frame, order.person, written, facing(frame, order.person), Kind.REPLY) \
            if written else {}
        for key in written:
            ref = judged[key]
            if ref.entry != entries[key] or LEVEL_RANK.get(ref.level, 0) < LEVEL_RANK[ASK] \
                    or (ref.level == ASK and ref.owner != relay.owner):
                raise Refusal(REFERENCE_REFUSED)
        values: dict[str, str] = {}

        def value_of(key: str) -> str:
            if key not in values:
                try:
                    values[key] = self.vault.unseal(entries[key], Act(HER, VIA), action=SENT, host=ask.host)
                except VaultError:
                    raise Refusal(REFERENCE_REFUSED) from None
            return values[key]

        return value_of

    async def _http(self, ask: Ask, line: Line, value_of: Callable[[str], str], forms: Sequence[str]) -> Said:
        kind = type_of(ask)
        written = writer_of(kind)
        headers = [(k, substitute(v, lambda key: _one_line(value_of(key))).text) for k, v in ask.headers]
        if kind and not any(k.lower() == "content-type" for k, _ in ask.headers):
            headers.append(("Content-Type", kind))
        body = substitute(ask.body, lambda key: written(value_of(key))).text.encode()
        login = (ask.user, substitute(ask.password, value_of).text) if ask.user else None
        async with asyncio.timeout(EXCHANGE_S):
            got = await fetch(line, ask.method, ask.url, headers, body, login, digest=ask.auth == DIGEST)
        own = forms_of((b64encode(":".join(login).encode()).decode(),)) if login else ()  # l'en-tête que « basic » en fait

        def hidden(said: str) -> str:
            return masked(masked(said, own), forms)

        text = hidden(text_of(got.data, got.charset))
        return Said(address=line.address, certificate=line.seen, status=got.status, reason=hidden(got.reason)[:80],
                    headers=tuple((k[:80], hidden(_header(k, v))[:HEADER_KEPT])
                                  for k, v in got.headers[:HEADERS_KEPT]),
                    text=text[:KEPT_MAX], size=len(got.data), cut=got.cut or len(text) > KEPT_MAX)

    async def _talk(self, ask: Ask, line: Line, value_of: Callable[[str], str],
                    forms: Sequence[str]) -> tuple[Said, str]:
        steps = [Speech(s.wait.encode(), _typed(s, s.send if s.hexa else
                                                substitute(s.send, lambda key: _one_line(value_of(key))).text))
                 for s in ask.steps]
        talk = Talk(line, steps, tls=ask.tls, telnet=ask.protocol == TELNET, listen=ask.listen)
        late = ""
        try:
            async with asyncio.timeout(EXCHANGE_S):
                await talk.run()
        except TimeoutError:
            if not talk.heard:  # la connexion même n'a pas abouti
                raise
            late = TOO_LONG
        turns: list[Turn] = []
        room = KEPT_MAX
        for i, data in enumerate(talk.heard):
            text = masked(text_of(data), forms)
            if text and room > 0:
                turns.append(Turn(text[:room]))
                room -= len(text)
            if i < talk.sent and ask.steps[i].send:
                turns.append(Turn(masked(ask.steps[i].send, forms), sent=True))
        return Said(address=line.address, certificate=line.seen, turns=tuple(turns), missed=talk.missed.decode(),
                    unsent=len(ask.steps) - talk.sent, size=talk.size, cut=talk.cut or room < 0), late


def _header(name: str, value: str) -> str:
    """La valeur d'un en-tête reçu ; d'un cookie, son nom seul : sa valeur ouvrirait une session."""
    return f"{value.partition('=')[0].strip()}={MASK}" if name.lower() == "set-cookie" else value


def _masked(raw: Any, forms: Sequence[str]) -> Any:
    """Ce qu'elle demande, masqué partout : elle a pu y recopier un secret sans le savoir."""
    if isinstance(raw, str):
        return masked(raw, forms)
    if isinstance(raw, dict):
        return {k: _masked(v, forms) for k, v in raw.items()}
    if isinstance(raw, list):
        return [_masked(v, forms) for v in raw]
    return raw


__all__ = ["Exchanges", "type_of", "writer_of"]
