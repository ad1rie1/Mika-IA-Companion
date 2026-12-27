"""La documentation dit ce que fait le code.

La doc du moteur dérivait plus vite qu'on ne la relisait : des trames que le serveur n'émet pas, un fichier disparu,
une sous-commande renommée, un ADR cité qui n'existe pas. Ce test confronte ce qui se vérifie mécaniquement ; le
reste relève de la règle « la doc suit le code, dans le même lot » (``CLAUDE.md``).

- les numéros d'ADR cités par le code et la doc ont leur décision, un fichier ``docs/decisions/NNNN.md`` qui s'ouvre
  sur son numéro, numérotés sans trou ni double (hors les numéros que l'index, ``docs/decisions.md``, déclare non
  attribués), et chaque décision a sa ligne dans l'index, sous le titre de son fichier ;
- chaque renvoi entre décisions se dit des deux côtés : « Révise X » appelle « Révisée par » (ou « Remplacée par »)
  dans X, et l'inverse ; une décision dit chaque mot de renvoi une fois, ses numéros à la suite, et chaque mot ouvre
  sa phrase (« …(en partie). Révisée par 0039 », jamais « …(en partie) Révisée par 0039 ») ;
- les trames du chat que le serveur émet et lit (lues dans le code par ``ast``) sont celles que décrit
  ``docs/protocole-chat.md`` ;
- les sous-commandes de la CLI (lues dans l'analyseur lui-même) sont celles de la table de
  ``docs/moteur/commandes.md`` ;
- un chemin de fichier cité entre accents graves existe, dans chaque doc qui décrit le présent (``DOCS`` : la carte
  du moteur et ses fiches, ses protocoles — l'API par personne comprise —, la console, la mise en service,
  ``CLAUDE.md``, le README et les fiches de chaque client) ; seul ce que git ignore, nommé dans ``UNVERSIONED``, peut
  manquer ;
- une page se lit d'un trait (ADR 0320) : sa taille est bornée, comme celle de ses lignes ; une décision est plus
  courte encore.
"""

from __future__ import annotations

import argparse
import ast
import re
from pathlib import Path

import pytest

from mika.app import cli

ROOT = Path(__file__).resolve().parents[2]
REPO = ROOT.parent
PACKAGE = ROOT / "src" / "mika"
#: l'index des décisions : le titre de chacune, par thème
DECISIONS = ROOT / "docs" / "decisions.md"
#: une décision, un fichier : ``NNNN.md``
FOLDER = ROOT / "docs" / "decisions"
CHAT = ROOT / "docs" / "protocole-chat.md"
#: le terminal des serveurs (ADR 0331), son WebSocket et ses trames
TERMINAL_DOC = ROOT / "docs" / "protocole-moi" / "serveurs" / "terminal.md"
TERMINAL_CODE = PACKAGE / "app" / "domains" / "bastion" / "api" / "terminal.py"
#: la carte du moteur ; ses fiches sont sous ``docs/moteur/``
ARCHITECTURE = ROOT / "ARCHITECTURE.md"
COMMANDS = ROOT / "docs" / "moteur" / "commandes.md"
#: la doc qui décrit le présent ; les décisions racontent aussi ce qui a été retiré, elles ne sont pas lues pour leurs
#: chemins
WEB, ANDROID, EXTENSION, BROWSER = (REPO / "frontend" / name for name in (
    "Web", "Android", "ExtensionChromeTeams", "ExtensionChromeNavigateur"))
#: chaque client, et d'où se lisent ses chemins écrits courts (« `screens/chat/` », « `app/src/main/…` »)
CLIENTS = {WEB: (WEB, WEB / "src"), ANDROID: (ANDROID,), EXTENSION: (EXTENSION,),
           BROWSER: (BROWSER,)}
