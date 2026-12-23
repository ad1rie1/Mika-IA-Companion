"""Ce dont elle parle en passant (ADR 0384) : un mail important qu'elle n'avait pas encore dit à sa propriétaire, et
que son message nomme, n'a plus à être annoncé.

Une initiative dont un mail est l'objet se compte par sa provenance (``_announced``). Ailleurs — une réponse, une
initiative pour autre chose —, ses mails non lus sont sous ses yeux sans qu'elle en parle toujours : les tenir pour
dits parce qu'ils étaient montrés en perdrait. Le code constate donc ce que son message a nommé : deux indices parmi
l'expéditeur, chaque mot de l'objet ou du résumé, et le fait de parler de courrier — un prénom seul ne suffit pas,
elle peut parler d'Alice sans parler de son mail. Dans le doute, le mail reste à dire : elle le dira le soir, en voyant
ce qu'elles se sont déjà raconté.
"""

from __future__ import annotations

from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.kernel.events import Draft
from mika.kernel.frame import Frame
from mika.plugins.email import EMAIL, TOLD, EmailState, Seen, name_of, params_of, untold
from mika.vocab.episodes import Kind
from mika.vocab.phrasebook import phrase
from mika.vocab.words import stems

#: tant d'indices (l'expéditeur, un mot de l'objet ou du résumé, « mail ») pour qu'un message parle d'un mail
CLUES = 2
#: parler de courrier : un indice, jamais à lui seul
MAIL_WORDS = frozenset(stems("mail mails email emails courrier"))
#: ce qui, dans le nom d'un expéditeur, ne nomme personne (« Service client Orange », « no-reply »)
NOBODY = frozenset(stems(" ".join((
    "mail", "mails", "email", "courrier", "message", "messages", "service", "services", "client", "clients",
    "contact", "info", "infos", "support", "équipe", "team", "noreply", "reply", "newsletter", "notification",
    "notifications", "information", "compte", "account", "customer", "alerte", "alertes", "les", "des", "une", "the",
    "and",
)), min_len=3))


def names(said: set[str], m: Seen, summary: str) -> bool:
    """Ce qu'elle a dit (ses mots, en radicaux) parle-t-il de ce mail : ``CLUES`` indices, dont au moins son expéditeur
    ou un mot de son objet ou de son résumé (``summary``, la ligne remarquée)."""
    sender = stems(name_of(m.sender), min_len=3) - NOBODY
    line = stems(phrase("email.noticed.line", who="", where="", subject=""))
    own = bool(said & sender) + len(said & (stems(summary) - line - sender - NOBODY))
    return own > 0 and own + bool(said & MAIL_WORDS) >= CLUES


@EMAIL.interpret(rt.UTTERANCE)
def _spoken_of(s: EmailState, frame: Frame, ev: Any, ports: Any) -> list[Draft[Any]]:
    """Elle vient de parler à une propriétaire : ceux de ses mails importants pas encore dits que son message nomme."""
    d = ev.data
    if d.kind not in (Kind.REPLY, Kind.INITIATIVE) or not d.visible or not d.target or not d.text.text:
        return []
    p = params_of(frame)
    waiting = {ref: m for ref, m in s.mails.items() if untold(m, p)}
    store = ports.get("store") if ports else None
    if not waiting or store is None or not frame.get(identity_c.SPEAKS_AS_OWNER(d.target)):
        return []
    said = stems(d.text.text, min_len=3)
    texts = store.content([m.summary_ref for m in waiting.values() if m.summary_ref])
    told = tuple(sorted(ref for ref, m in waiting.items() if names(said, m, texts.get(m.summary_ref) or "")))
    return [TOLD.draft(mails=told)] if told else []
