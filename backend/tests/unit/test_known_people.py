"""Toute personne qu'elle connaît est une identité, qu'elle lui parle ou non (ADR 0351).

- une clé de sa mémoire désigne une personne qu'elle connaît seulement : un nom dont on lui a parlé, un expéditeur du
  téléphone de quelqu'un ; une liaison la relie à quelqu'un qui lui parle ou à une autre personne connue ;
- deux lectures : le registre (``identity.known``, ``identity.keys`` : retrouver, montrer, oublier) et le verdict
  (``identity.person`` : ce qu'une clé vaut devant qui écoute). **Relier n'ouvre rien** : seul un nom dont on lui a
  parlé, relié à quelqu'un qui lui parle, est su d'elle (ADR 0048) ; ce qu'un téléphone a montré reste à qui l'a
  montré (ADR 0120), et deux personnes connues réunies gardent chacune sa règle et sa présomption (ADR 0075) ;
- une liaison se garde comme elle a été dite et se lit de proche en proche ; détacher une clé emmène ce qui lui était
  relié ;
- une personne qu'elle connaît seulement n'a jamais d'adresse, et une clé de sa mémoire n'en est jamais une ;
- l'oubli défait ce qu'on avait relié ;
- une fiche de l'annuaire qui réunit deux personnes qu'elle connaît seulement les fait relier d'office (ADR 0355) :
  jamais vers quelqu'un qui lui parle, jamais ce qu'un opérateur a tenu à part ; séparée par une opératrice dans
  l'annuaire, la liaison faite d'office tombe, celle d'un opérateur reste.
"""

from __future__ import annotations

from types import SimpleNamespace

from mika.contracts import identity as identity_c
from mika.contracts import memory as mc
from mika.faculties.goals.prompt import life_of
from mika.faculties.identity.faculty import Directory, held_apart
from mika.faculties.identity.inspect import presumed_mentions
from mika.faculties.memory.inspect import person_keys, person_total
from mika.faculties.memory.speakers import mention_scope
from mika.kernel.events import Content, Origin
from mika.kernel.frame import Audience
from mika.ports.contacts import Held
from mika.runtime.operations import FIXED_FIELD, forget_subject, offered, perform
from mika.vocab.knowledge import knowns
from mika.vocab.lineage import admits
from mika.vocab.privacy import Sensitivity
from tests.fixtures.mika import connect, said
from tests.unit.test_identity_security import form, run, say

ARTHUR = f"name:{mention_scope('private:user_2')}:arthur"
ARTHUR_AGAIN = f"name:{mention_scope('room:salon')}:arthur"
ARTHUR_THIRD = f"name:{mention_scope('private:user_1')}:arthur"
ELO = "phone:abc123def456:Elo Petit Kolala"
ALICE = f"name:{mention_scope('private:user_2')}:alice martin"
CAROL = f"name:{mention_scope('private:user_2')}:carol"
CAROL_AGAIN = f"name:{mention_scope('room:salon')}:carol"
CAROL_THIRD = f"name:{mention_scope('private:user_1')}:carol"

#: une amie proche, en privé : tout ce qui est à elle lui est ouvert, rien d'autrui sans lien
CLOSE = int(Sensitivity.CONFIDENCE)


async def _known(kernel, key: str, text: str, by: str = "user_2", *, level: int = 1, secret: bool = False,
                 told_by: tuple[str, ...] | None = None) -> None:
    """Sa mémoire retient quelque chose de quelqu'un : la personne existe pour elle."""
    p = await say(kernel, said(by, text))
    await kernel.mind.append([mc.BELIEVED.draft(
        text=Content.of(text, level=level), about=(key,), sensitivity=level, source=by, secret=secret,
        told_by=told_by if told_by is not None else (by,), sources=(p.seq,))],
        emitter="memory", correlation=f"genese:{p.seq}", origin=Origin.GENESIS)


async def _people(kernel) -> None:
    await connect(kernel, "user_1", "Adrien", operator=True)
    await connect(kernel, "user_2", "Bob")
    await connect(kernel, "user_3", "Elo")
    await _known(kernel, ARTHUR, "Arthur vient de déménager à Nantes")
    await _known(kernel, ARTHUR_AGAIN, "Arthur cherche un nouveau travail")
    # ce que le téléphone de Bob a montré : l'expéditrice l'a écrit, Bob l'a montré
    await _known(kernel, ELO, "Elo part en vacances vendredi", told_by=(ELO, "user_2"))


def _facts(kernel, *keys: str) -> dict[str, tuple[str, str, tuple[str, ...]]]:
    """Par clé : ce qu'elle vaut devant qui écoute, sa personne au registre, toutes les clés de cette personne."""
    get = kernel.mind.frame().get
    return {k: (get(identity_c.PERSON(k)), get(identity_c.KNOWN(k)), get(identity_c.KEYS(k))) for k in keys}


