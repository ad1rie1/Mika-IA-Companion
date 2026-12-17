"""Ce que partagent les fournisseurs qui passent par une CLI tenue en session : Claude Code (``claude -p``) et Codex
(``codex app-server``, ADR 0378).

Les deux reçoivent le fil en un seul message, gardent la boucle d'outils dans une session vivante, rendent leur
réponse en plusieurs passages, rangent leur état hors du dossier de données et relèvent le quota d'un abonnement :

- le fil replié (``fold``) : l'historique encadré, puis le dernier tour tel quel ; le bloc volatile y descend,
  encadré comme le pipeline l'encadre — ce qui vient d'ailleurs ne parle jamais avec l'autorité du système ;
- les résultats d'outils qui terminent une requête (``results_of``), suivis au plus d'un dernier mot du runtime
  (``closing_word``, « réponds maintenant ») ;
- la réponse depuis ses passages (``answer``, ADR 0157) ;
- le dossier des appels (``runtime_dir``), en mémoire et propre à l'utilisateur, refusé s'il passe par un dossier
  d'un autre compte (``foreign_owner``) ;
- le relevé du quota (``QuotaReading``), gardé d'un démarrage à l'autre et oublié quand sa fenêtre est passée
  (ADR 0127).
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from mika.adapters.llm.openai_compat import volatile_system
from mika.kernel.prompt import CONTEXT_FOOTER, CONTEXT_HEADER
from mika.ports.llm import Image, LLMRequest, Message
from mika.vocab.phrasebook import phrase


def runtime_dir(scope: str | os.PathLike[str] = "", kind: str = "claude-code") -> Path:
    """Où rangent les dossiers d'appel d'un fournisseur (``kind``) : sous ``XDG_RUNTIME_DIR`` (en mémoire, propre à
    l'utilisateur, hors de tout dossier sauvegardé), à défaut le dossier temporaire suffixé de l'uid ; un
    sous-dossier par ``scope`` (le dossier de données), pour que deux Mika ne purgent pas les appels l'une de
    l'autre."""
    base = os.environ.get("XDG_RUNTIME_DIR") or ""
    root = Path(base) / "mika" if base and Path(base).is_dir() else \
        Path(tempfile.gettempdir()) / f"mika-{os.getuid()}"
    tag = hashlib.sha256(str(Path(scope).resolve()).encode()).hexdigest()[:12] if str(scope) else "defaut"
    return root / kind / tag


def foreign_owner(path: Path) -> Path | None:
    """Le premier dossier du chemin (lui ou un parent existant) qui n'est ni à nous ni à root :
    un ``/tmp/mika-<uid>`` créé d'avance par un autre compte recevrait sinon nos prompts privés
    et nos jetons de session (il peut renommer ce qu'on crée chez lui). ``None`` : sûr."""
    uid = os.getuid()
    for p in (path, *path.parents):
        try:
            owner = os.lstat(p).st_uid
        except OSError:
            continue  # pas encore créé : on le créera, à nous
        if owner not in (uid, 0):
            return p
    return None


# ── Le fil en un message ─────────────────────────────────────────────


def fold(req: LLMRequest) -> tuple[str, tuple[Image, ...]]:
    """Le fil en un message, et les images de son dernier tour : l'historique, puis le dernier tour tel quel
    (il porte déjà l'état interne). Un bloc volatile que la requête porte encore dans son système
    (``system_volatile``, pas déjà encadré dans ce dernier tour) y descend, encadré comme le pipeline l'encadre :
    ce qui vient d'ailleurs ne parle jamais avec l'autorité du système."""
    turns = [m for m in req.messages if m.role in ("user", "assistant") and m.content.strip()]
    last = turns[-1] if turns and turns[-1].role == "user" else None
    history = turns[:-1] if last is not None else turns
    lines = [phrase("llm.thread.mine", text=m.content.strip()) if m.role == "assistant" else m.content.strip()
             for m in history]
    text = last.content if last is not None else ""
    volatile = volatile_system(req)
    if volatile:
        text = f"{CONTEXT_HEADER}\n{volatile}\n{CONTEXT_FOOTER}" + (f"\n\n{text}" if text.strip() else "")
    if lines:
        text = phrase("llm.thread.header") + "\n" + "\n".join(lines) + "\n" + phrase("llm.thread.footer") \
            + "\n\n" + text
    return text or phrase("llm.thread.silence"), (last.images if last is not None else ())


# ── Les résultats qui reviennent ─────────────────────────────────────


def _trailing_results(messages: Sequence[Message]) -> list[Message]:
    out: list[Message] = []
    for m in reversed(messages):
        if m.role != "tool":
            break
        out.append(m)
    return out[::-1]


def closing_word(messages: Sequence[Message]) -> str:
    """Le dernier mot du runtime après les résultats d'outils (« réponds maintenant ») : vide sinon."""
    if len(messages) >= 2 and messages[-1].role == "user" and messages[-2].role == "tool":
        return str(messages[-1].content or "")
    return ""


def results_of(messages: Sequence[Message]) -> list[Message]:
    """Les résultats d'outils qui terminent la requête — suivis, au plus, d'un dernier mot du runtime."""
    return _trailing_results(messages[:-1] if closing_word(messages) else messages)


# ── La réponse en passages ───────────────────────────────────────────

#: ce qui clôt une phrase : un texte qui s'arrête là, avant une recherche d'outil, est un préambule fini
_SENTENCE_END = ".!?…»\")"
#: un préambule fini qu'on écarte avant un outil (« je vérifie. », « Je regarde. ») est court ; au-delà, c'est le
#: début de la réponse (ADR 0157)
PREAMBLE_MAX = 60


def answer(texts: Sequence[str], result: str) -> str:
    """La réponse d'un tour, depuis ses passages. ``result`` ne porte que le dernier message du modèle : le dernier
    passage est rendu entier. Quand le modèle s'est interrompu au milieu d'une phrase pour chercher un outil (que la
    CLI exécute elle-même) et l'a reprise ensuite, le début de la réponse se perdait (sonde réelle du 2026-10-09 :
    « pas, et je ne connais pas ton équipe… ») : ce qui précède est rendu quand il s'arrête en pleine phrase, ou
    quand c'est un vrai début fini (en paragraphe à part) ; un préambule court et fini (« je vérifie. »,
    ``PREAMBLE_MAX``) reste écarté, comme sur l'API."""
    end, last = result.strip(), (texts[-1].strip() if texts else "")
    if not end or not last.endswith(end):
        return result
    tail = result if last == end else last
    before = "".join(texts[:-1])
    if not before.strip():
        return tail
    if before.rstrip()[-1] in _SENTENCE_END:
        if len(before.strip()) <= PREAMBLE_MAX:
            return tail
        return before.rstrip() + "\n\n" + last
    glue = "" if before[-1].isspace() else " "
    return before + glue + last


# ── Le quota d'un abonnement (ADR 0127) ──────────────────────────────


@dataclass(frozen=True, slots=True)
class QuotaReading:
    """L'usage d'une fenêtre de l'abonnement : sa part entamée (0 à 1) et l'instant (secondes Unix) où elle repart
    à zéro (0 : inconnu)."""

    window: str
    utilization: float
    resets_at: int = 0


def load_readings(path: Path) -> dict[str, QuotaReading]:
    """Le relevé gardé au dernier démarrage (vide : aucun ou illisible)."""
    try:
        rows = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    out: dict[str, QuotaReading] = {}
    for r in rows if isinstance(rows, list) else ():
        if isinstance(r, Mapping) and isinstance(r.get("window"), str) \
                and isinstance(r.get("utilization"), (int, float)) and isinstance(r.get("resets_at"), int):
            out[r["window"]] = QuotaReading(r["window"], float(r["utilization"]), r["resets_at"])
    return out


def save_readings(path: Path, readings: Mapping[str, QuotaReading]) -> None:
    """Le relevé, gardé pour le prochain démarrage : privé, écrit d'un bloc. Lève ``OSError``."""
    rows = [{"window": q.window, "utilization": q.utilization, "resets_at": q.resets_at} for q in readings.values()]
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(rows, f)
    os.replace(tmp, path)


def live_readings(readings: dict[str, QuotaReading], now: float | None = None) -> list[QuotaReading]:
    """Les lectures encore valables : une fenêtre réinitialisée (``resets_at`` passé) ne compte plus, et sort du
    relevé."""
    now = time.time() if now is None else now
    for key in [k for k, q in readings.items() if q.resets_at and q.resets_at <= now]:
        del readings[key]
    return list(readings.values())


def quota_hold(readings: dict[str, QuotaReading], ceiling: float, priority: int) -> str:
    """Un appel à cette priorité serait-il refusé d'avance ? La raison en mots, « » : il passerait. La conversation
    (priorité 0) passe toujours ; un plafond nul n'en retient aucun."""
    if ceiling <= 0 or priority == 0:
        return ""
    worst = max(live_readings(readings), key=lambda q: q.utilization, default=None)
    if worst is None or worst.utilization < ceiling:
        return ""
    return f"abonnement entamé à {worst.utilization:.0%} ({worst.window})"
