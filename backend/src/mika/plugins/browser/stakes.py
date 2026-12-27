"""Ce qu'un geste dans une page engage (ADR 0402) : payer, envoyer, publier, supprimer, s'engager, télécharger. Un tel
geste passe toujours par la carte de la personne, même quand elle a accordé le site pour 30 minutes.

Une page ne dit pas ce que fait son bouton : on juge sur son nom, puis sur ce qui l'entoure. Dans le doute, une carte.

- Un nom qui engage (« Payer », « Supprimer mon compte ») : une carte.
- Un nom qui n'engage pas (« Rechercher », « Ajouter au panier », « Tout refuser ») : rien de plus.
- Un autre nom (« Continuer », « C'est parti ») : ce que disent son formulaire, le titre et l'adresse de la page.
- Une page qui demande une carte bancaire, un bouton sans nom, une page dans une langue qu'on ne sait pas lire ici : une
  carte pour tout clic.

Remplir un champ n'engage rien : c'est le clic qui envoie. Cocher « j'accepte les conditions », si.
"""

from __future__ import annotations

import re

from mika.kernel.text import unaccented
from mika.ports.browser import CHECK, CLICK, ENTER, Plan, Step

PAY, SEND, PUBLISH, DELETE, COMMIT, DOWNLOAD, CONFIRM, UNNAMED, FOREIGN = (
    "pay", "send", "publish", "delete", "commit", "download", "confirm", "unnamed", "foreign")
#: dans l'ordre où la carte les nomme ; chacun a sa phrase (``browser.acts.stake.<code>``)
STAKES = (PAY, SEND, PUBLISH, DELETE, COMMIT, DOWNLOAD, CONFIRM, UNNAMED, FOREIGN)
#: les langues dont on sait lire les boutons ; une page qui n'en dit aucune est lue comme si
READ_IN = ("fr", "en", "")


def _words(*said: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(said) + r")\b")


#: ce qui engage, sur un texte sans accents, en minuscules
ENGAGES = {
    PAY: _words(r"pay(?:er|ez|e|ment|ments)?", "paiements?", r"achet\w+", "achats?", "buy", r"purchas\w+", r"command(?:er|ez)",
                r"(?:passer|valider|confirmer|finaliser)\b.{0,20}\bcommande", r"(?:place|submit|complete|confirm)\b.{0,12}\border",
                "order now", "check ?out", "reglement", r"regler (?:ma|la|mon|le)", r"abonne[rz]", "abonnement", r"subscri\w+",
                r"souscri\w+", "virement", r"vire[rz]", r"donat\w+", "faire un don", "je donne", "donate", r"encher\w+", "bid",
                "miser", "parier", "place bet", "top up", "upgrade", r"crediter"),
    SEND: _words(r"envo(?:yer|yez|ie|i)", "send", r"transmet\w+", r"repond(?:re|s|ez)", "reply", r"transfere[rz]", "forward",
                 r"postul\w+", "apply (?:now|for)", "inviter?", "contacter", "signaler", "report"),
    PUBLISH: _words(r"publie[rz]", "publish", r"poste[rz]", "post", r"tweet\w*", r"partage[rz]", "share", r"commente[rz]",
                    "(?:add|post|leave) (?:a )?comment", "laisser un avis", "(?:write|leave|submit) (?:a )?review",
                    "mettre en (?:ligne|vente)", "go live", r"suivre(?! (?:ma|mon|la|le|votre|une?)\b)", "follow", "j'aime", "like"),
    DELETE: _words(r"supprim\w+", r"effac\w+", r"delet\w+", r"eras\w+", r"detrui\w+", "vider", "empty", r"retire[rz]",
                   r"remov\w+", r"clotur\w+", r"(?:fermer|close)\b.{0,16}\b(?:compte|account)", r"desactiv\w+",
                   r"deactivat\w+", "disable", r"desinstall\w+", "uninstall", "bloquer", "block", "archiver?", r"revoqu\w+",
                   "revoke", "reset", r"reinitialis\w+"),
    COMMIT: _words(r"resili\w+", r"annule[rz] \w.*", r"cancel \w.*", r"signe[rz]", r"sign(?! ?(?:in|up|out|on)\b)",
                   r"accept\w*", r"agree\w*", r"approuv\w+", "approve", r"reserve[rz]?", "book", "prendre (?:un )?(?:rendez|rdv)",
                   r"[sm]'? ?inscri\w+", "inscription", "sign ?up", "register", r"cree[rz]\b.{0,14}\bcompte",
                   r"create\b.{0,14}\baccount", r"autorise[rz]", "authorize", "allow", r"deconn\w+", "log ?out", "sign ?out",
                   r"install\w*", r"active[rz]", "enable"),
    DOWNLOAD: _words(r"telecharg\w+", r"download\w*", r"exporte?[rz]?"),
}
#: ce qui conclut quelque chose sans dire quoi
CONCLUDES = re.compile(r"(?:je )?(?:confirm\w*|finalis\w+|termine[rz]|finish|done|oui|yes|proceed)\b")
#: ce qui n'engage à rien, quoi qu'il y ait autour
IDLE = re.compile(
    r"(?:re)?cherche[rz]?\b|search|find|filtre\w*|filter|trie[rz]?\b|sort|voir\b|view|show|affiche\w*|(?:en savoir )?plus\b|more\b|"
    r"ouvrir|open|fermer|close|ajouter au panier|add to (?:cart|bag|basket)|retour|back|precedent\w*|previous|menu|details?\b|"
    r"(?:tout )?refuse[rz]?\b|(?:reject|decline)|annuler$|cancel$|modifie[rz]|edit|choisi\w*|select|continuer sans|\d+$")
