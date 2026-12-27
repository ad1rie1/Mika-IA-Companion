"""Ce qu'elle lit dans le navigateur de la personne (ADR 0402) : ses onglets, une adresse, un lien, une page.

Suivre un lien, c'est ouvrir son adresse : aucun clic ne part d'ici (``acts``). Une adresse est toujours
en https, sur un site que la personne a permis (Paramètres › Navigateur) — le serveur et l'extension le vérifient. Une
page qui demande un contrôle ou une connexion s'arrête là : c'est à la personne, qui peut y prendre la main à distance.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from mika.contracts import browser as c
from mika.kernel.faculty import ToolResult
from mika.plugins.browser import BROWSER, BrowserState, params_of
from mika.ports.browser import ADDRESS, CLOSE, OPEN, READ, SITE, TABS, TITLE_MAX, URL_MAX, Answer, Page, Tab
from mika.ports.preprocess import cite, inert
from mika.vocab.access import KEEP_FLOORS
from mika.vocab.episodes import Kind
from mika.vocab.phrasebook import phrase
from mika.vocab.rights import here_allowed

LIST_TABS, OPEN_PAGE, READ_PAGE, CLOSE_TAB = "browser_tabs", "browser_open", "browser_read", "browser_close"
#: quand elle parle à la personne ; une initiative, seulement pour la suite de ses gestes (``in_talk``)
EPISODES = [Kind.REPLY, Kind.INITIATIVE]
#: ce qu'on tire d'une page de son navigateur ne se dit jamais en dessous d'une confidence : elle y est connectée
FLOOR = KEEP_FLOORS["prive"]
#: une adresse telle qu'on la lui montre, au plus
SHOWN_URL = 300
#: les sites qu'on lui nomme, au plus
SHOWN_SITES = 60


def refused(text: str) -> ToolResult:
    return ToolResult(ok=False, content=text)


def in_talk(audience: Any, kind: str, frame: Any = None) -> bool:
    """En réponse à la personne ; d'elle-même, seulement quand elle lui dit ce qu'ont donné des gestes accordés
    (``ToolSpec.here``) : elle relit la page et continue ce qu'on lui a demandé, jamais une visite de son cru."""
    if kind != Kind.INITIATIVE:
        return True
    person = getattr(audience, "person", "") or ""
    if frame is None or not person:
        return False
    s: BrowserState = frame.state(c.OWNER)
    return any(r.person == person and r.owed(frame.now) for r in s.requests.values())


def desk(ctx: Any, tool: str, acts: bool = False) -> tuple[Any, str] | ToolResult:
    """Le navigateur de qui est en face, ou pourquoi rien."""
    port = ctx.ports.get(c.PORT)
    if port is None:
        return refused(phrase("browser.tools.unavailable"))
    person = c.person_here(ctx.frame)
    if not person or not here_allowed(ctx.frame, c.BUNDLE, tool, acts):
        return refused(phrase("browser.tools.not_here"))
    return port, person


def why(got: Answer) -> ToolResult:
    """Pourquoi une demande n'a pas abouti, et ce qu'elle peut y faire."""
    if got.why == SITE:
        host = inert(got.host, 120) or phrase("browser.site.unnamed")
        return refused(phrase("browser.site.refused", host=host))
    return refused(phrase(f"browser.why.{got.why}"))


def named(tab: Tab) -> str:
    """Un onglet sur une ligne : son numéro, son titre et son adresse, des données."""
    return phrase("browser.page.tab", tab=tab.tab, title=inert(tab.title, TITLE_MAX) or "—",
                  url=inert(tab.url, SHOWN_URL))


def page_words(page: Page, limit: int, find: str = "") -> str:
    """Une page telle qu'elle la lit : son onglet, son texte cité, la suite s'il y en a une ; ce qui l'arrête d'abord."""
    said = [named(page.tab)]
    if page.wall:
        said.append(phrase(f"browser.wall.{page.wall}"))
    if find:
        said.append(phrase("browser.page.found", find=inert(find, 100), count=max(0, page.found)))
    body = cite(page.text, limit)
    if body:
        said += [phrase("browser.page.head", start=page.start, end=page.end, total=page.total) if not find
                 else phrase("browser.page.around"), body]
    elif not page.wall and not find:
        said.append(phrase("browser.page.empty"))
    if not find and page.end < page.total:
        said.append(phrase("browser.page.more", tab=page.tab.tab, start=page.end))
    if page.frames:
        said.append(phrase("browser.page.frames", sites=", ".join(page.frames)))
    return "\n".join(said)


def shown(got: Answer, limit: int, find: str = "") -> ToolResult:
    if not got.ok or got.page is None:
        return why(got) if not got.ok else refused(phrase("browser.why.unreadable"))
    # une page qui demande un contrôle n'est pas lue : ce n'est pas du travail fait
    return ToolResult(ok=not got.page.wall, content=page_words(got.page, limit, find), floor=FLOOR)