DOCS = (ARCHITECTURE, ROOT / "README.md", ROOT / "deploy" / "README.md", REPO / "CLAUDE.md",
        *sorted(path for path in (ROOT / "docs").rglob("*.md") if path != DECISIONS and FOLDER not in path.parents),
        *sorted((ROOT / "deploy" / "docs").rglob("*.md")),
        *(page for client in CLIENTS for page in (client / "README.md", *sorted((client / "docs").rglob("*.md")))))
#: d'où se lit un chemin écrit court dans une page du moteur (« `handmade/now.py` », « `ui/bubbles.ts` »)
BASES = (ROOT, PACKAGE, PACKAGE / "app", PACKAGE / "inspector", PACKAGE / "inspector" / "templates",
         PACKAGE / "inspector" / "static", ROOT / "tests", REPO, WEB, WEB / "src")
#: ce que la doc cite et que git ignore (des fichiers sous licence ou à soi, déposés à la main ; une sortie d'outil) :
#: un clone ne l'a pas, la doc le nomme pour dire où le mettre
UNVERSIONED = frozenset({"backend/src/mika/inspector/static/dist/appearance/",
                         "frontend/Android/app/src/main/assets/avatar/", "app/src/main/assets/avatar/",
                         "app/src/main/assets/avatar3d/", "avatar-lab/out/", "app/google-services.json"})
#: une trame que le serveur lit et ignore toujours : l'identité vient de la session ou du jeton
IGNORED = frozenset({"identify"})

#: le titre d'une décision, première ligne de son fichier
ENTRY = re.compile(r"^# (\d{4}) — (.+)$", re.M)
#: sa ligne dans l'index, sous son thème
LISTED = re.compile(r"^- (\d{4}) — (.+)$", re.M)
#: les numéros sautés, déclarés en tête de ``decisions.md`` : « **Numéros non attribués :** 0167. »
SKIPPED = re.compile(r"^\*\*Numéros non attribués :\*\* (\d{4}(?:, \d{4})*)\.", re.M)
#: dans une ligne de renvoi, ses mots et ses numéros, dans l'ordre (« Révise 0020 (en partie). Révisée par 0039. »)
LINK = re.compile(r"\b(?:Révisée par|Remplacée par|Révise|Remplace)\b|\b\d{4}\b")
#: le sens d'un renvoi : ce que l'entrée a changé, ou ce qui l'a changée après elle
FORWARD, BACKWARD = frozenset({"Révise", "Remplace"}), frozenset({"Révisée par", "Remplacée par"})
CITED = re.compile(r"\bADR (\d{4})\b")
#: un chemin : des mots, des points, des tirets et des « / », qui finit par une extension connue ou par « / »
PATH = re.compile(r"`([\w.][\w./-]*/[\w./-]*?(?:\.(?:py|md|json|ya?ml|html|cjs|js|ts|kt|sh|toml|service|timer)|/))"
                  r"(?:::[^`]*)?`")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _between(text: str, start: str, end: str) -> str:
    """Le texte d'une section : de la ligne qui commence par ``start`` à celle qui commence par ``end``."""
    lines = text.splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith(start))
    last = next(i for i, line in enumerate(lines) if i > first and line.startswith(end))
    return "\n".join(lines[first:last])


def _decisions() -> dict[str, str]:
    """Chaque décision, par son numéro (le nom de son fichier) : son texte."""
    return {path.stem: _text(path) for path in sorted(FOLDER.glob("*.md"))}


def _entries() -> list[str]:
    return list(_decisions())


def _skipped() -> set[str]:
    """Les numéros que l'en-tête déclare non attribués : sautés, ils ne portent aucune entrée."""
    found = SKIPPED.search(_text(DECISIONS))
    return set(found.group(1).split(", ")) if found else set()