def _hears(kernel, person: str, keys: tuple[str, ...], level: int = CLOSE) -> list[str]:
    """Ce que sa mémoire range sous ces clés et qui peut se dire à cette personne, en privé, à ce niveau."""
    frame, store = kernel.mind.frame(), kernel.mind.store
    v = mc.KNOWLEDGE
    rows = knowns(store.query_mind(mc.select_known().where(mc.concerning(v, keys)).order_by(v.c.id)),
                  mc.KNOWN_COLUMNS)
    audience = Audience(persons=(person,), public=False, level=level, witness_level=level, private_ok=True,
                        untied_level=int(Sensitivity.ANODYNE))
    resolve, presumed = identity_c.resolvers(frame.get)
    return [k.text for k in rows if admits(k.lineage, person, audience, resolve=resolve, presumed=presumed).ok]


def _all(person: str, *aliases: str) -> tuple[str, ...]:
    """Les clés d'une personne comme ``identity.keys`` les rend : la sienne, puis ce qu'on lui a relié, trié."""
    return (person, *sorted(aliases))


def _unite(kernel, key: str, same: str, nonce: str, **more: str):
    return perform(kernel, "identity.reunir", form(person=same, confirmed="on", **more), by="user_1", subject=key,
                   nonce=nonce)


def test_a_phone_sender_joins_someone_who_talks_and_nothing_opens(tmp_path):
    """« Elo », dont elle lit les messages sur le téléphone de Bob, c'est l'Elo qui lui écrit : un opérateur le dit
    sur la fiche de la clé. Le registre les réunit — ce qui montre, compte et oublie les trouve ensemble — mais rien
    ne s'ouvre : devant Elo, ce que le téléphone de Bob a montré n'est ni ses propres mots ni sa vie racontée ; Bob,
    qui l'a montré, l'entend toujours."""
    private = "Elo attend les résultats de son IRM"

    async def scenario(kernel, llm):
        await _people(kernel)
        await _known(kernel, ELO, private, level=int(Sensitivity.PERSONAL), told_by=(ELO, "user_2"))
        before = _facts(kernel, ELO, "user_3")
        asked = await perform(kernel, "identity.reunir", form(person="user_3"), by="user_1", subject=ELO, nonce="a")
        bound = await _unite(kernel, ELO, "user_3", "b")
        frame, store = kernel.mind.frame(), kernel.mind.store
        after = _facts(kernel, ELO, "user_3")
        seen = (identity_c.own_keys(frame.get, "user_3"), person_keys(frame, "user_3"),
                person_total(store, frame, "user_3"), [t for t, _l in life_of(store, frame, "user_3")],
                _hears(kernel, "user_3", after["user_3"][2]), _hears(kernel, "user_2", after["user_3"][2]))
        freed = await perform(kernel, "identity.denommer", form(name="Elo Petit Kolala"), by="user_1",
                              subject="user_3", nonce="c")
        return before, asked, bound, after, seen, freed, _facts(kernel, ELO, "user_3")

    before, asked, bound, after, seen, freed, at_last = run(tmp_path, scenario)
    assert before == {ELO: (ELO, ELO, (ELO,)), "user_3": ("user_3", "user_3", ("user_3",))}
    assert not asked.ok and "reste à qui l'a montré" in asked.errors["confirmed"]  # dit avant de confirmer
    assert bound.ok, bound
    # le registre la relie ; devant qui écoute, la clé du téléphone reste elle-même (ADR 0120)
    assert after == {ELO: (ELO, "user_3", ("user_3", ELO)), "user_3": ("user_3", "user_3", ("user_3", ELO))}
    own, console, total, life, to_her, to_bob = seen
    assert own == ("user_3",)  # ce qui se dit à elle ne lit pas ce qu'un téléphone a montré
    assert console == {"user_3", ELO} and total == 2  # sa fiche, elle, montre tout
    assert life == [] and private not in to_her  # ni sa vie racontée, ni ses propres mots
    assert private in to_bob  # Bob l'a montré : il l'entend
    assert freed.ok, freed
    assert at_last == before


