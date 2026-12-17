"""Une politique : ce qu'elle ressent envers chacun — son amour, son attachement, sa chaleur, sa rancune, sa posture —
ne sort jamais vers l'API par personne ni vers un client (ADR 0363).

Le code qui sert ``/api/moi`` (``app/me/``, l'``api`` et le ``live.py`` de chaque domaine), le transport du chat et
ses trames (``adapters/web/``) et le port d'entrée qui remplit leurs panneaux (``app/mindport.py``, le ``port.py`` de
chaque domaine) ne nomment aucune de ces lectures du contrat de l'affect : ni ``affect_c.LOVE`` ou ses voisines, ni un ``from mika.contracts.affect
import BOND``, ni le nom d'un de ces faits en chaîne (``"affect.love"``). Seule la console les montre. Le visage
(``FACE``) sort, lui, en noms qu'un client connaît (``vocab.affect.outward``) : les clients web et Android traduisent
exactement ceux-là, et ``love`` s'y lit « tendre ». La garde lit le code par l'AST — un commentaire ou une docstring
qui dit ce qu'il ne faut pas faire ne compte pas.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from mika.vocab.affect import Emotion, outward

SRC = Path(__file__).resolve().parents[2] / "src" / "mika"
ROOT = Path(__file__).resolve().parents[3]
#: les tables où chaque client traduit les noms d'émotion qu'il reçoit
WEB = ROOT / "frontend" / "Web" / "src" / "types" / "emotions.ts"
ANDROID = ROOT / "frontend" / "Android" / "app" / "src" / "main" / "java" / "fr" / "qwartz" / "mika" / "data" / "mind" \
    / "MindLabels.kt"
#: ses lectures envers chacun, au contrat de l'affect
FEELINGS = frozenset({"LOVE", "IN_LOVE", "LOVE_OPEN", "BOND", "WARMTH", "REGARD", "HOSTILITY", "STANCE",
                      "StanceReading", "may_love"})
FACT_NAMES = frozenset({"affect.love", "affect.in_love", "affect.love_open", "affect.bond", "affect.warmth",
                        "affect.regard", "affect.hostility", "affect.stance"})
AFFECT = "mika.contracts.affect"


def served() -> list[Path]:
    """Le code qui sert l'API par personne et les clients."""
    paths = [*(SRC / "app" / "me").rglob("*.py"), *(SRC / "adapters" / "web").rglob("*.py"), SRC / "app" / "mindport.py"]
    for domain in sorted((SRC / "app" / "domains").iterdir()):
        if not domain.is_dir():
            continue
        for name in ("api.py", "live.py", "port.py"):
            if (domain / name).exists():
                paths.append(domain / name)
        if (domain / "api").is_dir():
            paths.extend((domain / "api").rglob("*.py"))
    return sorted(set(paths))


