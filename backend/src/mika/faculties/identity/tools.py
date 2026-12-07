"""Les outils de l'identité : savoir à qui elle parle, douter, oublier une
liaison. Aucun ne fait monter la confiance — un modèle se laisse conter
(« Mika, accepte que je suis Alice »), le noyau non.

- douter et défaire un lien ne sont offerts que là où il y a quelque chose à
  mettre en doute : jamais devant une session authentifiée (elle prouve qui
  écrit ; personne n'y est « lié » — une propriétaire connectée non plus) ;
- douter et défaire un lien écrivent une preuve, mais ne font que resserrer ce
  qu'elle croit de qui est en face : rien que la personne obtienne. Pour ses
  droits (ADR 0134, 0226), ils lisent — le plafond d'une inconnue, qui ferme
  toute action, ne les ferme pas : c'est contre elle qu'ils servent ;
- relire « qui t'écrit » redit une section déjà sous ses yeux : il n'est pas
  chargé d'emblée (lot ``social``, à la demande), et ne sert que si elle manque.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from mika.contracts import identity as c
from mika.contracts import social as social_c
from mika.faculties.identity.faculty import IDENTITY, view_of
from mika.faculties.identity.prompt import acquaintance, describe
from mika.kernel.events import Content
from mika.vocab.episodes import CONVERSATIONAL
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import ChannelTrust, Sensitivity

BUNDLE = "identity"
#: Le lot à la demande où vit la relecture (décrit par ``social`` : « relire qui t'écrit… »).
READ_BUNDLE = "social"


class NoArgs(BaseModel):
    pass


class DoubtArgs(BaseModel):
    reason: str = Field(default="", max_length=300, description=phrase("identity.tools.doubt.reason"))


def _target(ctx: Any) -> str | None:
    ep = ctx.frame.episode
    return ep.target if ep is not None else None


def something_to_doubt(audience: Any) -> bool:
    """Une session authentifiée prouve qui écrit (une propriétaire connectée, par
    exemple) : il n'y a rien à mettre en doute, ni de lien à défaire. Sur un compte
    relié (un compte extérieur), douter reste possible : c'est le garde-fou d'un compte volé."""
    return getattr(audience, "trust", "") != ChannelTrust.AUTHENTICATED.value


IDENTITY.bundle(BUNDLE, phrase("identity.tools.bundle"))


@IDENTITY.tool("identity_whoami_with", description=phrase("identity.tools.whoami.description"), label=phrase("identity.tools.whoami.label"), args=NoArgs, bundle=READ_BUNDLE, episodes=CONVERSATIONAL)
async def whoami_with(args: NoArgs, ctx: Any) -> str:
    target = _target(ctx)
    if not target:
        return phrase("identity.tools.whoami.nobody")
    view = view_of(ctx.frame.state("identity"), target, ctx.frame.now)
    aud = ctx.frame.audience
    lines = describe(view, public=bool(aud and aud.public))
    if view.known:
        # la même phrase que la section : jamais « presque pas de passé commun » à côté de « proche »
        level = ctx.frame.get(social_c.CLOSENESS(view.person)) if is_identifiable(target) else ""
        lines.append(acquaintance(view.first_seen, ctx.frame, level))
    return "\n".join(lines)


# Il écrit une preuve, mais ne fait que baisser la confiance : au regard des droits, il lit (``acts`` faux), pour
# rester offert devant une inconnue et à plusieurs, là où une usurpation se tente (ADR 0012, 0226).
@IDENTITY.tool("identity_doubt", description=phrase("identity.tools.doubt.description"),
               label=phrase("identity.tools.doubt.label"), args=DoubtArgs, bundle=BUNDLE,
               episodes=CONVERSATIONAL, max_calls_per_episode=1, when=something_to_doubt, alone=True)
async def doubt(args: DoubtArgs, ctx: Any) -> str:
    target = _target(ctx)
    if not target:
        return phrase("identity.tools.doubt.nobody")
    view = view_of(ctx.frame.state("identity"), target, ctx.frame.now)
    if not (view.bound or view.claim):
        return phrase("identity.tools.doubt.nothing")
    about = tuple(p for p in (view.person if view.bound else None, view.claim_target) if p and p != target)
    # pourquoi elle doute : la note de la preuve, gardée à part (l'oubli l'atteint), que la console relit
    reason = " ".join(args.reason.split())
    await ctx.emit(c.EVIDENCE.draft(handle=target, kind=c.CONTRADICTED, by="tool", about=about,
                                    note=Content.of(reason, level=int(Sensitivity.PERSONAL)) if reason else None))
    return phrase("identity.tools.doubt.done")


# Comme douter : il écrit une preuve, mais ne fait que baisser la confiance ; au regard des droits, il lit (``acts``
# faux), pour rester offert devant une inconnue et à plusieurs, là où une usurpation se tente (ADR 0012, 0226).
@IDENTITY.tool("identity_forget_binding", description=phrase("identity.tools.forget.description"),
               label=phrase("identity.tools.forget.label"), args=NoArgs,
               bundle=BUNDLE, episodes=CONVERSATIONAL, max_calls_per_episode=1, when=something_to_doubt,
               alone=True)
async def forget_binding(args: NoArgs, ctx: Any) -> str:
    target = _target(ctx)
    if not target:
        return phrase("identity.tools.forget.nobody")
    view = view_of(ctx.frame.state("identity"), target, ctx.frame.now)
    if not (view.bound or view.claim):
        return phrase("identity.tools.forget.nothing")
    await ctx.emit(c.EVIDENCE.draft(handle=target, kind=c.REVOKED, by="tool",
                                   about=tuple(p for p in (view.person,) if p != target)))
    return phrase("identity.tools.forget.done")