def test_two_people_she_only_knows_are_one_and_each_keeps_its_rule(tmp_path):
    """L'« Arthur » de deux conversations : un opérateur dit que c'est le même, sur la fiche de l'un, en tapant sa
    clé — ou son nom, quand elle n'en connaît qu'un autre. Ni l'un ni l'autre ne lui parle ; aucun souvenir n'est
    réécrit ; devant qui écoute, chaque mention reste elle-même."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await _known(kernel, ARTHUR_THIRD, "Arthur a adopté un chien", by="user_1")
        spec = kernel.registry.actions["identity.reunir"]
        shown = [offered(kernel, spec, k) for k in (ARTHUR_AGAIN, "user_2")]
        vague = await _unite(kernel, ARTHUR_THIRD, "Arthur", "v")  # deux autres Arthur : lequel ?
        asked = await perform(kernel, "identity.reunir", form(person=ARTHUR), by="user_1", subject=ARTHUR_AGAIN,
                              nonce="a")
        done = await _unite(kernel, ARTHUR_AGAIN, ARTHUR, "b")
        named = await _unite(kernel, ARTHUR_THIRD, "Arthur", "c")  # il n'en reste qu'un autre : son nom suffit
        again = await _unite(kernel, ARTHUR, ARTHUR_THIRD, "d")  # la boucle
        rows = kernel.mind.store.query_mind("SELECT about FROM memory_items WHERE text LIKE '%nouveau travail%'")
        return (shown, vague, asked, done, named, again, _facts(kernel, ARTHUR, ARTHUR_AGAIN, ARTHUR_THIRD), rows,
                offered(kernel, spec, ARTHUR_AGAIN))

    shown, vague, asked, done, named, again, facts, rows, offered_again = run(tmp_path, scenario)
    assert shown == [True, False]  # jamais sur la fiche de quelqu'un qui lui parle
    assert not vague.ok and "plusieurs" in vague.errors["person"]
    assert not asked.ok and "une seule personne" in asked.errors["confirmed"]  # l'issue se dit avant de confirmer
    assert "Rien ne s'ouvre" in asked.errors["confirmed"]
    assert done.ok and named.ok, (done, named)
    assert not again.ok  # elle-même, par ses liaisons
    everyone = _all(ARTHUR, ARTHUR_AGAIN, ARTHUR_THIRD)
    assert facts == {k: (k, ARTHUR, everyone) for k in everyone}  # un registre, trois mentions devant qui écoute
    assert ARTHUR_AGAIN in str(rows) and ARTHUR not in str(rows).replace(ARTHUR_AGAIN, "")  # rien n'est réécrit
    assert offered_again is False  # sa clé désigne déjà quelqu'un


def test_a_binding_is_kept_as_said_and_read_link_by_link(tmp_path):
    """Arthur finit par lui écrire : relier l'un de ses noms à lui emmène ce qui était réuni à ce nom, et la
    confirmation le dit. Détacher ce nom l'emmène de même : « ces deux-là sont la même personne » reste entier."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await connect(kernel, "user_4", "Arthur")
        await _unite(kernel, ARTHUR_AGAIN, ARTHUR, "a")
        fixed = {FIXED_FIELD: ["key"], "key": [ARTHUR]}
        asked = await perform(kernel, "identity.nommer", {**form(name="Arthur"), **fixed}, by="user_1",
                              subject="user_4", nonce="b")
        bound = await perform(kernel, "identity.nommer", {**form(name="Arthur", confirmed="on"), **fixed},
                              by="user_1", subject="user_4", nonce="c")
        united = _facts(kernel, ARTHUR, ARTHUR_AGAIN, "user_4")
        names = dict(kernel.mind.frame().state("identity").names.items())
        freed = await perform(kernel, "identity.denommer", form(name="Arthur"), by="user_1", subject="user_4",
                              nonce="d")
        return asked, bound, united, names, freed, _facts(kernel, ARTHUR, ARTHUR_AGAIN, "user_4")

    asked, bound, united, names, freed, apart = run(tmp_path, scenario)
    assert not asked.ok and "la suit" in asked.errors["confirmed"]  # ce qui était réuni au nom est annoncé
    assert bound.ok and freed.ok, (bound, freed)
    everyone = _all("user_4", ARTHUR, ARTHUR_AGAIN)
    # un nom dont on lui a parlé, relié à quelqu'un qui lui parle, est su de lui (ADR 0048) — par la chaîne aussi
    assert united == {k: ("user_4", "user_4", everyone) for k in everyone}
    assert names == {ARTHUR: "user_4", ARTHUR_AGAIN: ARTHUR}  # comme on l'a dit
    assert apart["user_4"] == ("user_4", "user_4", ("user_4",))
    assert apart[ARTHUR] == (ARTHUR, ARTHUR, _all(ARTHUR, ARTHUR_AGAIN))
    assert apart[ARTHUR_AGAIN] == (ARTHUR_AGAIN, ARTHUR, _all(ARTHUR, ARTHUR_AGAIN))


