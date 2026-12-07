"""Un fichier qu'un serveur du système rend tel quel : un PDF lu par ``mcp_web_read`` (ADR 0347).

Le serveur ``web`` n'a que la bibliothèque standard : il ne sait pas lire un PDF, il le rend tel quel
(``ports.mcp.ToolFile``). Ici, son texte est extrait au bord, par le même chemin qu'une pièce reçue (le port
``preprocess``, ``study``), puis :

- il est gardé comme une pièce (``mcp.fetched``, que la faculté ``attachments`` réduit comme ``attachments.kept``) :
  ses octets dans le port des pièces, sous la clé de la personne pour qui elle l'a lu (vide : pour elle, au travail),
  son nom, son texte et son adresse au journal, des contenus que l'oubli atteint. Les mêmes octets lus pour la même
  personne ne font qu'une pièce. Elle le rouvre page par page avec ``attachment_open`` ; la personne en reprend la
  copie comme celle d'une pièce qu'elle a envoyée ;
- la réponse de l'outil en montre la fenêtre demandée, comme une page (``start``, ``max_chars``, ``find`` : le
  serveur les rend dans ``_meta``) — un PDF se lit ainsi partout où elle lit le web, même là où les outils des pièces
  ne sont pas en main (un projet, un réveil, une tâche).

Rien n'est gardé quand ce qu'elle lit de ce service ne se garde pas (``keep`` « rien »), ni hors d'un épisode. Le texte
extrait est une donnée venue d'ailleurs : la boucle le cite (``outside``), jamais une consigne.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any
from urllib.parse import unquote, urlsplit

from mika.contracts import attachments as attachments_c
from mika.contracts import identity as identity_c
from mika.contracts import mcp as c
from mika.kernel.events import Content
from mika.kernel.facts import UnknownFact
from mika.kernel.forms import safe_name
from mika.kernel.guards import Superseded
from mika.ports.mcp import ToolFile
from mika.ports.preprocess import Upload, inert, visible
from mika.vocab.access import KEEP_LEVELS
from mika.vocab.episodes import CONVERSATIONAL, is_work_target
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: la fenêtre de son texte qu'elle lit, comme une page lue par le serveur ``web`` : par défaut et au plus ; et ce que
#: ``find`` montre avant le passage trouvé
DEFAULT_CHARS, MAX_CHARS, FIND_BEFORE = 3500, 20_000, 200
#: entre deux fichiers rendus par un même appel (comme entre deux pages de ``read_pages``)
BETWEEN = "\n\n———\n\n"


def name_of(uri: str) -> str:
    """Le nom d'une pièce trouvée : le dernier morceau de son adresse (« rapport-2025.pdf »), sinon son hôte."""
    parts = urlsplit(uri)
    name = safe_name(unquote(parts.path.rstrip("/").rpartition("/")[2])) or safe_name(parts.hostname or "")
    name = name or "document"
    return name if name.lower().endswith(".pdf") else f"{name}.pdf"


def holder_of(frame: Any) -> str:
    """Pour qui elle le lit : l'adresse de la personne en face ; vide quand elle travaille seule (un projet, un but,
    une tâche, un réveil)."""
    ep = frame.episode
    target = (ep.target or "") if ep is not None and ep.kind in CONVERSATIONAL else ""
    return target if is_identifiable(target) and not is_work_target(target) else ""


def text_max(frame: Any) -> int:
    """Ce qu'elle garde, au plus, du texte d'une pièce (le réglage de la faculté des pièces)."""
    try:
        return int(frame.get(attachments_c.TEXT_MAX))
    except UnknownFact:  # une composition sans la faculté des pièces : son défaut
        return attachments_c.TEXT_DEFAULT


async def read_files(files: Sequence[ToolFile], ctx: Any, keep: str) -> tuple[bool, str]:
    """(lu, ce qu'elle en lit) : chaque fichier gardé comme une pièce, puis la fenêtre demandée de son texte. Lu :
    au moins un fichier montre du texte."""
    said = [await _one(f, ctx, keep) for f in files]
    return any(ok for ok, _text in said), BETWEEN.join(text for _ok, text in said)


