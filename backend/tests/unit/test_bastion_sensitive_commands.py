"""Les commandes sensibles du bastion (ADR 0333, ``contracts/bastion.py::sensitive``) : la liste par défaut, ce qu'une
machine en retire, ce qu'elle y ajoute (une commande, un chemin).

C'est un filet, pas une garantie : il lit la commande comme un shell la découpe — les enveloppes (``sudo``, ``env``,
``timeout``…), les suites (``;``, ``&&``, ``|``), les sous-commandes (``$(…)``, les accents graves), ``sh -c``,
``find -exec`` — et ne crie pas au loup pour un mot qui n'est qu'un argument.
"""

from __future__ import annotations

import pytest

from mika.contracts.bastion import DEFAULT_SENSITIVE, SENSITIVE_KEYS, sensitive


@pytest.mark.parametrize(("command", "rules"), [
    ("rm -rf /var/www", ("rm-rf",)),
    ("sudo rm -fr /srv/x", ("rm-rf",)),
    ("rm -r -f build", ("rm-rf",)),
    ("rm --recursive --force build", ("rm-rf",)),
    ("/bin/rm -Rf build", ("rm-rf",)),
    ("mkfs.ext4 /dev/sdb1", ("mkfs",)),
    ("wipefs -a /dev/sdb", ("mkfs",)),
    ("dd if=image.iso of=/dev/sda bs=4M", ("dd",)),
    ("cat image > /dev/nvme0n1", ("dd",)),
    ("shutdown -h now", ("shutdown",)),
    ("shutdown -r now", ("shutdown", "reboot")),
    ("systemctl reboot", ("reboot",)),
    ("reboot", ("reboot",)),
    ("init 0", ("shutdown",)),
    ("systemctl poweroff", ("poweroff",)),
    ("poweroff", ("poweroff",)),
    ("iptables -F", ("iptables-flush",)),
    ("ip6tables --flush INPUT", ("iptables-flush",)),
    ("nft flush ruleset", ("nft-flush",)),
    ("mysql -e 'DROP DATABASE prod'", ("drop-database",)),
    ("psql -c \"drop schema public cascade\"", ("drop-database",)),
    ("dropdb prod", ("drop-database",)),
    ("git push --force origin main", ("git-push-force",)),
    ("git push -f", ("git-push-force",)),
    ("git push origin +main", ("git-push-force",)),
    ("git push --force-with-lease", ("git-push-force",)),
])
def test_the_default_list_is_recognised(command, rules):
    assert sensitive(command) == rules


@pytest.mark.parametrize("command", [
    "sudo -u root env A=1 timeout 5 reboot",
    "nohup nice -n 10 reboot",
    "echo ok; reboot",
    "apt update && reboot",
    "false || reboot",
    "echo $(reboot)",
    "echo `reboot`",
    "bash -c 'reboot'",
    "su -c reboot root",
    "sh -c \"echo ok && reboot\"",
    "echo ok\nreboot",
    "PATH=/x reboot",
])
def test_a_command_hidden_under_wrappers_or_in_a_chain_is_found(command):
    assert sensitive(command) == ("reboot",)


def test_find_exec_and_xargs_are_read():
    assert sensitive("find /tmp -name '*.log' -exec rm -rf {} \\;") == ("rm-rf",)
    assert sensitive("ls | xargs rm -rf") == ("rm-rf",)


@pytest.mark.parametrize("command", [
    "rm fichier.txt", "rm -r dossier", "ls -la /", "echo reboot", "cat /etc/shutdown.conf", "grep -F iptables log",
    "dd if=/dev/zero of=/dev/null count=1", "git push origin main", "git log --force", "systemctl status nginx",
    "docker run --rm alpine", "echo 'DROPPED DATABASES'", "man reboot", "",
])
def test_an_ordinary_command_is_not_sensitive(command):
    assert sensitive(command) == ()


def test_unbalanced_quotes_are_read_word_by_word_on_the_careful_side():
    assert sensitive("echo 'pas fermé ; reboot") == ("reboot",)
    assert sensitive("rm -rf 'pas fermé") == ("rm-rf",)


def test_a_machine_removes_a_default_or_adds_its_own():
    assert sensitive("reboot", removed=["reboot"]) == ()
    assert sensitive("rm -rf build && reboot", removed=["reboot"]) == ("rm-rf",)
    added = ["/srv/photos", "podman system reset", "git push --force"]
    assert sensitive("rm /srv/photos/2026/a.jpg", added=added) == ("/srv/photos",)
    assert sensitive("ls /srv/photos2", added=added) == ()
    assert sensitive("tar czf - /srv/photos | ssh b 'cat > x'", added=added) == ("/srv/photos",)
    assert sensitive("sudo podman system reset --force", added=added) == ("podman system reset",)
    assert sensitive("git push origin main --force", added=added) == ("git-push-force", "git push --force")
    assert sensitive("echo podman system", added=added) == ()


def test_a_vault_reference_changes_nothing():
    assert sensitive("echo ⟦coffre:nas-root⟧ | sudo -S reboot") == ("reboot",)
    assert sensitive("mysql -p⟦coffre:db⟧ -e 'select 1'") == ()


def test_the_default_list_has_a_key_a_label_and_a_reason_for_each():
    assert len(SENSITIVE_KEYS) == len(set(SENSITIVE_KEYS)) == len(DEFAULT_SENSITIVE) == 10
    assert all(d.label and d.why for d in DEFAULT_SENSITIVE)


@pytest.mark.parametrize(("command", "stdin", "rules"), [
    ("sh", "reboot", ("reboot",)),
    ("sudo -i", "rm -rf /srv", ("rm-rf",)),
    ("ssh nas", "poweroff", ("poweroff",)),
    ("bash -lc 'rm -rf /srv/data'", "", ("rm-rf",)),
    ("sh -ec reboot", "", ("reboot",)),
    ("su -lc reboot", "", ("reboot",)),
    ("systemctl --force reboot", "", ("reboot",)),
    ("systemctl -H hote poweroff", "", ("poweroff",)),
    ("telinit -t 5 6", "", ("reboot",)),
    ("busybox reboot", "", ("reboot",)),
    ("ssh -p 2222 nas 'rm -rf /var/www'", "", ("rm-rf",)),
    ("eval reboot", "", ("reboot",)),
    ("echo b > /proc/sysrq-trigger", "", ("reboot",)),
])
def test_the_obvious_detours_are_caught(command, stdin, rules):
    """Ce qu'on attend d'un filet (relecture F, I1) : son entrée standard quand elle y lit du code, un ``-c`` pris dans
    un paquet d'options, les options avant le verbe, les enveloppes de plus, ce qu'elle lance plus loin."""
    assert sensitive(command, stdin=stdin) == rules


def test_an_input_that_is_only_data_is_not_judged():
    assert sensitive("cat", stdin="reboot") == () and sensitive("sudo -S id", stdin="rm -rf /") == ()
    assert sensitive("ssh nas uptime") == () and sensitive("systemctl status reboot.target") == ()