def test_a_name_bound_to_an_address_follows_it_to_its_person(tmp_path):
    """« Alice », reliée à une adresse de passage qu'un opérateur relie ensuite à quelqu'un : le nom la suit. Une
    adresse qui disparaît rend le nom."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await _known(kernel, ALICE, "Alice Martin part vivre au Japon")
        await say(kernel, said("ext_9", "coucou", channel="external"))
        await say(kernel, said("ext_8", "bonjour", channel="external"))
        await kernel.mind.append([identity_c.NAME_BOUND.draft(name=ALICE, person="ext_9", by="operator")],
                                 emitter="identity", correlation="test")
        await kernel.mind.append([identity_c.LINKED.draft(handle="ext_9", person="user_3", by="operator")],
                                 emitter="identity", correlation="test")
        followed = _facts(kernel, ALICE, "user_3")
        await kernel.mind.append([identity_c.NAME_BOUND.draft(name=ARTHUR, person="ext_8", by="operator")],
                                 emitter="identity", correlation="test")
        await kernel.mind.append([identity_c.EXPIRED.draft(handle="ext_8", person="ext_8", last_seen=1)],
                                 emitter="identity", correlation="test")
        return followed, _facts(kernel, ARTHUR)

    followed, gone = run(tmp_path, scenario)
    everyone = ("user_3", "ext_9", ALICE)
    assert followed[ALICE] == ("user_3", "user_3", everyone)
    assert set(followed["user_3"][2]) == set(everyone)
    assert gone == {ARTHUR: (ARTHUR, ARTHUR, (ARTHUR,))}


def test_someone_she_only_knows_never_has_an_address(tmp_path):
    """Connaître n'est pas parler : ni adresse, ni joignable, ni propriétaire ; aucune adresse ne se relie à elle,
    et sa clé n'en devient jamais une — même si un événement le demandait."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await say(kernel, said("ext_9", "coucou", channel="external"))
        refused = await perform(kernel, "identity.relier", form(person=ARTHUR, confirmed="on"), by="user_1",
                                subject="ext_9", nonce="a")
        await kernel.mind.append([identity_c.LINKED.draft(handle="ext_9", person=ARTHUR, by="operator"),
                                  identity_c.LINKED.draft(handle=ELO, person="user_3", by="operator")],
                                 emitter="identity", correlation="test")
        frame = kernel.mind.frame()
        return refused, [(frame.get(identity_c.HANDLES(k)), frame.get(identity_c.REACHABLE(k)),
                          frame.get(identity_c.IS_OWNER(k)), frame.get(identity_c.IDENTITY(k)).known)
                         for k in (ARTHUR, ELO)], frame.get(identity_c.PERSON("ext_9")), \
            frame.get(identity_c.HANDLES("user_3")), _facts(kernel, ELO)

    refused, known, person, hers, elo = run(tmp_path, scenario)
    assert not refused.ok
    assert known == [((), (), False, False)] * 2
    assert person == "ext_9"
    assert ELO not in hers and elo == {ELO: (ELO, ELO, (ELO,))}  # une clé de sa mémoire n'est pas une adresse


def test_forgetting_undoes_what_was_bound(tmp_path):
    """Oublier une clé au milieu d'une chaîne libère ce qui lui était relié, sans toucher ce qu'elle désignait ;
    oublier une personne emporte ce que le registre lui a relié, et ce que sa mémoire en gardait."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await _known(kernel, ARTHUR_THIRD, "Arthur a adopté un chien", by="user_1")
        await _unite(kernel, ARTHUR_AGAIN, ARTHUR, "a")
        await _unite(kernel, ARTHUR_THIRD, ARTHUR_AGAIN, "b")
        await _unite(kernel, ELO, "user_3", "c")
        chained = _facts(kernel, ARTHUR_THIRD)
        await kernel.forget(ARTHUR_AGAIN)
        one = dict(kernel.mind.frame().state("identity").names.items())
        await forget_subject(kernel, "person", "user_3", by="user_1", action="oublier.person")
        state = kernel.mind.frame().state("identity")
        left = kernel.mind.store.query_mind("SELECT text FROM memory_items WHERE text LIKE '%vacances%'")
        return chained, one, dict(state.names.items()), dict(state.aliases.items()), left

    chained, one, names, aliases, left = run(tmp_path, scenario)
    assert chained == {ARTHUR_THIRD: (ARTHUR_THIRD, ARTHUR, _all(ARTHUR, ARTHUR_AGAIN, ARTHUR_THIRD))}
    assert one == {ELO: "user_3"}  # la troisième mention ne désigne plus une clé qui n'existe plus
    assert names == {} and aliases == {}
    assert left == []  # ce qu'un téléphone avait montré d'elle part avec elle


def test_uniting_neither_opens_nor_closes_a_presumption(tmp_path):
    """Trois « Carol » racontées, une Carol qui lui parle. Un opérateur a dit que la première n'était pas elle ; il
    réunit les trois. La réunion ne rouvre pas ce qu'il avait écarté, et n'ôte à aucune sa présomption : chaque
    mention garde la sienne (ADR 0075), et l'oubli de Carol emporte celles qu'on présume être elle."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await connect(kernel, "user_6", "Carol")
        for key, by in ((CAROL, "user_2"), (CAROL_AGAIN, "user_2"), (CAROL_THIRD, "user_1")):
            await _known(kernel, key, "Carol a changé de travail", by=by)
        await kernel.mind.append([identity_c.NAME_DISMISSED.draft(name=CAROL, person="user_6", by="operator")],
                                 emitter="identity", correlation="test")
        await _unite(kernel, CAROL, CAROL_AGAIN, "a")
        await _unite(kernel, CAROL_THIRD, CAROL_AGAIN, "b")
        get = kernel.mind.frame().get
        state = kernel.mind.frame().state("identity")
        return ([get(identity_c.PRESUMED(k)) for k in (CAROL, CAROL_AGAIN, CAROL_THIRD)],
                _facts(kernel, CAROL, CAROL_THIRD), presumed_mentions(state, kernel.mind.store, "user_6"))

    presumed, facts, hers = run(tmp_path, scenario)
    assert presumed == ["", "user_6", "user_6"]
    everyone = _all(CAROL_AGAIN, CAROL, CAROL_THIRD)
    assert facts == {CAROL: (CAROL, CAROL_AGAIN, everyone), CAROL_THIRD: (CAROL_THIRD, CAROL_AGAIN, everyone)}
    assert set(hers) == {CAROL_AGAIN, CAROL_THIRD}  # une mention réunie à une autre reste présumée, et s'oublie