def address(raw: str) -> str:
    """L'adresse à ouvrir (« exemple.fr » devient https://exemple.fr), ou vide : seulement https, sans identifiant ni
    port à part."""
    text = raw.strip()
    text = text if "://" in text else f"https://{text}"
    try:
        parts = urlsplit(text)
        plain = parts.scheme.lower() == "https" and "." in (parts.hostname or "") and parts.port in (None, 443)
    except ValueError:
        return ""
    return text if plain and parts.username is None and parts.password is None and not any(
        ch.isspace() or ord(ch) < 32 for ch in text) else ""


class TabsArgs(BaseModel):
    pass


class OpenArgs(BaseModel):
    url: str = Field(default="", max_length=URL_MAX, description=phrase("browser.tools.open.url"))
    tab: int = Field(default=0, ge=0, description=phrase("browser.tools.open.tab"))
    link: int = Field(default=0, ge=0, description=phrase("browser.tools.open.link"))


class ReadArgs(BaseModel):
    tab: int = Field(ge=1, description=phrase("browser.tools.read.tab"))
    start: int = Field(default=0, ge=0, description=phrase("browser.tools.read.start"))
    find: str = Field(default="", max_length=100, description=phrase("browser.tools.read.find"))


class CloseArgs(BaseModel):
    tab: int = Field(ge=1, description=phrase("browser.tools.close.tab"))


@BROWSER.tool(LIST_TABS, description=phrase("browser.tools.tabs.description"),
              label=phrase("browser.tools.tabs.label"), args=TabsArgs, bundle=c.BUNDLE, episodes=EPISODES,
              owner_only=True, outside=True, here=in_talk)
async def browser_tabs(args: TabsArgs, ctx: Any) -> Any:
    got = desk(ctx, LIST_TABS)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    answer = await port.ask(person, TABS)
    if not answer.ok:
        return why(answer)
    sites = port.sites(person)
    lines = [phrase("browser.tools.tabs.all_sites") if sites.all
             else phrase("browser.tools.tabs.sites", sites=", ".join(sites.hosts[:SHOWN_SITES])) if sites.hosts
             else phrase("browser.tools.tabs.no_site")]
    lines += [phrase("browser.tools.tabs.head"), *(
        "- " + named(t) + (phrase("browser.tools.tabs.lent") if t.lent else "") for t in answer.tabs)] \
        if answer.tabs else [phrase("browser.tools.tabs.none")]
    return ToolResult(content="\n".join(lines), floor=FLOOR)


@BROWSER.tool(OPEN_PAGE, description=phrase("browser.tools.open.description"),
              label=phrase("browser.tools.open.label"), args=OpenArgs, bundle=c.BUNDLE, episodes=EPISODES,
              owner_only=True, outside=True, here=in_talk)
async def browser_open(args: OpenArgs, ctx: Any) -> Any:
    got = desk(ctx, OPEN_PAGE)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    if bool(args.url.strip()) == bool(args.link) or (args.link and not args.tab):
        return refused(phrase("browser.tools.open.one"))
    limit = params_of(ctx.frame).shown_chars
    if args.link:
        return shown(await port.ask(person, OPEN, {"tab": args.tab, "ref": args.link, "max": limit}), limit)
    url = address(args.url)
    if not url:
        return why(Answer(False, ADDRESS))
    return shown(await port.ask(person, OPEN, {"url": url, "tab": args.tab, "max": limit}), limit)


@BROWSER.tool(READ_PAGE, description=phrase("browser.tools.read.description"),
              label=phrase("browser.tools.read.label"), args=ReadArgs, bundle=c.BUNDLE, episodes=EPISODES,
              owner_only=True, outside=True, here=in_talk)
async def browser_read(args: ReadArgs, ctx: Any) -> Any:
    got = desk(ctx, READ_PAGE)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    limit, find = params_of(ctx.frame).shown_chars, args.find.strip()
    return shown(await port.ask(person, READ, {"tab": args.tab, "start": args.start, "find": find, "max": limit}),
                 limit, find)


@BROWSER.tool(CLOSE_TAB, description=phrase("browser.tools.close.description"),
              label=phrase("browser.tools.close.label"), args=CloseArgs, bundle=c.BUNDLE, episodes=EPISODES,
              owner_only=True, here=in_talk)
async def browser_close(args: CloseArgs, ctx: Any) -> Any:
    got = desk(ctx, CLOSE_TAB)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    answer = await port.ask(person, CLOSE, {"tab": args.tab})
    return phrase("browser.tools.close.done") if answer.ok else why(answer)
