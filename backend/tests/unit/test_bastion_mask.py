"""Le masque du bastion (ADR 0332, ``contracts/bastion.py``) : tout ce qui revient vers le modèle, vers la base du
bastion et vers le journal y passe.

- **une valeur connue** est masquée sous toutes ses formes : brute, encodée pour une adresse, en base64 (seule ou prise
  dans un flux plus long, comme un en-tête ``Basic``), en hexadécimal, échappée pour du JSON ; une valeur trop courte
  ne l'est pas (elle mangerait tout) ;
- **les formes connues** le sont sans qu'on les sache : un bloc de clé privée (fini ou non), un jeton qui en a la
  forme, ce qui suit ``Bearer``, le mot de passe d'une adresse ;
- **un flux** (``StreamMask``) masque une valeur coupée entre deux morceaux, où que tombe la coupure — vérifié
  position par position, puis par des propriétés (hypothesis) ; ce qui n'a rien de secret passe tel quel.
"""

from __future__ import annotations

import base64
import json
import re
import time
from urllib.parse import quote, quote_plus

from hypothesis import given, settings
from hypothesis import strategies as st

from mika.contracts.bastion import MASK, MASK_MIN, StreamMask, for_model, forms_of, masked

SECRET = "Kq7!vR2m#L x9/é+=&"
OTHER = "deuxieme-valeur-42"


def leaks(text: str, value: str) -> list[str]:
    """Les formes de ``value`` qu'on retrouve encore dans ``text``."""
    raw = value.encode()
    forms = {value, quote(value, safe=""), quote_plus(value), base64.b64encode(raw).decode(),
             base64.urlsafe_b64encode(raw).decode().rstrip("="), raw.hex(), raw.hex().upper(),
             json.dumps(value)[1:-1]}
    return [f for f in forms if f in text]


def test_a_known_value_is_masked_under_all_its_forms():
    raw = SECRET.encode()
    shown = "\n".join([
        f"brut {SECRET}",
        f"adresse https://exemple.fr/?p={quote(SECRET, safe='')}&q={quote_plus(SECRET)}",
        f"minuscules {re.sub('%[0-9A-F]{2}', lambda m: m.group(0).lower(), quote(SECRET, safe=''))}",
        f"base64 {base64.b64encode(raw).decode()} url {base64.urlsafe_b64encode(raw).decode().rstrip('=')}",
        f"hex {raw.hex()} HEX {raw.hex().upper()}",
        f'json {json.dumps({"p": SECRET})}',
    ])
    out = masked(shown, forms_of([SECRET]))
    assert leaks(out, SECRET) == []
    assert out.count(MASK) >= 9 and out.startswith("brut " + MASK)


def test_a_value_inside_a_longer_base64_stream_is_masked():
    for user in ("a", "ad", "adrien"):  # les trois décalages possibles dans le flux
        header = "Authorization: Basic " + base64.b64encode(f"{user}:{SECRET}".encode()).decode()
        out = masked(header, forms_of([SECRET]))
        assert MASK in out
        assert base64.b64encode(f"{user}:{SECRET}".encode()).decode() not in out


def test_a_short_value_is_not_masked_and_an_empty_list_changes_nothing():
    assert forms_of(["abc", ""]) == ()
    assert masked("abc abc", forms_of(["abc"])) == "abc abc"
    plain = "tout va bien : 3 fichiers copiés, 0 erreur\n"
    assert masked(plain) == plain
    assert len("abcd") == MASK_MIN and "abcd" in forms_of(["abcd"])


def test_known_shapes_are_masked_without_being_told():
    block = ("-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\nAAAABG5vbmUAAAAEbm9uZQ==\n"
             "-----END OPENSSH PRIVATE KEY-----")
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\n-----END RSA PRIVATE KEY-----"
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
    text = "\n".join([
        f"avant\n{block}\naprès", pem, "ghp_" + "a1B2" * 9, "AKIA" + "ABCDEFGHIJKLMNOP", jwt,
        "Authorization: Bearer abcdef0123456789abcdef", "git clone https://adrien:jeton-secret@forge.exemple/x.git",
        "glpat-" + "x" * 20, "sk-" + "Z" * 30, "xoxb-" + "1" * 20,
    ])
    out = masked(text)
    for gone in ("b3BlbnNzaC1rZXktdjEAAAAA", "MIIEpAIBAAKCAQEA", "a1B2a1B2", "ABCDEFGHIJKLMNOP", jwt,
                 "abcdef0123456789abcdef", "jeton-secret", "x" * 20, "Z" * 30, "1" * 20):
        assert gone not in out, gone
    assert "avant" in out and "après" in out and "https://adrien:" + MASK + "@forge.exemple" in out
    assert "Bearer " + MASK in out