def test_detaching_two_people_she_only_knows_is_remembered(tmp_path):
    """Détacher deux personnes qu'elle connaît seulement se retient : rien ne les réunit plus d'office. Les réunir
    de nouveau, à la main, lève la réserve."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await _unite(kernel, ARTHUR_AGAIN, ARTHUR, "a")
        freed = await perform(kernel, "identity.denommer", form(name="Arthur"), by="user_1", subject=ARTHUR,
                              nonce="b")
        apart = dict(kernel.mind.frame().state("identity").dismissed.items())
        again = await _unite(kernel, ARTHUR_AGAIN, ARTHUR, "c")
        return freed, apart, again, dict(kernel.mind.frame().state("identity").dismissed.items())

    freed, apart, again, at_last = run(tmp_path, scenario)
    assert freed.ok and again.ok, (freed, again)
    assert apart == {ARTHUR_AGAIN: (ARTHUR,)}
    assert at_last == {}


def test_uniting_again_lifts_the_apart_mark_whatever_key_it_was_noted_under(tmp_path):
    """Relecture de l'ADR 0359 : détacher une clé note la cible d'alors (un maillon de la chaîne), pas la racine ;
    la relier de nouveau à la racine laissait la réserve en place — la console la disait encore « tenue à part », et
    montrait le maillon, l'une de ses propres clés, comme une autre personne. Réunies, plus rien ne les tient à
    part, dans un sens comme dans l'autre."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await _known(kernel, ARTHUR_THIRD, "Arthur a adopté un chat")
        await _unite(kernel, ARTHUR_AGAIN, ARTHUR, "a")
        await _unite(kernel, ARTHUR_THIRD, ARTHUR_AGAIN, "b")
        detach = {**form(name="Arthur"), FIXED_FIELD: ["key"], "key": [ARTHUR_THIRD]}
        freed = await perform(kernel, "identity.denommer", detach, by="user_1", subject=ARTHUR_AGAIN, nonce="c")
        apart = dict(kernel.mind.frame().state("identity").dismissed.items())
        again = await _unite(kernel, ARTHUR_THIRD, ARTHUR, "d")
        state = kernel.mind.frame().state("identity")
        return freed, apart, again, dict(state.dismissed.items()), held_apart(state, ARTHUR, ARTHUR_THIRD)

    freed, apart, again, at_last, still = run(tmp_path, scenario)
    assert freed.ok and again.ok, (freed, again)
    assert apart == {ARTHUR_THIRD: (ARTHUR_AGAIN,)}
    assert at_last == {} and not still


