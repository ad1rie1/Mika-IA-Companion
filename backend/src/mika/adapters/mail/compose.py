"""Mettre un mail en forme, exactement comme il partira — pur, sans réseau.

- **L'expéditeur** de ce qu'elle écrit suit la voix du compte : ``Elle <boîte>``
  (en son nom : son nom d'expéditrice, sinon celui de sa persona), ``Elle (pour
  Adrien) <boîte>`` (en assistante), ``Adrien <boîte>`` (à sa place). Ce qu'une
  personne écrit elle-même (``by_hand``) part à son nom à elle : le nom de la
  boîte (``display_name``), sinon l'adresse seule, quelle que soit la voix
  (ADR 0339).
- **Le texte** : ce qui a été écrit, la signature du compte (séparée par
  ``-- ``), puis la citation du mail auquel on répond. La signature fait partie
  de la voix : ce qu'une personne écrit elle-même ne la porte qu'à sa place
  (« proprietaire ») ; en son nom ou en assistante, elle signe ce qu'elle écrit,
  pas ce que la personne écrit (ADR 0339).
- **Le fil** : ``In-Reply-To`` et ``References`` chaînées.
- **L'aperçu** (``preview``) est ce qu'un opérateur lit avant d'approuver ; son
  condensé épingle l'accord : ce qui partira est ce qui a été lu.
"""

from __future__ import annotations

import email.utils
import hashlib
from collections.abc import Iterable
from datetime import UTC, datetime, tzinfo
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

from mika.contracts.self_ import DEFAULT_NAME
from mika.kernel.language import COLON
from mika.kernel.translate import localized
from mika.ports.drafts import to_fill
from mika.ports.mail import AccountInfo, Draft, File, Mail, Preview, addresses, recipients_problem
from mika.vocab.phrasebook import phrase


def sender(account: AccountInfo, her: str = DEFAULT_NAME, *, by_hand: bool = False) -> str:
    """L'expéditeur tel qu'il partira ; ``her`` : son nom quand le compte ne lui en donne pas (celui de sa persona,
    que l'application passe — un adaptateur ne le lit pas lui-même). ``by_hand`` : une personne l'a écrit elle-même —
    il part sous le nom de la boîte, sinon sous l'adresse seule ; la voix ne régit que ce qu'elle écrit."""
    if by_hand:
        return hand_sender(account)
    her = (account.sender_name or her).strip()
    owner = account.display_name.strip()
    if account.voice == "proprietaire" and owner:
        name = owner
    elif account.voice == "assistante" and owner:
        name = phrase("mail.sender_for", her=her, owner=owner)
    else:
        name = her
    return email.utils.formataddr((name, account.address))


def hand_sender(account: AccountInfo) -> str:
    """L'expéditeur d'un mail écrit à la main depuis cette boîte : son nom (``display_name``), sinon l'adresse seule."""
    name = account.display_name.strip()
    return email.utils.formataddr((name, account.address)) if name else account.address


def _quote_head(sender: str, at: int, tz: tzinfo) -> str:
    """L'en-tête de la citation : « Le 30/09/2026 à 15:00, Adrien a écrit : » (sans date : « Adrien a écrit : »)."""
    if not at:
        return phrase("mail.quote", who=sender)
    dt = datetime.fromtimestamp(at / 1_000_000, tz=UTC).astimezone(tz)
    return phrase("mail.quote_dated", date=f"{dt:%d/%m/%Y}", time=f"{dt:%H:%M}", who=sender)


def final_text(body: str, account: AccountInfo, parent: Mail | None, *, quote: bool, tz: tzinfo = UTC,
               by_hand: bool = False) -> str:
    """Le texte tel qu'il partira ; ``by_hand`` : une personne l'a écrit elle-même — la signature, qui fait partie de
    la voix, ne s'y ajoute qu'à sa place (« proprietaire »)."""
    text = body.rstrip()
    signature = account.signature.strip() if not by_hand or account.voice == "proprietaire" else ""
    if signature:
        text += "\n\n-- \n" + signature
    if quote and parent is not None and parent.body.strip():
        cited = "\n".join("> " + line for line in parent.body.splitlines())
        text += f"\n\n{_quote_head(parent.sender, parent.date, tz)}\n{cited}"
    return text


def digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8", "replace")).hexdigest()[:32]