async def _one(f: ToolFile, ctx: Any, keep: str) -> tuple[bool, str]:
    name = name_of(f.uri)
    reader = ctx.ports.get("preprocess")
    studied = (await reader.study(Upload(name, f.mime, f.data), max_chars=text_max(ctx.frame))
               if reader is not None else None)
    if studied is not None and not studied.read and studied.transient:
        return False, phrase("mcp.files.later", name=inert(name, 120))
    text = visible(studied.text).strip() if studied is not None and studied.read else ""
    ref = await keep_piece(f, name, text, ctx, keep)
    head = [phrase("mcp.files.head", name=inert(name, 120), url=inert(f.uri, 300), chars=len(text))]
    if ref:
        head.append(phrase("mcp.files.kept", ref=ref))
    if not text:
        why = (studied.error if studied is not None else "") or "?"
        return False, "\n".join([*head, phrase("mcp.files.unread", why=inert(why, 200))])
    ok, body = window(text, f.start, f.size, f.find)
    return ok, "\n".join(head) + "\n\n" + body


def window(text: str, start: int, size: int, find: str) -> tuple[bool, str]:
    """La fenêtre demandée de son texte, coupée à une fin de ligne ou de phrase, et où reprendre — comme une page.
    ``find`` : un peu avant la première fois que ces mots paraissent à partir de ``start`` (sans tenir compte des
    majuscules) ; absents, ce n'est pas lu (faux)."""
    size = min(MAX_CHARS, size or DEFAULT_CHARS)
    start = max(0, start)
    wanted = " ".join(find.split())
    if wanted:
        at = text.lower().find(wanted.lower(), start)
        if at < 0:
            shown = inert(wanted, 100)
            return False, (phrase("mcp.files.not_found_after", find=shown, start=start, chars=len(text)) if start
                           else phrase("mcp.files.not_found", find=shown, chars=len(text)))
        start = max(start, at - FIND_BEFORE)
    if start >= len(text):
        return True, phrase("mcp.files.past", chars=len(text))
    chunk = text[start:start + size]
    end = start + len(chunk)
    if end < len(text):  # couper à la fin d'une phrase ou d'une ligne, si possible
        cut = max(chunk.rfind("\n"), chunk.rfind(". "))
        if cut > size // 2:
            chunk, end = chunk[:cut + 1], start + cut + 1
    lines = [phrase("mcp.files.from", start=start)] if start else []
    tail = phrase("mcp.files.more", start=end, left=len(text) - end) if end < len(text) else phrase("mcp.files.end")
    return True, "\n".join([*lines, chunk.strip(), "", tail])


async def keep_piece(f: ToolFile, name: str, text: str, ctx: Any, keep: str) -> str:
    """Le garder comme une pièce (``mcp.fetched``) : les octets d'abord, puis l'événement ; une écriture supplantée
    efface ce qu'elle a posé. Rend son repère (vide : rien n'est gardé). Il attend son tour dans le lot de son message
    (``in_turn``, ADR 0346) avant de regarder si la pièce existe : deux lectures du même PDF écrites ensemble ne la
    posent pas deux fois, et la seconde, dédoublonnée, n'efface pas les octets de la première."""
    port = ctx.ports.get(attachments_c.PORT)
    if keep == "rien" or port is None or ctx.frame.episode is None:
        return ""
    await ctx.in_turn()
    handle = holder_of(ctx.frame)
    person = ctx.frame.get(identity_c.PERSON(handle)) if handle else ""
    about = tuple(k for k in (person,) if k and k != handle)
    file = attachments_c.file_id(handle, f.data)
    if await port.read(file, 1) is not None:
        return file[:8]  # déjà une pièce (trouvée, reçue, ou en train d'être lue) : les mêmes octets n'en font qu'une
    await port.put(file, f.data, subjects=tuple(k for k in (handle, *about) if k))
    level = KEEP_LEVELS.get(keep, int(Sensitivity.CONFIDENCE))
    try:
        commit = await ctx.emit(c.FETCHED.draft(
            file=file, handle=handle, name=Content.of(name, level=level), mime=f.mime, size=len(f.data),
            digest=hashlib.sha256(f.data).hexdigest(), kind=attachments_c.FILE,
            seen=Content.of(text, level=level) if text else None, read=bool(text), stored=True, sensitivity=level,
            about=about, source=Content.of(f.uri, level=level), dedupe_key=f"piece-trouvee:{file}"))
    except Superseded:
        await port.delete((file,))  # rien n'a été écrit : ses octets ne restent pas orphelins
        return ""
    if commit.deduped:  # trouvée déjà, puis retirée : sa ligne reste (ce qu'elle y avait lu), pas ses octets
        await port.delete((file,))
    return file[:8]