#: ce qu'un nom écarte (« Continuer sans accepter ») n'engage pas
WITHOUT = re.compile(r"\b(?:sans|without) \w+")
#: ce qu'accepter en cochant veut dire
ACCEPTS = _words(r"accept\w*", r"agree\w*", "cg[uv]s?", "conditions", "terms", r"consen\w+", r"autoris\w+", r"certifi\w+",
                 "reconnais", "atteste")


def _said(text: str) -> str:
    return " ".join(unaccented(text).lower().replace("’", "'").split())


def _engaged(text: str) -> list[str]:
    return [stake for stake, words in ENGAGES.items() if words.search(text)]


def _pressed(label: str, step: Step, plan: Plan) -> list[str]:
    """Ce qu'engage un clic sur ce qui porte ce nom."""
    name = _said(label)
    if not re.search(r"\w", name):
        return [UNNAMED]
    if got := _engaged(WITHOUT.sub(" ", name)):
        return got
    if CONCLUDES.match(name):
        return [CONFIRM]
    if step.pick or IDLE.match(name):
        return []
    return _engaged(_said(f"{step.near} · {plan.tab.title}"))


def _stakes(step: Step, plan: Plan) -> list[str]:
    if step.do == CHECK:
        return [COMMIT] if ACCEPTS.search(_said(step.label)) else []
    if step.do not in (CLICK, ENTER) or step.search:
        return []
    got = [SEND] if step.long else _pressed(step.send if step.do == ENTER else step.label, step, plan)
    if plan.pays:
        got.append(PAY)
    if plan.language.split("-")[0].split("_")[0].lower() not in READ_IN:
        got.append(FOREIGN)
    return got


def stakes(plan: Plan) -> tuple[str, ...]:
    """Ce qu'engagent les gestes d'un plan, dans l'ordre de ``STAKES`` ; vide : rien."""
    got = {s for step in plan.steps for s in _stakes(step, plan)}
    return tuple(s for s in STAKES if s in got)


__all__ = ["COMMIT", "CONFIRM", "DELETE", "DOWNLOAD", "FOREIGN", "PAY", "PUBLISH", "SEND", "STAKES", "UNNAMED", "stakes"]
