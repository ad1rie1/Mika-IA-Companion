"""Les références au coffre dans une commande du bastion (ADR 0332, ``contracts/bastion.py``) : elle écrit
``⟦coffre:<entrée>⟧`` ; le serveur la remplace au moment d'envoyer par ce que le résolveur donne (après avoir jugé son
niveau sur l'entrée), et garde les valeurs pour le masque — jamais dans un ``repr``.

Et le tableau de droits d'une machine (ADR 0316) : sa ligne au contrat, sa sorte, la clé d'une machine.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from mika.contracts.bastion import (
    CLOSED_BASTION,
    MASK,
    NOT_ESCAPED,
    NOT_IN_HEREDOC,
    NOT_MULTILINE,
    NOT_SHORT,
    RIGHTS_SORT,
    BastionRule,
    Unplaceable,
    difference,
    forms_of,
    machine_resource,
    masked,
    reads_code,
    reference,
    references,
    resource_of,
    substitute,
    substitute_command,
)
from mika.ports.bastion import ALONE, INVISIBLE, LEVELS
from mika.vocab.rights import Rights

VALUES = {"edf": "mot-de-passe-edf-77", "nas-root": "racine:du/nas+1"}


def test_references_are_read_in_order_without_duplicates():
    text = f"mysql -p{reference('edf')} && echo {reference('nas-root')} {reference('edf')}"
    assert references(text) == ("edf", "nas-root")
    assert references("⟦coffre:EDF⟧ ⟦coffre:⟧ ⟦coffre:a b⟧ [coffre:edf]") == ()
    assert references("") == ()


def test_substitution_sends_the_values_and_keeps_them_for_the_mask_only():
    asked: list[str] = []

    def resolve(key: str) -> str:
        asked.append(key)
        return VALUES[key]

    sent = substitute(f"echo {reference('edf')} | sudo -S -u {reference('nas-root')} id; {reference('edf')}", resolve)
    assert sent.text == f"echo {VALUES['edf']} | sudo -S -u {VALUES['nas-root']} id; {VALUES['edf']}"
    assert sent.used == ("edf", "nas-root") and asked == ["edf", "nas-root"]
    assert set(sent.values) == set(VALUES.values())
    assert all(v not in repr(sent) for v in VALUES.values())
    shown = masked(f"sortie : {sent.text}", forms_of(sent.values))
    assert all(v not in shown for v in VALUES.values()) and MASK in shown


def test_a_refused_reference_sends_nothing():
    def resolve(key: str) -> str:
        raise PermissionError(f"« {key} » : son niveau ne le permet pas")

    with pytest.raises(PermissionError):
        substitute(f"echo {reference('edf')}", resolve)
    plain = substitute("uptime", resolve)
    assert plain.text == "uptime" and plain.used == () and plain.values == ()


def test_the_rights_row_of_a_machine_lives_in_the_contract():
    assert RIGHTS_SORT == "serveurs"
    assert CLOSED_BASTION.level == INVISIBLE and BastionRule(level=ALONE).level == ALONE
    assert [code for code, _ in LEVELS] == ["invisible", "connait", "accord", "seule"]
    assert dict(LEVELS)["connait"] == "La connaît" and dict(LEVELS)["seule"] == "Seule"
    assert resource_of(machine_resource(42)) == 42 and resource_of("machine:x") is None
    assert resource_of("entree:42") is None and resource_of("machine:0") is None
    assert not [n for n in Rights.__dataclass_fields__ if "bastion" in n or "serveur" in n or "machine" in n]
    assert Rights().sort(RIGHTS_SORT) == {}


def test_the_difference_of_a_written_file_is_bounded():
    diff = difference("a\nb\n", "a\nc\n", "/etc/app.conf")
    assert "--- /etc/app.conf (avant)" in diff and "-b\n" in diff and "+c\n" in diff
    long = difference("", "x\n" * 5000, "/etc/gros", limit=200)
    assert len(long) < 300 and "différence coupée" in long
    assert difference("même\n", "même\n", "/etc/x") == ""


# ── une commande ne porte aucune valeur (relecture F : C1, I4, les valeurs courtes) ──

TRAPS = ["ab'c;Zq9x", "x'; echo VOLE >&2; '", "$(echo VOLE >&2)", "`echo VOLE >&2`", "a b  c\t*", "dos\\x\"y",
         "  blancs  ", "-n -e"]
SHELLS = [sh for sh in ("/bin/sh", "/bin/bash", "/bin/dash", "/bin/zsh") if shutil.which(sh)]


def test_a_command_carries_no_value_it_reads_them_first_on_its_input():
    sent = substitute_command(f"mysql -p{reference('edf')} -e 'select 1' && echo {reference('nas-root')}",
                              lambda key: VALUES[key])
    assert all(v not in sent.text for v in VALUES.values()) and "⟦" not in sent.text
    assert sent.head == f"{VALUES['edf']}\n{VALUES['nas-root']}\n" and set(sent.values) == set(VALUES.values())
    assert all(v not in repr(sent) for v in VALUES.values())
    assert substitute_command("uptime", lambda key: "jamais").text == "uptime"


@pytest.mark.parametrize("shell", SHELLS)
def test_a_value_stays_one_word_whatever_it_holds_and_wherever_she_writes_it(shell):
    """Sa valeur ne casse ni sa citation ni la commande, et rien d'elle ne s'exécute — entre apostrophes, entre
    guillemets, dans $'…', dans une substitution, une chaîne en ligne."""
    shapes = {"printf '%s' {r}": "{v}", "printf '%s' '{r}'": "{v}", 'printf "%s" "a-{r}-b"': "a-{v}-b",
              "printf '%s' $'{r}'": "{v}", "x=`printf '%s' {r}`; printf '%s' \"$x\"": "{v}",
              "printf '%s' \"$(printf '%s' {r})\"": "{v}", "cat <<<{r}": "{v}\n", "cat; printf '%s' {r}": "suite{v}"}
    for value in TRAPS:
        for command, want in shapes.items():
            sent = substitute_command(command.replace("{r}", reference("k")), lambda _key, v=value: v)
            ran = subprocess.run([shell, "-c", sent.text], input=sent.head + "suite", capture_output=True, text=True,
                                 timeout=10)
            assert ran.stdout == want.replace("{v}", value) and "VOLE" not in ran.stderr, (value, command)


def test_a_reference_that_cannot_leave_safely_is_refused_before_anything_opens():
    opened: list[str] = []

    def resolve(key: str) -> str:
        opened.append(key)
        return "valeur-assez-longue"

    for command, why in ((f"echo \\{reference('k')}", NOT_ESCAPED), (f"cat <<FIN\n{reference('k')}\nFIN", NOT_IN_HEREDOC)):
        with pytest.raises(Unplaceable) as caught:
            substitute_command(command, resolve)
        assert caught.value.why == why
    assert opened == []
    with pytest.raises(Unplaceable) as caught:
        substitute_command(f"echo {reference('k')}", lambda _key: "deux\nlignes")
    assert caught.value.why == NOT_MULTILINE
    assert reads_code("sh") and reads_code("sudo -i") and reads_code("python3") and reads_code("ssh nas")
    assert not reads_code("sudo -S id") and not reads_code("cat") and not reads_code("bash -lc 'id'")


def test_a_value_too_short_to_be_masked_does_not_leave():
    """Moins de ``MASK_MIN`` caractères (comptés comme le modèle les lit) : elle ne serait pas masquée au retour."""
    for value in ("123", "ab\u200b"):
        with pytest.raises(Unplaceable) as caught:
            substitute_command(f"echo {reference('pin')}", lambda _key, v=value: v)
        assert caught.value.why == NOT_SHORT
        with pytest.raises(Unplaceable):
            substitute(f"pin={reference('pin')}", lambda _key, v=value: v)