def _links() -> dict[str, dict[str, set[str]]]:
    """Les renvois de chaque décision, lus sur ses lignes en italique : ``{"0031": {"Révise": {…}, "Révisée par": …}}``.

    Une même ligne peut porter les deux sens (« *Révise 0020 (en partie). Révisée par 0039.* ») : chaque numéro va au
    dernier mot de renvoi qui le précède. Une décision ne dit chaque mot qu'une fois, ses numéros à la suite (« Révisée
    par 0194, 0197 », jamais une seconde ligne « Révisée par 0197 ») ; un mot qui ne commence pas la ligne suit un
    point (« …aussi). Révisée par 0219 », jamais collé à la parenthèse d'avant).
    """
    links: dict[str, dict[str, set[str]]] = {}
    for current, text in _decisions().items():
        links[current] = {word: set() for word in FORWARD | BACKWARD}
        said: set[str] = set()
        for line in text.splitlines():
            if not line.lstrip("*").startswith(("Révis", "Remplac")):
                continue
            assert line.endswith("*"), f"{current} : une ligne de renvoi tient sur une ligne, sinon ses numéros échappent"
            opening = len(line) - len(line.lstrip("*"))
            word = None
            for found in LINK.finditer(line):
                token = found.group()
                if not token.isdigit():
                    assert token not in said, f"{current} : « {token} » se dit une fois, ses numéros à la suite"
                    assert found.start() == opening or line[:found.start()].endswith(". "), \
                        f"{current} : « {token} » ouvre sa phrase, après un point"
                    said.add(token)
                    word = token
                elif word is not None:
                    links[current][word].add(token)
    return links


# ── les décisions ──

def test_the_decisions_are_numbered_without_gap_or_double():
    numbers = _entries()
    skipped = _skipped()
    astray = [number for number, text in _decisions().items() if not text.startswith(f"# {number} — ")]
    assert not astray, f"un fichier s'ouvre sur « # NNNN — Titre », à son numéro : {astray}"
    assert not skipped & set(numbers), f"non attribués, mais portés par une entrée : {sorted(skipped & set(numbers))}"
    assert all(n < max(numbers) for n in skipped), f"un numéro à venir n'est pas sauté : {sorted(skipped)}"
    assert sorted(numbers) == [n for n in (f"{i:04d}" for i in range(1, int(max(numbers)) + 1)) if n not in skipped]


def test_every_revision_is_named_on_both_sides():
    """« Révise X » appelle, dans X, « Révisée par » ou « Remplacée par » (son remplaçant dit « Révise X
    (entièrement) ») ; et chacun de ceux-là appelle « Révise » (ou « Remplace ») chez celle qu'il nomme."""
    links = _links()
    one_sided = []
    for number, said in sorted(links.items()):
        for word in sorted(FORWARD | BACKWARD):
            answers = BACKWARD if word in FORWARD else FORWARD
            for other in sorted(said[word]):
                back = links.get(other)
                if other == number or back is None or not any(number in back[w] for w in answers):
                    one_sided.append(f"{number} dit « {word} {other} »")
    assert not one_sided, one_sided


def test_every_decision_is_in_the_index_once_under_its_title():
    listed = LISTED.findall(_text(DECISIONS))
    titles = {number: ENTRY.match(text).group(2) for number, text in _decisions().items()}
    assert sorted(number for number, _title in listed) == sorted(titles)
    assert not [number for number, title in listed if titles[number] != title], "l'index reprend le titre du fichier"


def test_every_cited_adr_has_its_entry():
    known = set(_entries())
    sources = [*sorted(PACKAGE.rglob("*.py")), ROOT / "persona" / "voix.yaml", *DOCS]
    missing = {f"{n} ({path.relative_to(REPO)})" for path in sources for n in CITED.findall(_text(path))
               if n not in known}
    # « Révise 0034 », « Révisée par 0081 » : les renvois entre décisions
    for number, text in _decisions().items():
        for line in text.splitlines():
            if line.startswith("*") and ("Révis" in line or "Remplacée" in line):
                missing |= {f"{n} (decisions/{number}.md)" for n in re.findall(r"\b\d{4}\b", line) if n not in known}
    assert not missing, sorted(missing)


