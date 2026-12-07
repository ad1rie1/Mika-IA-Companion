"""Un PDF lu sur le web, gardé comme une pièce reçue (ADR 0347), dans un vrai noyau : le serveur ``web`` (simulé ici
par un faux port ``mcp``) rend le PDF tel quel, Mika en extrait le texte au bord (un prétraitement scripté) et :

- en lit la fenêtre demandée, comme une page (``start``, ``max_chars``, ``find``), et dit où reprendre ;
- le garde comme une pièce de la personne pour qui elle l'a lu (``mcp.fetched``) : ``attachment_open`` le rouvre page
  par page ou là où sont des mots, ses outils disent d'où il vient, et ce n'est jamais « ce qu'elle t'a envoyé » ;
- la personne en reprend la copie, une autre non ; les mêmes octets ne font qu'une pièce ;
- au travail, la pièce est à elle ; ce qui ne se garde pas (``keep`` « rien ») ne laisse ni ligne ni octets ;
- un passage absent, un PDF illisible se disent ; une lecture ratée pour un temps ne garde rien.
"""

from __future__ import annotations

import asyncio
import itertools

from sqlalchemy import select

from mika.adapters.shares import MAX_SHARE_BYTES, MemoryShares
from mika.adapters.vectors import HashEmbedder, SqliteVectorIndex
from mika.app.mindport import KernelPort
from mika.contracts import attachments as attachments_c
from mika.contracts import mcp as mcp_c
from mika.faculties.attachments.tables import files_table
from mika.faculties.identity import audience_for
from mika.kernel.frame import EpisodeRef, Frame
from mika.kernel.registry import ArbitrationPolicy
from mika.plugins.mcp.files import name_of, window
from mika.ports.llm import LLMRequest, LLMResponse, ToolCall
from mika.ports.mcp import Access, CallResult, OfferedTool, ToolFile
from mika.ports.preprocess import Studied
from mika.runtime.pipeline import EpisodeRequest
from mika.runtime.tool_offer import declare
from mika.runtime.tools import ToolContext, run_tool_loop
from mika.sim.clock import run_virtual
from mika.vocab.access import INTERNAL, OWNER
from mika.vocab.episodes import Kind
from mika.vocab.privacy import Sensitivity
from tests.fixtures.mika import boot, build, connect
from tests.unit.test_shares import journal, quiet

URL = "https://www.exemple.fr/docs/bail%202025.pdf"
PDF = b"%PDF-1.7\n" + b"0" * 300 + b"\n%%EOF\n"
#: un long texte : la première page (6000 caractères) n'a pas le dépôt de garantie, la deuxième l'a
TEXT = ("Article premier. Le bailleur loue au preneur un appartement. " * 100 + "\n"
        + "Article 7. Le dépôt de garantie vaut deux mois de loyer. " * 10 + "\n"
        + "Article 9. Fin du bail. " * 50)
_N = itertools.count(1)


def web_read(keep: str = "public") -> OfferedTool:
    """Le « read » du serveur ``web`` : en lecture, toi quand elle répond et elle quand elle travaille."""
    rows = (Access(who=(OWNER,), read="seule", act="seule", keep=keep),
            Access(who=(), canal=(INTERNAL,), read="seule", act="seule", keep=keep))
    return OfferedTool(server="web", remote="read", name="mcp_web_read", description="Lire une page web ou un PDF.",
                       schema={"type": "object", "properties": {"url": {"type": "string"}}}, nature="lecture",
                       episodes=frozenset({"conversation", "travail"}), in_hand=True, max_calls=6,
                       purpose="chercher et lire sur le web", when_to_use="", local=True, access=rows)


class WebPort:
    """Le serveur ``web`` vu du noyau : un PDF rendu tel quel, la fenêtre demandée avec lui."""

    def __init__(self, keep: str = "public") -> None:
        self.tools = [web_read(keep)]
        self.calls: list[dict] = []

    def offered(self):
        return list(self.tools)

    async def call(self, server, remote, args, *, timeout_s=None):
        self.calls.append(dict(args))
        f = ToolFile(uri=URL, mime="application/pdf", data=PDF, start=int(args.get("start") or 0),
                     size=int(args.get("max_chars") or 3500), find=str(args.get("find") or ""))
        return CallResult(True, f"Adresse : {URL}\nUn PDF ({len(PDF)} octets)", files=(f,))

    async def refresh(self, server=None):
        return None