def blocked(draft: Draft, account: AccountInfo | None, text: str = "") -> str:
    """Pourquoi ce brouillon ne peut pas partir tel quel (vide : il peut). Un « [À COMPLÉTER »,
    sous n'importe quelle graphie, ne part jamais : ni dans le texte, ni dans l'objet, ni dans ce qui
    partirait vraiment (``text`` : signature et citation comprises)."""
    if account is None:
        return "ce compte n'existe plus"
    if not account.can_send:
        return "ce compte ne peut pas envoyer (serveur d'envoi manquant ou compte inactif)"
    if not addresses(draft.to):
        return "aucun destinataire valide"
    for label, field in (("destinataires", draft.to), ("copie", draft.cc)):
        problem = recipients_problem(field)
        if problem:  # une entrée sans adresse ne part jamais écartée en silence (ADR 0339)
            return f"{localized(label)}{COLON}{localized(problem)}"
    if to_fill(draft.body, draft.subject):
        return "il reste des passages à compléter ([À COMPLÉTER …])"
    if text and to_fill(text):
        return ("il reste un passage « [À COMPLÉTER » dans la signature ou dans le mail cité : retire-le, ou "
                "décoche la citation")
    return ""


def preview(draft: Draft, account: AccountInfo | None, parent: Mail | None, *, tz: tzinfo = UTC,
            her: str = DEFAULT_NAME, by_hand: bool = False) -> Preview:
    """Ce qui partira ; ``by_hand`` : une personne l'a écrit elle-même (son expéditeur ne suit pas la voix)."""
    who = sender(account, her, by_hand=by_hand) if account is not None else ""
    text = final_text(draft.body, account, parent, quote=draft.quote, tz=tz, by_hand=by_hand) \
        if account is not None else draft.body
    parent_id = parent.message_id if parent is not None else ""
    return Preview(sender=who, to=draft.to, cc=draft.cc, subject=draft.subject, text=text,
                   digest=digest(who, draft.to, draft.cc, draft.subject, text, parent_id),
                   blocked=blocked(draft, account, text) or ("le message cité est incomplet : ouvre sa fiche et charge le message intégral"
                           if draft.quote and parent is not None and not parent.complete else ""))


def message(shown: Preview, parent: Mail | None, message_id: str, *, when: datetime,
            in_reply_to: str = "") -> EmailMessage:
    """Le mail à envoyer, tel que l'aperçu le montre (``in_reply_to`` : le Message-ID
    auquel il répond quand ce mail-là n'est pas dans le cache)."""
    msg = EmailMessage()
    msg["From"] = shown.sender
    msg["To"] = shown.to
    if shown.cc:
        msg["Cc"] = shown.cc
    msg["Subject"] = shown.subject
    msg["Message-ID"] = message_id
    msg["Date"] = email.utils.format_datetime(when)
    if parent is not None:
        msg["In-Reply-To"] = parent.message_id
        refs = " ".join([*parent.references.split(), parent.message_id])
        msg["References"] = " ".join(refs.split()[-20:])
    elif in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(shown.text)
    return msg


def attach(msg: EmailMessage, files: Iterable[File]) -> None:
    """Joint ces pièces au mail ; un message transféré en pièce (``message/rfc822``) reste un message."""
    for file in files:
        if file.mime == "message/rfc822":
            msg.add_attachment(BytesParser(policy=policy.default).parsebytes(file.data), filename=file.name)
            continue
        maintype, _, subtype = file.mime.partition("/")
        msg.add_attachment(file.data, maintype=maintype or "application", subtype=subtype or "octet-stream",
                           filename=file.name)


#: le débit montant le plus lent sur lequel un mail lourd doit encore partir : 1 Mbit/s, en octets par seconde
SLOWEST_UPLINK = 125_000


def transfer_timeout(size: int, base: float) -> float:
    """Le délai d'une socket le temps d'écrire ``size`` octets : Python le compte pour toute l'écriture (``sendall``),
    pas paquet par paquet. Celui d'une commande (``base``) ne suffit pas à un mail lourd (ADR 0214)."""
    return max(base, size / SLOWEST_UPLINK)


def wire_size(msg: EmailMessage) -> int:
    """Ce que ce mail pèse à l'envoi, à quelques pour cent près, sans le mettre à plat une fois de plus."""
    return sum(len(part.get_payload() or "") for part in msg.walk() if not part.is_multipart())


def new_message_id(account: AccountInfo) -> str:
    return email.utils.make_msgid(domain=account.address.split("@")[-1] or "mika.local")
