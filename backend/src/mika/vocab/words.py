"""Les mots qui portent un sujet — pour comparer des phrases sans modèle.

Repli de la casse et des accents, mots vides retirés : « tu te souviens de
ce que je t'ai dit pour samedi » ne garde que « samedi ». Sert à l'index de
hachage (simulateur, tests), à la corroboration d'une identité et à la
lecture du ton.

Une installation en anglais (``MIKA_LANGUAGE=en``, ADR 0381) lit les mots vides des deux langues : ses souvenirs
d'avant restent en français. Un mot français qui dit quelque chose en anglais (« car », « son », « main ») y compte.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from mika.kernel.language import also, english
from mika.kernel.text import fold

WORD = re.compile(r"[a-z0-9]+")


#: on lui parle d'elle : « tu », « ton plat préféré », « t'as »… (replié, sans accents)
_TO_HER = re.compile(r"\b(?:tu|toi|te|ton|ta|tes" + also("you|your|yours|yourself") + r")\b|\bt['’]")


def addresses_her(text: str) -> bool:
    """On lui parle d'elle : « tu », « ton », « t'as »… (« c'est quoi ton plat préféré ? »)."""
    return bool(_TO_HER.search(fold(text)))


def same_words(a: str, b: str) -> bool:
    """Mêmes mots dans le même ordre, négations comprises ; casse et ponctuation ignorées."""
    return bool(a) and WORD.findall(fold(a)) == WORD.findall(fold(b))


#: des mots vides français qui disent quelque chose en anglais (repliés)
_ENGLISH_MEANS = frozenset("car son dire pour sent rose main fond vie point fin part pars bises plus note dort".split())


def _read(french: str, also: str) -> frozenset[str]:
    """Une liste de mots, dans la langue de l'installation : le français seul, ou l'anglais et le français."""
    fr, en = frozenset(french.split()), frozenset(also.split())
    return (fr - _ENGLISH_MEANS) | en if english() else fr


#: Repliés, sans accents.
STOPWORDS = _read("""
les des une uns aux que qui quoi dont pour par sur sous dans avec sans chez entre vers mais donc car pas plus moins
tres trop bien tout tous toute toutes cette ces son sa ses mon ma mes ton ta tes leur leurs notre nos votre vos
est sont suis etais etait ete etre avoir avais avait ont fait faire dit dire dis vais vas va aller peu peut peux
elle elles lui ils nous vous moi toi ceux celle cela ceci comme quand alors aussi encore deja meme autre autres
quelque chose rien oui non bon bah ben hein ouais cest jai tai quil quelle souviens rappelles rappelle sais
""", """
the and but nor yet for from with without into onto upon over under about above below between among through during
before after since until while because although though unless whether this that these those there here where when
what which who whom whose why how than then else also too very much many more most less least few several some any
all both each every either neither none not never ever always often sometimes just only even still already again
once his her hers him she they them their theirs its our ours you your yours mine own myself yourself himself
herself itself themselves ourselves one ones other others another such same are was were been being have has had
having does did done doing will would shall should can could may might must need needs let lets get gets got getting
make makes made making take takes took taken go goes going gone went come comes came coming say says said saying tell
tells told telling know knows knew known think thinks thought want wants wanted like likes liked see sees saw seen
look looks looking seem seems feel feels felt way thing things something anything nothing everything someone anyone
everyone nobody really quite rather pretty kind sort bit lot lots maybe perhaps well okay yes yeah yep nope
don doesn didn isn aren wasn weren hasn haven hadn won wouldn couldn shouldn can cannot ain ive ill youre thats
remember remembers
""")
#: Les mots de la conversation elle-même (« je t'avais parlé la dernière
#: fois ») : ils ne prouvent pas qu'on connaît un sujet.
CHATTER = _read("""
avez avons parle parler parles parlais dernier derniere fois jour jours mois semaine semaines mika salut coucou
merci truc trucs genre vraiment juste toujours jamais maintenant aujourd hier demain
""", """
talk talks talked talking speak spoke chat chatted last time times day days month months week weeks mika hello hey
thanks thank stuff now today yesterday tomorrow tonight ago later earlier recently soon
""")


#: Les mots d'une salutation ou d'une clôture (repliés) : « salut ! », « bonne nuit » sont courts par nature, pas
#: froids.
SALUTATIONS = _read("""
salut coucou hey heey yo yop re bonjour bonsoir hello hi bonne nuit soiree journee bisous bises bisou ciao bye
plus tard demain dodo merci toi vous tout le monde mika
""", """
hello hey hiya hi yo morning afternoon evening night good goodnight gnight nighty bye goodbye cya see you later soon
tomorrow ttyl cheers thanks thank sleep well tight sweet dreams take care xoxo everyone all
""")


#: Ce qui ne dit rien d'une vie (repliés) : partir, aller dormir, retourner bosser, se dire au revoir — et les mots
#: qui rapportent une parole (« en disant », « a mentionné »). Une phrase faite de ça seul est une banalité.
BANAL = _read("""
allez allons file filer filons part pars partir parti partie partis rentre rentrer rentree dormir dors dort dodo
coucher couche couches nuit bonne bonnes soiree soir journee aprem tard bientot bisous bises bisou bonjour bonsoir
hello revoir ciao bye retourner retourne bosser bosse boulot taf taff travailler travaille essayer essaie essaye
pause faut dois doit devoir disant mentionne raconte souhaite souhaiter annonce repondu repond ecrit allait partait
""", """
off heading head headed heads leave leaving left home back sleep sleeping bed asleep nap night good evening day
morning afternoon later soon bye goodbye hello work working try trying tries break have gotta gonna wanna should must
saying mentioned mentions wishes wished wishing announced replied replies answered writes wrote written
""")


#: les mots courants qu'une phrase met en tête (repliés) : une majuscule de début de phrase sur eux ne dit pas un nom
OPENERS = frozenset("""
quelqu une un le la les mon ma mes son sa ses je tu il on
""".split()) | (frozenset("a an i im my me he we it is if in on at to of or as by so no do".split()) if english()
                else frozenset()) | STOPWORDS | CHATTER | BANAL


def banal(text: str, names: Iterable[str] = ()) -> bool:
    """Une banalité : rien d'autre que des noms, des mots vides et ce qui ne dit rien d'une vie (« allez j'y vais »,
    « je vais essayer de dormir », « Sam doit retourner travailler »). « Pixel est parti cet après-midi » n'en est
    pas une : Pixel, cet après-midi."""
    named = {w for n in names for w in WORD.findall(fold(n))}
    plain = BANAL | (CHATTER - {"merci"})  # « Sam m'a dit merci d'avoir été là » dit quelque chose
    return not [w for w in WORD.findall(fold(text)) if len(w) >= 3 and w not in STOPWORDS and w not in plain
                and w not in named]


def words(text: str, *, min_len: int = 3) -> list[str]:
    """Les mots d'un texte qui disent quelque chose, dans l'ordre."""
    return [w for w in WORD.findall(fold(text)) if len(w) >= min_len and w not in STOPWORDS and w not in CHATTER]


def stems(text: str, *, min_len: int = 4, width: int = 6) -> set[str]:
    """Des radicaux grossiers (les ``width`` premières lettres) : « rechute »
    ≈ « rechuté », « mariage » ≈ « mariages »."""
    return {w[:width] for w in words(text, min_len=min_len)}


def takes_up(topic: str, said: str, names: Iterable[str] = ()) -> bool:
    """Un mot du sujet repris en dehors des prénoms, comme « cet entretien » pour « son entretien chez Ubisoft »."""
    own = stems(topic) - {st for n in names if n for st in stems(n)}
    return bool(own & stems(said))


def elided(word: str, before: str) -> str:
    """« de » / « que » devant un mot, élidés devant une voyelle ou un h (« d'Adrien », « qu'Hugo », « de
    Chloé ») ; un nom entre guillemets (« de « Adrien » ») ne s'élide pas. En anglais, le mot seul : la phrase qui
    le reçoit dit le reste (``voix.en.yaml``)."""
    if english():
        return word
    folded = fold(word.strip())
    head = folded[:1]
    # un y devant une voyelle se prononce comme une consonne : « de Yanis », mais « d'Yves »
    vowel = head in "aeiouh" or (head == "y" and folded[1:2] not in ("", *"aeiou"))
    if head and vowel and before in ("de", "que"):
        return f"{before[:-1]}'{word.strip()}"
    return f"{before} {word}"