class Reader:
    """L'extraction au bord, scriptée : ce qu'elle rend, et les PDF qu'on lui a donnés."""

    def __init__(self, *studied: Studied) -> None:
        self.studied = list(studied) or [Studied(TEXT, True)]
        self.seen: list[tuple[str, bytes, int]] = []

    async def study(self, upload, *, max_chars):
        self.seen.append((upload.name, upload.data, max_chars))
        return self.studied[min(len(self.seen), len(self.studied)) - 1]

    async def look(self, upload, question):  # pragma: no cover - pas de photo ici
        return None


def live(tmp_path, scenario, *, port: WebPort | None = None, reader: Reader | None = None,
         shares: MemoryShares | None = None):
    shares = shares or MemoryShares()
    pieces = SqliteVectorIndex(None, HashEmbedder(), table=attachments_c.VECTORS)
    kernel, clock, _llm, _deliveries = build(tmp_path, quiet, arbitration=ArbitrationPolicy(), ports={
        "mcp": port or WebPort(), attachments_c.PORT: shares, "preprocess": reader or Reader(),
        attachments_c.VECTORS: pieces})
    pieces.store = kernel.deps.store

    async def main():
        await boot(kernel)
        try:
            await connect(kernel, "user_1", "Adrien", operator=True)
            await connect(kernel, "user_2", "Béa")
            return await scenario(kernel, shares)
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


def ctx_for(kernel, tool: str, target: str, kind: Kind = Kind.REPLY) -> ToolContext:
    mind = kernel.mind
    base = mind.frame()
    n = next(_N)
    aud = audience_for(base, EpisodeRequest(kind=kind, target=target))
    frame = Frame(base.root, mind.clock.now(), mind.registry, aud, EpisodeRef(f"ep-pdf-{n}", kind, target=target))
    ctx = ToolContext(mind, mind.registry.tools[tool], f"appel-pdf-{n}", f"ep-pdf-{n}", frame, ports=kernel.ports)
    ctx.call_key = f"{tool}:{n}"
    return ctx


async def use(kernel, tool: str, target: str = "user_1", kind: Kind = Kind.REPLY, **args):
    spec = kernel.mind.registry.tools[tool]
    return await spec.handler(spec.args.model_validate(args), ctx_for(kernel, tool, target, kind))


def rows(kernel) -> list[tuple]:
    t = files_table()
    return kernel.mind.store.query_mind(select(t.c.id, t.c.handle, t.c.name, t.c.source, t.c.readable, t.c.sensitivity,
                                               t.c.message).order_by(t.c.seq))