def test_a_name_bound_to_someone_who_talks_is_hers_and_a_secret_stays_with_who_told_it(tmp_path):
    """Bob lui a parlé d'« Alice Martin » avant qu'Alice n'arrive ; un opérateur les relie (ADR 0048). Ce qui
    cherche ce qu'elle sait d'Alice le trouve alors sous son nom raconté, sans qu'un souvenir soit réécrit — l'onglet
    Mémoire de sa fiche et son compte, ce qu'une réflexion sur elle a sous les yeux. Ce que Bob a dit d'elle devient
    sa vie à elle ; ce qu'il a confié en secret reste à lui."""
    told = "Alice Martin part vivre au Japon en décembre"
    secret = "Alice Martin a été licenciée"

    async def scenario(kernel, llm):
        await _people(kernel)
        await connect(kernel, "user_5", "Alice Martin")
        await _known(kernel, ALICE, told)
        await _known(kernel, ALICE, secret, level=int(Sensitivity.PERSONAL), secret=True)
        store = kernel.mind.store

        def seen():
            frame = kernel.mind.frame()
            return (person_keys(frame, "user_5"), person_keys(frame, ALICE), person_total(store, frame, "user_5"),
                    [text for text, _level in life_of(store, frame, "user_5")], _hears(kernel, "user_5", (ALICE,)),
                    _hears(kernel, "user_2", (ALICE,)))

        before = seen()
        bound = await perform(kernel, "identity.nommer", {
            **form(name="Alice Martin", confirmed="on"), FIXED_FIELD: ["key"], "key": [ALICE]},
            by="user_1", subject="user_5", nonce="a")
        return before, bound, seen()

    before, bound, after = run(tmp_path, scenario)
    assert before[:4] == ({"user_5"}, {ALICE}, 0, [])
    assert bound.ok, bound
    assert after[:4] == ({"user_5", ALICE}, {"user_5", ALICE}, 2, [told])
    assert after[4] == [told]  # sa vie à elle se redit ; le secret de Bob, jamais
    assert after[5] == [told, secret]  # Bob l'a confié : il l'entend



# ── ce que l'annuaire réunit (ADR 0355) ───────────────────────────────────

#: l'identifiant de la fiche d'Elo dans l'annuaire : son appli et l'empreinte de sa clé
ELO_APP = "messenger:abc123def456"


class Sheets:
    """L'annuaire tel que l'identité le lit : ce que chaque fiche tient, et les fiches qu'une opératrice a séparées."""

    def __init__(self, *held: Held, apart: tuple[tuple[int, int], ...] = ()) -> None:
        self._held, self.apart = list(held), {tuple(sorted(pair)) for pair in apart}
        #: ses écritures (sa révision), et combien de fois on l'a relu en entier
        self.writes = self.reads = 0

    def held(self) -> list[Held]:
        self.reads += 1
        return self._held

    def revision(self) -> int:
        return self.writes

    def separated(self, a: int, b: int) -> bool:
        return tuple(sorted((a, b))) in self.apart


async def _directory(kernel, sheets: Sheets) -> list[tuple[str, str | None]]:
    """Un passage du processus de l'identité sur cet annuaire ; ce qu'il décide passe par le vrai journal."""
    sent = []

    async def emit(*drafts):
        sent.extend(drafts)
        await kernel.mind.append(list(drafts), emitter="identity", correlation="annuaire")

    await Directory().run(SimpleNamespace(ports={"contacts": sheets, "store": kernel.mind.store},
                                          state=kernel.mind.frame().state("identity"), emit=emit))
    return [(d.data.name, d.data.person) for d in sent]


