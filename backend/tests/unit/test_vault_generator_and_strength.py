"""Le générateur et la force du coffre (ADR 0329).

- **le générateur** tire des caractères (la longueur dite ; chaque sorte demandée au moins une fois ; aucun caractère
  qu'on confond à la lecture) ou une phrase de passe (des mots de la liste, joints par le séparateur ; une majuscule et
  un nombre si on les veut) ; il refuse ce qui est hors des bornes ; deux tirages ne se ressemblent pas ;
- **la liste des mots** compte au moins 1 296 mots français courts, de lettres a-z, sans doublon ni paire
  singulier/pluriel ;
- **la force** : un mot de passe courant (à des chiffres près, ou écrit en chiffres) est faible, un code de six
  chiffres aussi ; deux mots et un nombre, moyen ; ce que le générateur tire par défaut, fort.
"""

from __future__ import annotations

import re

import pytest

from mika.adapters.vault import generator, lists
from mika.adapters.vault.strength import bits, is_common, strength
from mika.ports.vault import CHARACTERS, MEDIUM, PASSPHRASE, STRONG, WEAK, Recipe, VaultError

AMBIGUOUS = set("lIoO01")


def test_characters_have_their_length_and_each_kind_asked():
    for _ in range(50):
        value = generator.generate(Recipe(CHARACTERS, length=12))
        assert len(value) == 12
        assert re.search(r"[a-z]", value) and re.search(r"[A-Z]", value) and re.search(r"\d", value)
        assert any(c in generator.SYMBOLS for c in value)
        assert not AMBIGUOUS & set(value)
    plain = generator.generate(Recipe(CHARACTERS, length=30, upper=False, digits=False, symbols=False))
    assert re.fullmatch(r"[a-z]{30}", plain)


def test_two_draws_differ():
    assert len({generator.generate(Recipe()) for _ in range(20)}) == 20


def test_a_passphrase_is_words_of_the_list():
    value = generator.generate(Recipe(PASSPHRASE, words=6, separator="_", upper=False, digits=False))
    parts = value.split("_")
    assert len(parts) == 6 and all(p in lists.word_set() for p in parts)
    dressed = generator.generate(Recipe(PASSPHRASE, words=4))
    parts = dressed.split("-")
    assert len(parts) == 5 and parts[-1].isdigit() and 10 <= int(parts[-1]) <= 99
    assert sum(p[0].isupper() for p in parts[:-1]) == 1


@pytest.mark.parametrize("recipe", [Recipe(CHARACTERS, length=7), Recipe(CHARACTERS, length=129),
                                    Recipe(PASSPHRASE, words=2), Recipe(PASSPHRASE, words=13),
                                    Recipe(PASSPHRASE, separator="a"), Recipe(PASSPHRASE, separator=" "),
                                    Recipe(PASSPHRASE, separator="----"), Recipe("autre")])
def test_what_is_out_of_bounds_is_refused(recipe):
    with pytest.raises(VaultError):
        generator.generate(recipe)


def test_the_word_list_is_long_short_and_plain():
    words = lists.words()
    assert len(words) >= 1296
    assert len(set(words)) == len(words)
    assert all(re.fullmatch(r"[a-z]{3,8}", w) for w in words)
    found = set(words)
    assert not [w for w in words if w[-1] in "se" and w[:-1] in found]


@pytest.mark.parametrize("value", ["123456", "azerty", "soleil2019", "P@ssw0rd!", "Azerty123", "chocolat", "730519",
                                   "aaaaaaaa", "abcdef"])
def test_a_common_or_short_value_is_weak(value):
    assert strength(value) == WEAK


def test_common_passwords_are_known_through_their_dressing():
    assert is_common("Soleil2019!") and is_common("p4ssw0rd") and not is_common("Kq7!vR2m#Lx9wT")


@pytest.mark.parametrize("value", ["Moreau.Lille59", "mardi-houle-Cobalt-38"])
def test_two_words_and_a_number_are_medium(value):
    assert strength(value) == MEDIUM


@pytest.mark.parametrize("value", ["Kq7!vR2m#Lx9wT", "Lw4$hP0n!eZ2", "ovh-ak-4f1b0e9c-AS-7d22e81f",
                                   "falaise-Ortie-cobalt-renard-tulipe-7"])
def test_long_random_or_many_words_are_strong(value):
    assert strength(value) == STRONG


def test_what_the_generator_draws_by_default_is_strong():
    for recipe in (Recipe(), Recipe(PASSPHRASE)):
        for _ in range(20):
            assert strength(generator.generate(recipe)) == STRONG


def test_an_empty_value_has_no_strength():
    assert strength("") == "" and bits("") == 0