def test_a_pdf_read_on_the_web_is_a_piece_she_reads_in_windows_and_reopens(tmp_path):
    reader = Reader()

    async def scenario(kernel, shares):
        first = await use(kernel, "mcp_web_read", url=URL)
        again = await use(kernel, "mcp_web_read", url=URL, start=3000)
        sought = await use(kernel, "mcp_web_read", url=URL, find="DÉPÔT de garantie")
        fetched = journal(kernel, mcp_c.FETCHED)
        (file, *_rest), = rows(kernel)
        page2 = await use(kernel, "attachment_open", piece=file[:8], page=2)
        by_words = await use(kernel, "attachment_open", piece=file[:8], find="dépôt de garantie")
        mine = await use(kernel, "attachments_search", query="bail")
        theirs = await use(kernel, "attachments_search", from_them=True)
        port = KernelPort(kernel)
        return (first, again, sought, fetched, rows(kernel), page2, by_words, mine, theirs,
                await port.shared_file(file, handle="user_1"), await port.shared_file(file, handle="user_2"),
                await shares.read(file))

    (first, again, sought, fetched, kept, page2, by_words, mine, theirs, copy, other, data) = live(
        tmp_path, scenario, reader=reader)
    # elle lit le début, comme une page, et sait où reprendre ; le texte vient de l'extraction au bord
    assert first.ok and first.content.startswith("(rendu par « web »")
    assert "Un PDF, « bail 2025.pdf »" in first.content and "Article premier." in first.content
    assert "[suite : start=" in first.content and "Gardé avec tes pièces [" in first.content
    assert reader.seen[0][1] == PDF and reader.seen[0][2] == attachments_c.TEXT_DEFAULT
    assert "(à partir du caractère 3000)" in again.content
    assert "Le dépôt de garantie vaut deux mois" in sought.content and "Article 9" not in sought.content.split(
        "Le dépôt de garantie")[0]
    # une seule pièce, à la personne pour qui elle l'a lu, avec son adresse ; trois lectures, un seul événement
    assert len(fetched) == 1 and fetched[0].data.source.text == URL and fetched[0].data.handle == "user_1"
    assert [(h, n, s, r, sens, m) for _f, h, n, s, r, sens, m in kept] == [
        ("user_1", "bail 2025.pdf", URL, 1, int(Sensitivity.ANODYNE), 0)]
    # ses outils la rouvrent page par page, ou là où sont des mots
    assert page2.ok and "dépôt de garantie" in page2.content and "page 2 sur" in page2.content
    assert "Le dépôt de garantie" in by_words.content and "pages 2" in by_words.content
    assert "trouvée sur le web" in mine.content and URL in mine.content
    assert "bail 2025.pdf" not in theirs.content  # jamais « ce que la personne t'a envoyé »
    # la personne en reprend la copie ; personne d'autre
    assert copy is not None and copy.data == PDF and copy.name == "bail 2025.pdf"
    assert other is None and data == PDF


def test_at_work_the_piece_is_hers_and_keeping_nothing_keeps_nothing(tmp_path):
    async def scenario(kernel, shares):
        work = await use(kernel, "mcp_web_read", "project:1", Kind.WORK, url=URL)
        return work, rows(kernel), journal(kernel, mcp_c.FETCHED)

    work, kept, fetched = live(tmp_path, scenario)
    assert work.ok and "Article premier." in work.content and "Gardé avec tes pièces" in work.content
    assert [(h, s) for _f, h, _n, s, *_ in kept] == [("", URL)] and fetched[0].data.about == ()

    async def unkept(kernel, shares):
        out = await use(kernel, "mcp_web_read", url=URL)
        return out, rows(kernel), journal(kernel, mcp_c.FETCHED), await shares.read(
            attachments_c.file_id("user_1", PDF))

    out, kept, fetched, data = live(tmp_path / "rien", unkept, port=WebPort(keep="rien"))
    assert out.ok and out.unkept and "Article premier." in out.content and "Gardé" not in out.content
    assert kept == [] and fetched == [] and data is None


def test_a_missing_passage_an_unreadable_pdf_and_a_failure_for_now_are_said(tmp_path):
    reader = Reader(Studied(TEXT, True), Studied("", False, error="délai dépassé", transient=True))

    async def scenario(kernel, shares):
        absent = await use(kernel, "mcp_web_read", url=URL, find="clause pénale")
        closed = await use(kernel, "mcp_web_read", "user_2", url=URL)
        later = await use(kernel, "mcp_web_read", "project:1", Kind.WORK, url=URL)
        return absent, closed, later, rows(kernel), await shares.read(attachments_c.file_id("", PDF))

    absent, closed, later, kept, hers = live(tmp_path, scenario, reader=reader)
    assert not absent.ok and "« clause pénale » n'est pas dans ce PDF" in absent.content
    assert "Gardé avec tes pièces" in absent.content  # lu quand même : la pièce est là
    # Béa n'a pas de ligne d'accès : l'outil lui est fermé, rien n'est lu pour elle
    assert not closed.ok and len(reader.seen) == 2
    # une lecture ratée pour un temps ne garde rien (ni ligne ni octets) : elle réessaiera
    assert not later.ok and "réessaie" in later.content
    assert [h for _f, h, *_ in kept] == ["user_1"] and hers is None