# ── les trames du chat ──

#: les portes (ADR 0213) parlent leurs propres protocoles, pas celui du chat : la boîte d'envoi de Teams en direct
#: (``/api/teams/live``, ADR 0251) se décrit dans le README de l'extension
DOORS = PACKAGE / "adapters" / "web" / "doors.py"
EXTENSION_README = EXTENSION / "README.md"


def _types(path: Path) -> set[str]:
    """Les trames qu'un fichier construit : chaque dict littéral qui porte un ``"type"``."""
    out: set[str] = set()
    for node in ast.walk(ast.parse(_text(path))):
        if isinstance(node, ast.Dict):
            out |= {v.value for k, v in zip(node.keys, node.values, strict=True)
                    if isinstance(k, ast.Constant) and k.value == "type"
                    and isinstance(v, ast.Constant) and isinstance(v.value, str)}
    return out


def _emitted() -> set[str]:
    """Les trames que le serveur du chat construit (hors des portes)."""
    out: set[str] = set()
    for path in sorted((PACKAGE / "adapters" / "web").glob("*.py")):
        if path != DOORS:
            out |= _types(path)
    return out


def test_the_live_teams_frames_are_those_the_extension_readme_describes():
    said = set(re.findall(r'`\{"type": "(\w+)"', _text(EXTENSION_README)))
    assert said == _types(DOORS), "frontend/ExtensionChromeTeams/README.md contre ce qu'émet adapters/web/doors.py"


def _read() -> set[str]:
    """Les trames que le serveur lit : les ``kind == "…"`` de ``ChatSession.dispatch``."""
    tree = ast.parse(_text(PACKAGE / "adapters" / "web" / "chat_session.py"))
    dispatch = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "dispatch")
    return {c.comparators[0].value for c in ast.walk(dispatch)
            if isinstance(c, ast.Compare) and isinstance(c.left, ast.Name) and c.left.id == "kind"
            and isinstance(c.comparators[0], ast.Constant)}


def test_the_chat_frames_are_those_the_protocol_describes():
    doc = _text(CHAT)
    sent = set(re.findall(r"^\| `(\w+)` \|", _between(doc, "## 3.", "## 4."), re.M))
    served = set(re.findall(r"\*\*`(\w+)`\*\*", _between(doc, "## 4.", "## 5.")))
    assert sent == _read() - IGNORED, "protocole-chat.md § 3 contre ce que lit adapters/web/chat_session.py"
    assert served == _emitted(), "protocole-chat.md § 4 contre ce qu'émet adapters/web/"


def _terminal_read() -> set[str]:
    """Les trames que le terminal lit : ce qu'il compare au ``type`` d'une trame (``kind``, ``frame["type"]``)."""
    sides = {"kind", "frame['type']", "frame.get('type')"}
    return {c.comparators[0].value for c in ast.walk(ast.parse(_text(TERMINAL_CODE)))
            if isinstance(c, ast.Compare) and ast.unparse(c.left) in sides
            and isinstance(c.comparators[0], ast.Constant) and isinstance(c.comparators[0].value, str)}


def test_the_terminal_frames_are_those_its_page_describes():
    doc = _text(TERMINAL_DOC)
    sent = set(re.findall(r"^\| `(\w+)` \|", _between(doc, "## Ce que le client envoie", "## Ce que le serveur"), re.M))
    served = set(re.findall(r"\*\*`(\w+)`\*\*", _between(doc, "## Ce que le serveur envoie", "## Les règles")))
    assert sent == _terminal_read(), "serveurs/terminal.md contre ce que lit app/domains/bastion/api/terminal.py"
    assert served == _types(TERMINAL_CODE), "serveurs/terminal.md contre ce qu'émet app/domains/bastion/api/terminal.py"


# ── la ligne de commande ──

