"""Une politique : une valeur du coffre ne s'ouvre jamais là où elle irait au journal, à un prompt ou à une trace
(ADR 0329, 0311).

Le magasin du coffre n'ouvre une valeur scellée que par sa famille ``unseal*`` (``unseal``, ``unseal_field``,
``unseal_version``, ``unseal_code``, ``unseal_ssh_key`` — la clé d'un compte de machine au moment de s'y connecter,
ADR 0332 —, et ``unseal_to_mask`` — ouvrir pour masquer ce qui revient à une app : ``ports/vault.py``). Seuls
l'appellent un adaptateur au moment d'envoyer (la Forge, le hub MCP, le bastion) et une route de l'API par personne, à
la session de qui y a droit. Ni une faculté, ni un plugin (ce
qu'un outil rend va au prompt), ni le runtime, ni la console ne la nomment : cette garde lit leur code par l'AST
(jamais le texte, où un commentaire qui dit ce qu'il ne faut pas faire compterait) — un appel ``x.unseal(…)``, un
attribut ``x.unseal_code``, ou une chaîne qu'un ``getattr`` prendrait.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "mika"
#: là où une valeur du coffre n'a rien à faire
FORBIDDEN = ("faculties", "plugins", "runtime", "inspector")
#: la famille qui ouvre une valeur scellée
FAMILY = "unseal"
#: ce qui porte le même nom sans toucher au coffre, et pourquoi : (fichier, nom) → raison
EXCUSED = {
    ("runtime/bootstrap.py", "unseal"): "le journal se descelle à l'arrêt (``SqlStore.unseal``) : un autre magasin",
}


def _docstrings(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(id(first.value))
    return out


def openings(source: str) -> list[tuple[int, str]]:
    """Où ce code nomme la famille qui ouvre une valeur : un attribut (``store.unseal``), ou une chaîne qui le
    désigne (``getattr(store, "unseal_code")``) — hors des docstrings, qui le décrivent."""
    tree = ast.parse(source)
    docs = _docstrings(tree)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr.startswith(FAMILY):
            found.append((node.lineno, node.attr))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs \
                and node.value.startswith(FAMILY) and node.value.isidentifier():
            found.append((node.lineno, node.value))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(FAMILY):
            found.append((node.lineno, node.name))
    return found


def test_no_faculty_plugin_runtime_or_console_opens_a_vault_value():
    offences = []
    for root in FORBIDDEN:
        for path in sorted((SRC / root).rglob("*.py")):
            rel = str(path.relative_to(SRC))
            for line, name in openings(path.read_text(encoding="utf-8")):
                if (rel, name) not in EXCUSED:
                    offences.append(f"{rel}:{line} : {name}")
    assert not offences, ("une valeur du coffre ne s'ouvre que dans un adaptateur ou l'API par personne (ADR 0329, "
                          "0311) :\n" + "\n".join(offences))


def test_every_excuse_still_holds():
    """Une excuse qui ne vise plus rien se retire : sinon elle couvrirait sans bruit un appel neuf au coffre."""
    stale = [key for key in EXCUSED
             if not any(name == key[1] for _line, name in openings((SRC / key[0]).read_text(encoding="utf-8")))]
    assert not stale, stale
    assert all(why.strip() for why in EXCUSED.values())


def test_the_guard_sees_an_opening():
    """La garde n'est pas vide : un appel, un attribut, un ``getattr`` sont vus ; une docstring ou un commentaire qui
    nomme ce qu'il ne faut pas faire ne l'est pas."""
    code = '''
def tool(store, entry, act):
    """Ne jamais appeler unseal ici."""
    # store.unseal(entry, act) : jamais
    value = store.unseal(entry, act)
    code = store.unseal_code
    other = getattr(store, "unseal_field")
    return value, code, other
'''
    assert sorted(name for _line, name in openings(code)) == ["unseal", "unseal_code", "unseal_field"]
    assert openings('"""Le magasin a une famille unseal."""\nx = 1\n') == []


def test_the_family_is_what_the_vault_port_declares():
    """La famille que la garde cherche est bien celle que le port déclare : un nom changé au port la rendrait
    aveugle."""
    port = ast.parse((SRC / "ports" / "vault.py").read_text(encoding="utf-8"))
    declared = {n.name for n in ast.walk(port) if isinstance(n, ast.FunctionDef) and n.name.startswith(FAMILY)}
    assert declared == {"unseal", "unseal_field", "unseal_version", "unseal_code", "unseal_ssh_key", "unseal_to_mask"}
