"""La forme commune de ses outils de fichiers (ADR 0344) : lire par lignes numérotées, retoucher par fragments exacts,
tous ou aucun, montrer ce qui a changé."""

from __future__ import annotations

from mika.vocab.phrasebook import phrase
from mika.vocab.textedit import Edit, apply_edits, around, last_line, numbered, read_lines, spans_in


def test_edits_replace_exact_fragments_all_or_nothing():
    text = "a = 1\nb = 2\na = 1\n"
    assert apply_edits(text, [Edit(old_string="b = 2", new_string="b = 3")], "x_read") == ("a = 1\nb = 3\na = 1\n", "")
    assert apply_edits(text, [Edit(old_string="a = 1", new_string="a = 0", replace_all=True)], "x_read")[0] == \
        "a = 0\nb = 2\na = 0\n"
    same, why = apply_edits(text, [Edit(old_string="b = 2", new_string="b = 9"), Edit(old_string="a = 1",
                                                                                         new_string="a = 5")], "x_read")
    assert same == text and "se trouve 2 fois (lignes 1, 3)" in why  # la seconde échoue : la première ne passe pas
    missing = apply_edits(text, [Edit(old_string="c = 3", new_string="")], "forge_read")[1]
    assert "ne trouve pas son fragment" in missing and "(forge_read)" in missing, "le refus nomme l'outil qui relit"
    assert "par lui-même" in apply_edits(text, [Edit(old_string="a", new_string="a")], "x_read")[1]


def test_a_file_reads_numbered_from_a_line_for_some_lines():
    text = "\n".join(f"ligne {i}" for i in range(1, 11))
    body, total = numbered(text, 4, 3)
    assert total == 10 and body.splitlines() == ["     4\tligne 4", "     5\tligne 5", "     6\tligne 6"]
    assert last_line(4, 3, total) == 6 and last_line(9, 5, total) == 10


def test_what_changed_shows_with_a_little_around():
    text = "\n".join(f"l{i}" for i in range(1, 21))
    edits = [Edit(old_string="l10", new_string="DIX")]
    changed, _ = apply_edits(text, edits, "x_read")
    shown = around(changed, spans_in(changed, edits)).splitlines()
    assert shown == ["     8\tl8", "     9\tl9", "    10\tDIX", "    11\tl11", "    12\tl12"]


def test_a_reading_given_a_room_keeps_whole_lines_and_its_header_says_where_it_stops():
    text = "\n".join(f"ligne {i:04d} " + "x" * 40 for i in range(1, 501))
    said = read_lines("gros.conf", text, 100, 0, room=2000)
    head, *lines = said.splitlines()
    assert len(said) <= 2000 and lines and all(line.endswith("x" * 40) for line in lines)  # rien de coupé
    last = 99 + len(lines)
    assert head == phrase("textedit.read_range", path="gros.conf", first=100, last=last, total=500)
    assert lines[0] == "   100\tligne 0100 " + "x" * 40
    assert read_lines("un.txt", "y" * 5000, 1, 0, room=100).count("y") == 5000, "une ligne au moins, même longue"
    assert read_lines("gros.conf", text, 100, 0) == read_lines("gros.conf", text, 100, 0, room=0)