class _Built(Exception):
    """L'analyseur est construit : on l'arrête avant qu'il lise quoi que ce soit."""


def _parser(monkeypatch: pytest.MonkeyPatch) -> argparse.ArgumentParser:
    caught: list[argparse.ArgumentParser] = []

    def grab(self: argparse.ArgumentParser, *_args: object, **_kwargs: object) -> None:
        caught.append(self)
        raise _Built

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", grab)
    with pytest.raises(_Built):
        cli.main([])
    return caught[0]


def _choices(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser | None]:
    """Ses sous-commandes : des sous-analyseurs, ou un premier argument à choix (``mika sim selftest|run|sonde``)."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    first = next((a for a in parser._actions if not a.option_strings and a.choices), None)
    return dict.fromkeys(first.choices) if first is not None else {}


def _documented() -> dict[str, set[str] | None]:
    """La table « Toutes les sous-commandes » : chaque commande, et ses sous-commandes quand la table les énumère."""
    table = _between(_text(COMMANDS), "Toutes les sous-commandes", "Codes de sortie")
    out: dict[str, set[str] | None] = {}
    for row in (line for line in table.splitlines() if line.startswith("| `")):
        for token in re.findall(r"`([^`]+)`", row.split(" | ")[0]):
            words = token.replace("\\|", "|").split()
            if words[0].startswith("-"):
                continue  # une option (« --client screen|mobile »), pas une commande
            subs = words[1] if len(words) > 1 and not words[1].startswith(("-", "<", "[")) else None
            out[words[0]] = set(subs.split("|")) if subs else None
    return out


def test_the_cli_table_names_every_command_and_only_those(monkeypatch):
    real = _choices(_parser(monkeypatch))
    documented = _documented()
    assert set(documented) == set(real), "docs/moteur/commandes.md contre app/cli/"
    for command, subs in documented.items():
        if subs is None:
            continue
        parser = real[command]
        actual = set(_choices(parser)) if parser is not None else set()
        if len(subs) > 1:
            assert subs == actual, f"mika {command}"
        else:
            assert subs <= actual, f"mika {command}"


# ── les chemins ──

def _bases(doc: Path) -> tuple[Path, ...]:
    """D'où se lit un chemin court : une page d'un client ne lit les siens que chez lui (« `docs/carte.md` » n'est pas
    celui du voisin), une page du moteur dans ``BASES``."""
    for client, own in CLIENTS.items():
        if client in doc.parents:
            return (doc.parent, *own, REPO)
    return (doc.parent, *BASES)


def test_setup_guides_match_the_connectors():
    """Les valeurs à saisir chez les fournisseurs doivent rester celles que les clients utilisent."""
    from mika.adapters.agenda.oauth import GOOGLE_SCOPE, MICROSOFT_SCOPES, RETURN_PATH
    from mika.adapters.mail.oauth import SCOPES
    from mika.app.settings import PUSH_KEY_FILE

    guides = ROOT / "deploy" / "docs"
    google = _text(guides / "google.md")
    assert f"`{GOOGLE_SCOPE}`" in google and f"https://mika.example.org{RETURN_PATH}`" in google
    microsoft = _text(guides / "microsoft.md")
    for scope in {*SCOPES.split(), *MICROSOFT_SCOPES.split()}:
        assert f"`{scope}`" in microsoft
    phone = _text(guides / "telephone.md")
    assert PUSH_KEY_FILE in phone and "/auth/push" in phone
    gradle = _text(REPO / "frontend/Android/app/build.gradle.kts")
    package = re.search(r'applicationId = "([^"]+)"', gradle)[1]
    suffix = re.search(r'applicationIdSuffix = "([^"]+)"', gradle)[1]
    assert f"`{package}`" in phone and f"`{package}{suffix}`" in phone


def test_map_setup_matches_the_server():
    """Les clés se configurent sur le moteur et les commandes de chargement doivent rester disponibles."""
    from mika.adapters.maps.config import REVIEWS_KEY_ENV, TOURISM_KEY_ENV

    guides = ROOT / "deploy" / "docs"
    for path in (REPO / "demarrer.md", REPO / "getting-started.md", ROOT / "README.md", ROOT / "deploy" / "README.md",
                 guides / "cartes-tourisme-avis.md"):
        page = _text(path)
        assert TOURISM_KEY_ENV in page and REVIEWS_KEY_ENV in page, path
    loading = _text(guides / "cartes.md")
    for command in ("extraire", "polices", "lieux"):
        assert f"carte {command}" in loading


@pytest.mark.parametrize(("home", "folder", "translation"), [
    ("README.fr.md", "decouvrir", "discover"),
    ("README.md", "discover", "decouvrir"),
])
def test_showcase_links_to_paired_pages(home, folder, translation):
    """Chaque carte ouvre une page grand public dont le sélecteur de langue permet un aller-retour."""
    landing = _text(REPO / home)
    pages = set((REPO / folder).glob("*.md"))
    assert pages and {REPO / ref for ref in re.findall(rf'href="({folder}/[^"#]+[.]md)', landing)} == pages
    for page in pages:
        cross = re.findall(rf'href="[.][.]/{translation}/([^/"]+[.]md)"', _text(page))
        assert len(cross) == 1, page
        alternate = REPO / translation / cross[0]
        assert f'href="../{folder}/{page.name}"' in _text(alternate), page


def test_every_cited_path_exists():
    missing = []
    for doc in DOCS:
        for cited in PATH.findall(_text(doc)):
            if cited not in UNVERSIONED and not any((base / cited).exists() for base in _bases(doc)):
                missing.append(f"{doc.relative_to(REPO)} : {cited}")
    assert not missing, missing


# ── la taille ──

#: les plafonds d'une page (ADR 0320), en octets, et celui d'une ligne, en caractères
PAGE, DECISION, INDEX, LINE = 20_000, 5_000, 32_000, 400


def _pages() -> list[Path]:
    """Toute la doc qu'on lit par cartes et par fiches : les instructions du dépôt, la carte du moteur et ses fiches,
    les protocoles, la console, les décisions, la mise en service, le README et les fiches de chaque client."""
    pages = [REPO / "CLAUDE.md", REPO / "README.md", REPO / "README.fr.md",
             REPO / "demarrer.md", REPO / "getting-started.md",
             *(REPO / "decouvrir").glob("*.md"), *(REPO / "discover").glob("*.md"),
             ARCHITECTURE, ROOT / "README.md",
             *(ROOT / "docs").rglob("*.md"), *(ROOT / "deploy").rglob("*.md"),
             *(REPO / ".claude" / "rules").glob("*.md")]
    for client in CLIENTS:
        pages += [client / "README.md", *(client / "docs").rglob("*.md")]
    return sorted(pages)


def test_no_page_outgrows_one_reading():
    """Une page qui dépasse se coupe par sous-sujet : elle reste la fiche d'entrée, ses sous-fiches vont dans un dossier
    à son nom. Une décision trop longue raconte le comment, qui va dans la fiche de son sujet."""
    too_big, too_long = [], []
    for page in _pages():
        raw = page.read_bytes()
        decision = FOLDER in page.parents
        ceiling = DECISION if decision else INDEX if page == DECISIONS else PAGE
        if len(raw) > ceiling:
            too_big.append(f"{page.relative_to(REPO)} : {len(raw)} octets, plafond {ceiling}")
        if not decision:  # une décision est courte et se lit en entier : chacune de ses puces tient sur une ligne
            too_long += [f"{page.relative_to(REPO)}:{number} : {len(line)} caractères, plafond {LINE}"
                         for number, line in enumerate(raw.decode("utf-8").splitlines(), 1) if len(line) > LINE]
    assert not too_big, too_big
    assert not too_long, too_long