def test_a_sheet_that_unites_two_people_she_only_knows_binds_them_and_opens_nothing(tmp_path):
    """Le juge (ou une preuve) a réuni sur une fiche l'« Arthur » de Bob et « Elo », lue sur son téléphone ; sur une
    autre, deux « Arthur ». L'identité les relie d'office : le registre n'en fait qu'une personne, sous la clé du
    téléphone d'abord (son nom est celui que le téléphone écrit). Rien ne s'ouvre : chaque clé garde ce qu'elle vaut
    devant qui écoute. Un second passage ne redit rien."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await _known(kernel, ARTHUR_THIRD, "Arthur joue au tennis", by="user_1")
        sheets = Sheets(Held(1, "", (ARTHUR,), (ELO_APP,)), Held(2, "", (ARTHUR_AGAIN, ARTHUR_THIRD)))
        first = await _directory(kernel, sheets)
        state = kernel.mind.frame().state("identity")
        return (first, await _directory(kernel, sheets), state.joined,
                _facts(kernel, ARTHUR, ELO, ARTHUR_AGAIN, ARTHUR_THIRD))

    first, second, joined, facts = run(tmp_path, scenario)
    one, other = sorted((ARTHUR_AGAIN, ARTHUR_THIRD))
    assert first == [(ARTHUR, ELO), (other, one)] and second == []
    assert joined == tuple(sorted((ARTHUR, other)))
    assert facts[ARTHUR] == (ARTHUR, ELO, _all(ELO, ARTHUR)) and facts[ELO] == (ELO, ELO, _all(ELO, ARTHUR))
    assert facts[other] == (other, one, _all(one, other))


def test_the_directory_never_binds_toward_someone_who_talks_nor_what_an_operator_set_apart(tmp_path):
    """Vers quelqu'un qui lui parle, toujours un opérateur : une fiche reliée à quelqu'un ne fait rien relier, une
    clé déjà reliée à quelqu'un qui lui parle n'attire personne, et le réducteur lui-même refuse ce que l'annuaire
    dirait de trop. Deux personnes qu'un opérateur a détachées ne se réunissent plus d'office."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await connect(kernel, "user_5", "Arthur")
        await _known(kernel, ARTHUR_THIRD, "Arthur joue au tennis", by="user_1")
        await _known(kernel, CAROL, "Carol a changé de travail")
        await _known(kernel, CAROL_AGAIN, "Carol a changé de travail")
        # l'« Arthur » de Bob est l'Arthur qui lui parle (un opérateur) ; deux « Carol » réunies puis détachées
        await perform(kernel, "identity.nommer", {**form(name="Arthur", confirmed="on"), FIXED_FIELD: ["key"],
                                                  "key": [ARTHUR]}, by="user_1", subject="user_5", nonce="a")
        await _unite(kernel, CAROL_AGAIN, CAROL, "b")
        await perform(kernel, "identity.denommer", form(name="Carol"), by="user_1", subject=CAROL, nonce="c")
        sheets = Sheets(Held(1, "user_3", (ARTHUR_AGAIN,), (ELO_APP,)),  # reliée à Elo, qui lui parle
                        Held(2, "", (ARTHUR, ARTHUR_THIRD)),            # l'un des deux est déjà quelqu'un qui parle
                        Held(3, "", (CAROL, CAROL_AGAIN)))              # détachées par un opérateur
        planned = await _directory(kernel, sheets)
        before = kernel.mind.frame().state("identity")
        await kernel.mind.append([
            identity_c.NAME_BOUND.draft(name=ARTHUR_THIRD, person="user_5", by=identity_c.BY_DIRECTORY),
            identity_c.NAME_BOUND.draft(name=ARTHUR_THIRD, person=ARTHUR, by=identity_c.BY_DIRECTORY),
            identity_c.NAME_BOUND.draft(name=CAROL_AGAIN, person=CAROL, by=identity_c.BY_DIRECTORY),
            identity_c.NAME_BOUND.draft(name=ARTHUR, person=None, by=identity_c.BY_DIRECTORY),
        ], emitter="identity", correlation="test")
        after = kernel.mind.frame().state("identity")
        return planned, (before.names, before.joined) == (after.names, after.joined), dict(after.names.items())

    planned, unchanged, names = run(tmp_path, scenario)
    assert planned == [] and unchanged
    assert names == {ARTHUR: "user_5"}


def test_a_sheet_an_operator_split_undoes_what_the_directory_bound_and_only_that(tmp_path):
    """Une opératrice sépare dans l'annuaire deux fiches que l'identité avait reliées d'office : la liaison tombe,
    sans rien retenir (la séparation est dans l'annuaire). Une fiche qui manque seulement (un annuaire qui se
    reconstruit) ne défait rien ; une liaison faite par un opérateur ne tombe jamais d'office ; et quand la clé
    libre d'une personne est sur une autre fiche, c'est l'autre qui se relie — jamais deux clés que l'annuaire
    tient sur deux fiches."""
    async def scenario(kernel, llm):
        await _people(kernel)
        await _known(kernel, ARTHUR_THIRD, "Arthur joue au tennis", by="user_1")
        await _known(kernel, CAROL, "Carol a changé de travail")
        await _known(kernel, CAROL_AGAIN, "Carol a changé de travail")
        await _unite(kernel, CAROL_AGAIN, CAROL, "a")  # un opérateur : ces deux « Carol » sont la même
        bound = await _directory(kernel, Sheets(Held(1, "", (ARTHUR, ARTHUR_AGAIN))))
        rebuilding = await _directory(kernel, Sheets(Held(1, "", (ARTHUR,)), Held(5, "", (ARTHUR_AGAIN,)),
                                                     Held(6, "", (CAROL,)), Held(7, "", (CAROL_AGAIN,))))
        split = Sheets(Held(1, "", (ARTHUR,)), Held(5, "", (ARTHUR_AGAIN,)), Held(6, "", (CAROL,)),
                       Held(7, "", (CAROL_AGAIN,)), apart=((1, 5), (6, 7)))
        undone = await _directory(kernel, split)
        state = kernel.mind.frame().state("identity")
        again = await _directory(kernel, split)
        # la clé libre des deux « Carol » est sur la fiche 6, séparée ; la fiche 7 tient l'autre avec un « Arthur »
        chained = await _directory(kernel, Sheets(Held(6, "", (CAROL,)), Held(7, "", (CAROL_AGAIN, ARTHUR_THIRD)),
                                                  apart=((6, 7),)))
        return bound, rebuilding, undone, (dict(state.names.items()), state.joined, dict(state.dismissed.items())), \
            again, chained, kernel.mind.frame().get(identity_c.KEYS(ARTHUR_THIRD))

    bound, rebuilding, undone, (names, joined, dismissed), again, chained, keys = run(tmp_path, scenario)
    one, other = sorted((ARTHUR, ARTHUR_AGAIN))
    assert bound == [(other, one)] and rebuilding == []
    assert undone == [(other, None)] and again == []
    assert names == {CAROL_AGAIN: CAROL} and joined == () and dismissed == {}
    assert chained == [(ARTHUR_THIRD, CAROL_AGAIN)] and keys == _all(CAROL, CAROL_AGAIN, ARTHUR_THIRD)


