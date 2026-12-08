"""Souvenirs, pensées et reprises fictifs pour relire la console sur une vie temporaire."""

from sqlalchemy import select

from mika.contracts import attention as a
from mika.contracts import memory as m
from mika.contracts import runtime as rt
from mika.contracts import transcript as transcript_c
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content, Origin


async def inner(kernel) -> None:
    # Appelé après activity() : l'ordonnanceur est arrêté, aucune extraction n'est exécutée.
    now = kernel.mind.clock.now()

    async def emit(owner, drafts):
        return await kernel.mind.append(drafts, emitter=owner, origin=Origin.GENESIS,
                                        correlation="apercu-vie-interieure")

    source = await emit("runtime", [rt.PERCEPTION_RECEIVED.draft(handle="user_1", channel="web", addressed=False,
        text=Content.of("Pour le stream, je préfère un programme court. On garde un temps pour les questions à la fin. "
                        "Le projet de jeu reste confidentiel pour le moment."))])
    refs = source.seqs
    await emit("memory", [
        m.REMEMBERED.draft(text=Content.of("Adrien veut un stream facile à suivre : quelques sujets bien préparés, "
            "puis un vrai moment pour répondre au chat.\n\nIl préfère laisser respirer le programme."),
            about=("user_1",), told_by=("user_1",), sources=refs, sensitivity=1, emotion="curious"),
        m.REMEMBERED.draft(text=Content.of("Le nouveau jeu d’Adrien n’est pas encore annoncé. Je garde les détails entre nous."),
            about=("user_1",), told_by=("user_1",), sources=refs, sensitivity=3, secret=True),
        m.REMEMBERED.draft(text=Content.of("Béa était fatiguée lors de notre dernier échange. On s’est quittées en se disant à demain."),
            about=("user_2",), told_by=("user_2",), sensitivity=2, emotion="sad"),
    ])
    belief = await emit("memory", [m.BELIEVED.draft(text=Content.of("Adrien préfère des streams longs et très détaillés."),
        about=("user_1",), origin=m.INFERRED, confidence=0.4, sources=refs)])
    await emit("memory", [m.BELIEVED.draft(text=Content.of("Adrien préfère un programme de stream court, avec des questions à la fin."),
        about=("user_1",), origin=m.TOLD, source="user_1", confidence=0.9, sources=refs, replaces=belief.seqs[0])])
    # son entourage (ADR 0358) : des croyances qui disent un lien — une phrase qui relie deux personnes à quelqu'un,
    # quelqu'un que deux phrases lui relient, un lien fini, un lien dit par l'autre bout, un autre gardé secret
    hugo, clara, karim, lea = (f"name:user_1:{name}" for name in ("hugo", "clara", "karim", "lea"))

    def tie(subject, other, kind, status="active"):
        return m.Relation(subject=subject, other=other, kind=kind, status=status)

    await emit("memory", [
        m.BELIEVED.draft(text=Content.of("Adrien connaît Karim et Léa par l’asso de jeux de société où il va le jeudi soir."),
            about=("user_1", karim, lea), told_by=("user_1",), sources=refs,
            relations=(tie("user_1", karim, "acquaintance"), tie("user_1", lea, "acquaintance"))),
        m.BELIEVED.draft(text=Content.of("Hugo est le fils d’Adrien, il a 7 ans ; sa mère s’appelle Clara."),
            about=("user_1", hugo, clara), told_by=("user_1",), sources=refs, sensitivity=2,
            relations=(tie("user_1", hugo, "family"), tie(clara, hugo, "family"))),
        m.BELIEVED.draft(text=Content.of("Adrien et Clara sont séparés depuis deux ans ; Hugo est chez lui un week-end sur deux."),
            about=("user_1", clara, hugo), told_by=("user_1",), sources=refs, sensitivity=2,
            relations=(tie("user_1", clara, "partner", "ended"),)),
        m.BELIEVED.draft(text=Content.of("Béa et Adrien sont amis depuis le lycée."), about=("user_2", "user_1"),
            told_by=("user_2",), relations=(tie("user_2", "user_1", "friend"),)),
        m.BELIEVED.draft(text=Content.of("Béa dessine les personnages du nouveau jeu d’Adrien."), about=("user_2", "user_1"),
            told_by=("user_1",), sources=refs, sensitivity=3, secret=True,
            relations=(tie("user_2", "user_1", "colleague"),)),
    ])
    # ce qu'elle pense de Béa (ADR 0361) : un avis préliminaire sur ce qu'en dit Adrien, revu en forgé à leur
    # conversation (une de ses répliques à Béa parmi ses sources : « dit à Bea »), et un autre, préliminaire, jamais dit
    t = transcript_c.thread_table()
    rows = kernel.mind.store.query_mind(select(t.c.id, t.c.role).where(t.c.person == "user_2").order_by(t.c.id))
    talked = tuple(int(i) for i, role in rows if role == "user")[:1] + tuple(
        int(i) for i, role in rows if role == "assistant")[:1]

    def heard(text, *, by="user_1", **more):
        """Un avis préliminaire sur Béa, né de ce qu'en dit ``by`` : son secret, une confidence."""
        return m.BELIEVED.draft(text=Content.of(text, level=3), about=("user_2",), told_by=(by,), heard_by=(by,),
                                origin=m.OWN_PRELIMINARY, knowledge_kind="opinion", secret=True, sensitivity=3,
                                **{"sources": refs, **more})

    first = await emit("memory", [heard("Béa a l'air froide, d'après ce qu'en dit Adrien.")])
    await emit("memory", [heard("Je trouve que Béa en fait trop pour son frère ; il ne lui rend pas la pareille.")])
    await emit("memory", [m.BELIEVED.draft(
        text=Content.of("Je trouve Béa drôle et franche, même quand ça pique.", level=2), about=("user_2",), told_by=("user_2",), heard_by=("user_2",), origin=m.OWN_FORMED, knowledge_kind="opinion",
        sensitivity=2, sources=talked or refs, replaces=first.seqs[0])])
    promises = await emit("memory", [
        m.PROMISE_NOTICED.draft(text=Content.of("Relire le programme du stream avec Adrien."), to="user_1", due=now + DAY, sources=refs),
        m.PROMISE_NOTICED.draft(text=Content.of("Préparer une première liste de sujets pour Adrien."), to="user_1", sources=refs),
        m.PROMISE_NOTICED.draft(text=Content.of("Retrouver les anciennes maquettes pour Béa."), to="user_2"),
    ])
    await emit("memory", [m.PROMISE_RESOLVED.draft(promise=promises.seqs[1], status=m.HONORED),
        m.PROMISE_RESOLVED.draft(promise=promises.seqs[2], status=m.DROPPED),
        m.EVENT_NOTED.draft(text=Content.of("Le prochain stream d’Adrien."), when=now + 2 * DAY,
                           about=("user_1",), sources=refs),
        m.EXTRACTION_DEFERRED.draft(key=refs[0], messages=refs, about=("user_1",), status=m.RETRY_REVIEW, attempts=3,
            failure_code=m.PROVIDER_ERROR, detail=Content.of("Le modèle de relecture n’a pas répondu. "
                "Le message source est conservé ; ce passage pourra être relu quand le fournisseur sera disponible.")),
    ])
    await emit("attention", [
        a.THOUGHT_BORN.draft(text=Content.of("J’aimerais trouver une ouverture simple pour le stream d’Adrien. "
            "Un exemple concret aiderait le chat à entrer dans le sujet."), emotion="curious", intensity=0.7,
            origin=a.EXCHANGE, about=("user_1",), source=refs[0]),
        a.THOUGHT_BORN.draft(text=Content.of("Béa avait l’air fatiguée. Je me demande si elle a pu se reposer."),
            emotion="thinking", intensity=0.45, origin=a.CONCERN, about=("user_2",)),
        a.THOUGHT_BORN.draft(text=Content.of("Cette idée de titre me préoccupait, mais elle a perdu de son importance."),
            emotion="neutral", intensity=0.001, origin=a.EXCHANGE, about=("user_1",)),
        a.EXPECTATION_MET.draft(kind=a.PROMISE, person="user_1", since=now - HOUR, ref=promises.seqs[1]),
    ])
