"""Les codes 2FA du coffre (RFC 6238, ADR 0329) : les vecteurs officiels de la RFC pour SHA1, SHA256 et SHA512 à 8
chiffres ; une adresse ``otpauth://`` lue et réécrite sans rien perdre ; une clé en base32 telle qu'on la colle ; les
refus (un compteur ``hotp``, 7 chiffres, un algorithme inconnu, une clé qui n'est pas du base32) ; le temps qui reste
au code."""

from __future__ import annotations

import base64

import pytest

from mika.adapters.vault import totp
from mika.ports.vault import VaultError

#: RFC 6238, annexe B : les graines de chaque algorithme (en ASCII), puis l'instant et les trois codes à 8 chiffres
SEEDS = {"SHA1": b"12345678901234567890", "SHA256": b"12345678901234567890123456789012",
         "SHA512": b"1234567890123456789012345678901234567890123456789012345678901234"}
VECTORS = [
    (59, "94287082", "46119246", "90693936"),
    (1111111109, "07081804", "68084774", "25091201"),
    (1111111111, "14050471", "67062674", "99943326"),
    (1234567890, "89005924", "91819424", "93441116"),
    (2000000000, "69279037", "90698825", "38618901"),
    (20000000000, "65353130", "77737706", "47863826"),
]


def _b32(raw: bytes) -> str:
    return base64.b32encode(raw).decode().rstrip("=")


@pytest.mark.parametrize(("at", "sha1", "sha256", "sha512"), VECTORS)
def test_the_rfc_6238_vectors(at, sha1, sha256, sha512):
    for algorithm, expected in (("SHA1", sha1), ("SHA256", sha256), ("SHA512", sha512)):
        uri = f"otpauth://totp/RFC:test?secret={_b32(SEEDS[algorithm])}&algorithm={algorithm}&digits=8&period=30"
        assert totp.code(totp.parse(uri), at) == expected, algorithm


def test_an_otpauth_address_is_read_and_written_back_whole():
    spec = totp.parse("otpauth://totp/Mon%20Service:compte%40example.org?secret=JBSWY3DPEHPK3PXP&issuer=Mon%20Service"
                      "&algorithm=sha256&digits=8&period=60")
    assert (spec.algorithm, spec.digits, spec.period, spec.issuer, spec.account) == \
        ("SHA256", 8, 60, "Mon Service", "compte@example.org")
    again = totp.parse(totp.uri(spec))
    assert again == spec
    assert "JBSWY3DPEHPK3PXP" not in repr(spec)


def test_a_base32_key_is_read_as_it_is_pasted():
    spec = totp.parse("jbsw y3dp-ehpk 3pxp")
    assert spec.secret == base64.b32decode("JBSWY3DPEHPK3PXP")
    assert (spec.algorithm, spec.digits, spec.period) == ("SHA1", 6, 30)
    assert len(totp.code(spec, 0)) == 6


@pytest.mark.parametrize("bad", [
    "otpauth://hotp/X?secret=JBSWY3DPEHPK3PXP&counter=1",
    "otpauth://totp/X?secret=JBSWY3DPEHPK3PXP&digits=7",
    "otpauth://totp/X?secret=JBSWY3DPEHPK3PXP&algorithm=MD5",
    "otpauth://totp/X?secret=JBSWY3DPEHPK3PXP&period=0",
    "otpauth://totp/X?issuer=X",
    "https://totp/X?secret=JBSWY3DPEHPK3PXP",
    "pas du base32 !",
    "ABC",
    "",
    "otpauth://[x",  # M1 : une adresse malformée, dite illisible (et non une ValueError, un 500)
])
def test_what_is_not_a_time_code_is_refused(bad):
    with pytest.raises(VaultError):
        totp.parse(bad)


def test_the_code_says_how_long_it_has_left():
    spec = totp.parse("JBSWY3DPEHPK3PXP")
    now = totp.now_code(spec, 61)
    assert now.remaining == 29 and now.period == 30 and now.code == totp.code(spec, 61)
    assert now.code not in repr(now)
    assert totp.now_code(spec, 60).remaining == 30