def test_a_public_key_and_plain_words_stay_readable():
    public = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl nas"
    assert masked(public) == public
    assert masked("sk-court ghp_court eyJ.eyJ.x") == "sk-court ghp_court eyJ.eyJ.x"


def test_a_private_key_block_without_its_end_is_masked_to_the_end():
    text = "voici :\n-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\nla suite"
    assert masked(text) == "voici :\n" + MASK


def test_a_value_cut_between_two_chunks_is_masked_wherever_the_cut_falls():
    text = f"connexion avec {SECRET} réussie, et {base64.b64encode(SECRET.encode()).decode()} aussi\n"
    for cut in range(len(text) + 1):
        stream = StreamMask([SECRET])
        out = stream.feed(text[:cut]) + stream.feed(text[cut:]) + stream.flush()
        assert leaks(out, SECRET) == [], cut
        assert out == masked(text, forms_of([SECRET])), cut


def test_a_key_block_cut_into_lines_is_masked_and_a_value_added_later_is_too():
    stream = StreamMask()
    lines = ["$ cat id_ed25519\n", "-----BEGIN OPENSSH", " PRIVATE KEY-----\n", "b3BlbnNzaC1rZXktdjEAAAAA\n",
             "-----END OPENSSH PRIVATE KEY-----\n", "$ "]
    out = "".join(stream.feed(line) for line in lines) + stream.flush()
    assert "b3BlbnNzaC1rZXktdjEAAAAA" not in out and out.startswith("$ cat id_ed25519\n" + MASK)
    stream.add([OTHER])
    later = stream.feed(f"echo {OTHER[:5]}") + stream.feed(f"{OTHER[5:]} fin\n") + stream.flush()
    assert OTHER not in later and MASK in later


def test_a_stream_lets_plain_text_through_and_holds_only_a_short_tail():
    stream = StreamMask([SECRET])
    first = stream.feed("ligne une\nligne deux ")
    assert first == "ligne une\nligne deux "
    held = stream.feed("motcoupe")  # un mot en fin de morceau : il peut commencer quelque chose
    assert held == "" and stream.flush() == "motcoupe"


@settings(max_examples=200, deadline=None)
@given(before=st.text(alphabet="abc xyz:=\n", max_size=40), after=st.text(alphabet="abc xyz:=\n", max_size=40),
       secret=st.text(alphabet=st.characters(min_codepoint=33, max_codepoint=0x2FF,
                                             exclude_categories=("Cc", "Cf")), min_size=MASK_MIN, max_size=24),
       cuts=st.lists(st.integers(min_value=0, max_value=200), max_size=6))
def test_no_chunking_lets_a_known_value_through(before, after, secret, cuts):
    text = before + secret + after + secret
    stream = StreamMask([secret])
    edges = sorted({min(c, len(text)) for c in cuts})
    pieces = [text[a:b] for a, b in zip([0, *edges], [*edges, len(text)], strict=True)]
    out = "".join(stream.feed(p) for p in pieces) + stream.flush()
    assert secret not in out
    assert base64.b64encode(secret.encode()).decode() not in out


@settings(max_examples=200, deadline=None)
@given(text=st.text(alphabet="abcdefgh ijk\n.:", max_size=120), cuts=st.lists(st.integers(0, 120), max_size=6))
def test_text_without_a_secret_comes_out_unchanged_however_it_is_cut(text, cuts):
    stream = StreamMask(["une-valeur-absente"])
    edges = sorted({min(c, len(text)) for c in cuts})
    pieces = [text[a:b] for a, b in zip([0, *edges], [*edges, len(text)], strict=True)]
    assert "".join(stream.feed(p) for p in pieces) + stream.flush() == text


@settings(max_examples=300, deadline=None)
@given(parts=st.lists(st.sampled_from(["abc ", "x", "\n", "=", ":", "Bearer ", "ghp_", "a1B2" * 9, "-----BEGIN ",
                                       "OPENSSH PRIVATE KEY-----\n", "-----END OPENSSH PRIVATE KEY-----\n", "SECRET",
                                       "B64"]), max_size=14),
       cuts=st.lists(st.integers(0, 400), max_size=6))