def test_what_the_directory_bound_never_leads_to_someone_who_talks_even_step_by_step(tmp_path):
    """Relecture de l'ADR 0355 : l'annuaire a relié d'office les deux « Arthur » (une fiche les réunit) ; un
    opérateur dit ensuite que l'un des deux est l'Arthur qui lui parle. L'autre ne suit pas : aucun opérateur ne l'a
    décidé pour lui, et ce qu'on a dit sous son nom ne devient pas, par une liaison faite d'office, la vie racontée
    de quelqu'un qui lui parle. C'est dit avant de confirmer. Une liaison qu'un opérateur a redite est la sienne :
    celle-là suit."""
    one, other = sorted((ARTHUR, ARTHUR_AGAIN))

    def arthur(nonce: str, confirmed: bool = True):
        fields = form(name="Arthur", confirmed="on") if confirmed else form(name="Arthur")
        return {**fields, FIXED_FIELD: ["key"], "key": [one]}, {"by": "user_1", "subject": "user_5", "nonce": nonce}

    async def scenario(kernel, llm):
        await _people(kernel)
        await connect(kernel, "user_5", "Arthur")
        sheets = Sheets(Held(1, "", (ARTHUR, ARTHUR_AGAIN)))
        joined = await _directory(kernel, sheets)
        fields, by = arthur("a", confirmed=False)
        asked = await perform(kernel, "identity.nommer", fields, **by)
        fields, by = arthur("b")
        bound = await perform(kernel, "identity.nommer", fields, **by)
        state = kernel.mind.frame().state("identity")
        apart = (_facts(kernel, one, other, "user_5"), identity_c.own_keys(kernel.mind.frame().get, "user_5"),
                 dict(state.names.items()), state.joined, await _directory(kernel, sheets))
        # un opérateur redit la liaison : elle est la sienne, et suit
        again = await _unite(kernel, other, one, "c")
        return joined, asked, bound, apart, again, _facts(kernel, other)[other], \
            kernel.mind.frame().state("identity").joined

    joined, asked, bound, apart, again, followed, at_last = run(tmp_path, scenario)
    assert joined == [(other, one)]
    assert not asked.ok and "ne suit pas" in asked.errors["confirmed"]
    assert bound.ok, bound
    facts, own, names, still_joined, replanned = apart
    assert facts[one] == ("user_5", "user_5", ("user_5", one))
    assert facts[other] == (other, other, (other,)) and facts["user_5"][2] == ("user_5", one)
    assert own == ("user_5", one) and names == {one: "user_5"} and still_joined == ()
    assert replanned == []  # la fiche tient toujours les deux : rien ne se relie d'office vers qui lui parle
    assert again.ok, again
    assert followed == ("user_5", "user_5", ("user_5", one, other)) and at_last == ()


def test_the_directory_is_read_again_only_when_it_or_the_registry_changed(tmp_path):
    """Relecture de l'ADR 0355 : rien ne réveille ce passage (l'annuaire n'écrit rien au journal), il revient donc
    souvent ; il ne relit l'annuaire en entier que si l'annuaire a été écrit, ou si le registre a bougé."""
    async def scenario(kernel, llm):
        await _people(kernel)
        sheets = Sheets(Held(1, "", (ARTHUR,)), Held(2, "", (ARTHUR_AGAIN,)))
        process = Directory()

        async def turn() -> int:
            await process.run(SimpleNamespace(ports={"contacts": sheets, "store": kernel.mind.store},
                                              state=kernel.mind.frame().state("identity"), emit=None))
            return sheets.reads

        first, same = await turn(), await turn()
        sheets.writes += 1
        written = await turn()
        await _unite(kernel, ARTHUR_AGAIN, ARTHUR, "a")
        return first, same, written, await turn(), await turn()

    assert run(tmp_path, scenario) == (1, 1, 2, 3, 3)