def test_an_unreadable_pdf_is_kept_without_text(tmp_path):
    reader = Reader(Studied("", False, error="un PDF scanné, sans texte"))

    async def scenario(kernel, shares):
        return await use(kernel, "mcp_web_read", url=URL), rows(kernel)

    out, kept = live(tmp_path, scenario, reader=reader)
    assert not out.ok and "Rien n'a pu en être lu (un PDF scanné, sans texte)" in out.content
    assert [(r, s) for _f, _h, _n, s, r, *_ in kept] == [(0, URL)]


def test_the_window_is_cut_like_a_page_and_says_where_to_go_on():
    text = "Une phrase. " * 600
    ok, body = window(text, 0, 1000, "")
    assert ok and body.endswith("caractères]") and body.split("\n")[0].endswith(".")
    ok, end = window("court", 0, 0, "")
    assert ok and end.endswith("[fin du PDF]")
    ok, past = window("court", 50, 0, "")
    assert ok and "s'arrête avant (5 caractères" in past
    ok, after = window("un mot ici, un mot là", 15, 0, "ici")
    assert not ok and "après le caractère 15" in after


def test_a_found_piece_is_named_after_its_address():
    assert name_of("https://exemple.fr/a/Rapport%20annuel.pdf?x=1") == "Rapport annuel.pdf"
    assert name_of("https://exemple.fr/telecharger") == "telecharger.pdf"
    assert name_of("https://exemple.fr/") == "exemple.fr.pdf"
    assert name_of("https://exemple.fr/../..%2F..%2Fetc%2Fpasswd") == "passwd.pdf"


def test_a_piece_whose_bytes_were_withdrawn_does_not_come_back_by_a_new_read(tmp_path):
    async def scenario(kernel, shares):
        await use(kernel, "mcp_web_read", url=URL)
        file = attachments_c.file_id("user_1", PDF)
        await shares.delete((file,))  # retirée (la rétention, un opérateur) : sa ligne reste, ses octets non
        again = await use(kernel, "mcp_web_read", url=URL)
        return again, journal(kernel, mcp_c.FETCHED), await shares.read(file)

    again, fetched, data = live(tmp_path, scenario)
    assert again.ok and "Article premier." in again.content
    assert len(fetched) == 1 and data is None  # pas d'octets orphelins sous une pièce déjà journalisée


class SlowShares(MemoryShares):
    """Un port des pièces qui rend la main en lisant, comme un disque : deux appels d'un même lot s'y croisent."""

    async def read(self, file, limit=MAX_SHARE_BYTES):
        data = await super().read(file, limit)
        await asyncio.sleep(0)  # le disque a répondu ; la réponse arrive un peu plus tard
        return data


class Replies:
    def __init__(self, *outs: LLMResponse) -> None:
        self.outs = list(outs)

    async def call(self, req: LLMRequest) -> LLMResponse:
        return self.outs.pop(0)


def test_two_reads_of_one_pdf_in_one_message_keep_one_piece_and_its_bytes(tmp_path):
    """Deux lectures du même PDF écrites dans un même message partent ensemble (ADR 0346) : la seconde ne le garde
    qu'après la première, le trouve gardé, et n'efface pas ses octets."""
    async def scenario(kernel, shares):
        spec = kernel.mind.registry.tools["mcp_web_read"]
        gw = Replies(LLMResponse("", (ToolCall("a", spec.name, {"url": URL}),
                                      ToolCall("b", spec.name, {"url": URL, "start": 3000})), stop="tool_use"),
                     LLMResponse("fini"))
        req = LLMRequest(role="reply", call_id="c#0", system_stable="s", tools=declare([spec]))
        loop = await run_tool_loop(gw, req, {spec.name: spec}, lambda sp, call_id: ctx_for(kernel, sp.name, "user_1"),
                                   max_turns=3)
        (file, *_rest), = rows(kernel)
        return loop, journal(kernel, mcp_c.FETCHED), await shares.read(file)

    loop, fetched, data = live(tmp_path, scenario, shares=SlowShares())
    assert [r.call_id for r in loop.records] == ["a", "b"] and all(ok for _name, ok in loop.calls)
    assert len(fetched) == 1 and data == PDF