def test_a_stream_masks_like_the_whole_text(parts, cuts):
    raw = SECRET.encode()
    text = "".join({"SECRET": SECRET, "B64": base64.b64encode(raw).decode()}.get(p, p) for p in parts)
    stream = StreamMask([SECRET])
    edges = sorted({min(c, len(text)) for c in cuts})
    pieces = [text[a:b] for a, b in zip([0, *edges], [*edges, len(text)], strict=True)]
    out = "".join(stream.feed(p) for p in pieces) + stream.flush()
    assert leaks(out, SECRET) == []
    assert out == masked(text, forms_of([SECRET]))


# ── ce que le modèle lit (relecture F : C2, I5, M2 des surfaces, les blancs d'une valeur) ──


def test_a_value_broken_by_what_the_model_does_not_read_is_masked():
    """Des caractères que le prompt retire (sans largeur, de contrôle), une couleur, des fins de ligne : la valeur
    se reformerait devant le modèle — le masque cherche dans ce qu'il lit."""
    b64 = base64.b64encode(SECRET.encode()).decode()
    broken = {
        "sans largeur": "\u200b".join(SECRET),
        "octets nuls": "\x00".join(SECRET),
        "couleur": SECRET[:5] + "\x1b[31m" + SECRET[5:] + "\x1b[0m",
        "base64 replié": "\n".join(b64[i:i + 7] for i in range(0, len(b64), 7)),
    }
    forms = forms_of([SECRET])
    for how, text in broken.items():
        model = for_model(f"avant {text} après", forms)
        assert MASK in masked(f"avant {text} après", forms) and MASK in model, how
        assert SECRET not in model and b64 not in model.replace("\n", ""), how
    assert for_model("\x1b[1mtitre\x1b[0m\u200b ok") == "titre ok"


def test_other_spellings_of_a_value_are_masked():
    value = 'p&ss<w>rd/"x\' $'
    raw = value.encode()
    spelled = {
        "go": json.dumps(value)[1:-1].replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"),
        "php": json.dumps(value)[1:-1].replace("/", "\\/"),
        "printf %q": re.sub(r"[^A-Za-z0-9_@%+=:,./-]", lambda m: "\\" + m.group(), value),
        "shell": value.replace("'", "'\\''"),
        "hex en lignes": raw.hex()[:10] + "\n" + raw.hex()[10:],
        "utf-16": value.encode("utf-16-le").decode("utf-8", "replace"),
    }
    for how, text in spelled.items():
        assert MASK in masked(f"-> {text} <-", forms_of([value])), how
    assert masked("mot secret-du-coffre fin", forms_of(["secret-du-coffre\n"])) == f"mot {MASK} fin"


def test_a_quiet_stream_lets_go_what_cannot_start_a_value_and_keeps_the_rest():
    """Le terminal se tait 30 ms au milieu d'une valeur (un lien lent) : ``settle`` ne rend que ce qui ne peut plus
    en commencer une ; la suite la masque entière."""
    stream = StreamMask([SECRET])
    assert stream.feed("$ cat .env\nmot=") == "$ cat .env\n"
    assert stream.settle() == "mot=" and not stream.holding
    assert stream.feed(SECRET[:6]) == "" and stream.settle() == "" and stream.holding
    out = stream.feed(SECRET[6:] + "\n$ ") + stream.settle() + stream.flush()
    assert SECRET not in out and out.startswith(MASK)
    block = StreamMask()
    first = block.feed("-----BEGIN OPENSSH PRIVATE KEY-----\n" + "QUJD" * 20000) + block.flush()
    later = block.feed("QUJDRA==\n-----END OPENSSH PRIVATE KEY-----\n$ ok\n") + block.flush()
    assert "QUJD" not in first + later and later.endswith("$ ok\n")


def test_masking_many_values_stays_fast():
    """Le coffre d'une personne et celui du propriétaire : des centaines de valeurs, une expression compilée."""
    values = [f"valeur-du-coffre-{i:04d}-xyz" for i in range(400)]
    text = ("ligne ordinaire de journal sans secret, " * 40 + "\n") * 160 + values[123]
    started = time.perf_counter()
    stream = StreamMask(values)
    out = "".join(stream.feed(text[i:i + 4096]) for i in range(0, len(text), 4096)) + stream.flush()
    assert values[123] not in out and time.perf_counter() - started < 5.0