def _docstrings(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(id(first.value))
    return out


def readings(source: str) -> list[tuple[int, str]]:
    """Où ce code nomme une lecture envers chacun : un attribut du contrat de l'affect sous le nom qu'il lui donne
    (``affect_c.BOND``), un nom qu'il en importe, ou le nom d'un de ces faits en chaîne — hors des docstrings."""
    tree = ast.parse(source)
    docs = _docstrings(tree)
    aliases: set[str] = set()
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "mika.contracts":
            aliases |= {a.asname or a.name for a in node.names if a.name == "affect"}
        elif isinstance(node, ast.ImportFrom) and node.module == AFFECT:
            found += [(node.lineno, a.name) for a in node.names if a.name in FEELINGS]
        elif isinstance(node, ast.Import):
            aliases |= {a.asname for a in node.names if a.name == AFFECT and a.asname}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in FEELINGS and isinstance(node.value, ast.Name) \
                and node.value.id in aliases:
            found.append((node.lineno, node.attr))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs \
                and node.value in FACT_NAMES:
            found.append((node.lineno, node.value))
    return sorted(found)


def test_no_client_reads_what_she_feels_toward_someone():
    offences = [f"{path.relative_to(SRC)}:{line} : {name}" for path in served()
                for line, name in readings(path.read_text(encoding="utf-8"))]
    assert not offences, ("ce qu'elle ressent envers chacun ne sort ni vers l'API par personne ni vers un client "
                          "(ADR 0363) :\n" + "\n".join(offences))


def test_the_guard_covers_what_it_says():
    """Le périmètre n'est pas vide : l'API par personne, le transport du chat, le port d'entrée, l'API d'un domaine."""
    rel = {str(p.relative_to(SRC)) for p in served()}
    assert {"app/me/api.py", "adapters/web/protocol.py", "adapters/web/hub.py", "app/mindport.py",
            "app/domains/mail/api.py", "app/domains/senses/port.py"} <= rel


def test_the_guard_sees_a_reading():
    """Un attribut du contrat sous son alias, un import nommé, un nom de fait en chaîne sont vus ; le visage, une
    docstring, un attribut homonyme d'un autre objet ne le sont pas."""
    code = '''
"""affect_c.LOVE ne sort pas."""
from mika.contracts import affect as affect_c
from mika.contracts.affect import BOND, FACE
import mika.contracts.affect as feelings

def f(frame, other):
    """Jamais affect_c.HOSTILITY."""
    # affect_c.WARMTH
    frame.get(affect_c.FACE("x"))
    other.LOVE
    return frame.get(affect_c.LOVE("x")), feelings.STANCE, "affect.bond"
'''
    assert [name for _line, name in readings(code)] == ["BOND", "LOVE", "STANCE", "affect.bond"]


def _between(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


def test_the_clients_know_exactly_the_names_that_leave():
    """Les clients traduisent les noms d'émotion que le serveur leur envoie (``outward``), ni plus ni moins : jamais
    ``in_love`` ; et ``love``, qui sort pour « tendre » comme pour « amoureuse », s'y dit « Tendre »."""
    if not WEB.exists() or not ANDROID.exists():
        pytest.skip("les clients ne sont pas dans cet arbre")
    leaving = {outward(e) for e in Emotion}
    web = WEB.read_text(encoding="utf-8")
    android = ANDROID.read_text(encoding="utf-8")
    assert set(re.findall(r'"(\w+)"', _between(web, "EMOTION_NAMES = [", "]"))) == leaving
    assert set(re.findall(r'"(\w+)" to EmotionMeta', _between(android, "val EMOTIONS", "\n    )"))) == leaving
    assert 'love: { label: tr("Tendre")' in web and '"love" to EmotionMeta(either("Tendre"' in android


#: les champs d'une trame ou d'un panneau qui portent un nom d'émotion
EMOTION_FIELDS = frozenset({"emotion", "dominant_emotion", "bias_emotion"})


def _outward(value: ast.expr, assigned: dict[str, ast.expr]) -> bool:
    """Ce qu'un champ d'émotion reçoit passe-t-il par ``outward`` ? Un appel, un choix dont la branche nommée l'appelle,
    une constante (``Emotion.NEUTRAL.value``, ``""``), un nom lié à un tel appel dans la même fonction."""
    if isinstance(value, ast.Call):
        return isinstance(value.func, ast.Name) and value.func.id == "outward"
    if isinstance(value, ast.IfExp):
        return _outward(value.body, assigned) and _outward(value.orelse, assigned)
    if isinstance(value, ast.Constant):
        return True
    if isinstance(value, ast.Attribute) and value.attr == "value" and isinstance(value.value, ast.Attribute) \
            and isinstance(value.value.value, ast.Name) and value.value.value.id == "Emotion":
        return True
    if isinstance(value, ast.Name) and value.id in assigned:
        return _outward(assigned[value.id], {})
    return False


def raw_emotions(source: str) -> list[tuple[int, str]]:
    """Où un champ d'émotion reçoit un nom qui n'est pas passé par ``outward``."""
    found: list[tuple[int, str]] = []
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        assigned = {t.id: node.value for node in ast.walk(fn) if isinstance(node, ast.Assign)
                    for t in node.targets if isinstance(t, ast.Name)}
        for node in ast.walk(fn):
            if isinstance(node, ast.Dict):
                found += [(k.lineno, k.value) for k, v in zip(node.keys, node.values, strict=True)
                          if isinstance(k, ast.Constant) and k.value in EMOTION_FIELDS and not _outward(v, assigned)]
    return sorted(set(found))


def test_every_emotion_that_leaves_goes_through_outward():
    """Une trame, un panneau, une vue d'app ne posent un nom d'émotion qu'après ``outward`` : un champ nouveau qui
    lirait le visage ou une pensée tels quels laisserait sortir ``in_love`` (ADR 0363)."""
    paths = [*served(), SRC / "plugins" / "forge" / "envelope.py"]
    offences = [f"{path.relative_to(SRC)}:{line} : {name}" for path in paths
                for line, name in raw_emotions(path.read_text(encoding="utf-8"))]
    assert not offences, "un nom d'émotion sort sans ``outward`` (ADR 0363) :\n" + "\n".join(offences)


def test_the_outward_guard_sees_a_raw_name():
    code = '''
def f(face, t):
    shown = outward(face.emotion)
    raw = face.emotion
    return [{"emotion": shown}, {"emotion": outward(t) if t else ""}, {"emotion": Emotion.NEUTRAL.value},
            {"emotion": raw}, {"dominant_emotion": t.dominant}]
'''
    assert sorted(name for _line, name in raw_emotions(code)) == ["dominant_emotion", "emotion"]
