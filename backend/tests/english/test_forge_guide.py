"""Le mode d'emploi de la Forge en anglais : les exemples qu'elle recopie s'installent et marchent (ADR 0381)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from mika.adapters.forge.manifest import coherence, read_manifest, signatures
from mika.plugins.forge import guide, guide_en
from tests.english.french import french
from tests.unit.test_forge_console import FakeApi, needs_bwrap
from tests.unit.test_forge_screens import every_screen

EXAMPLES = (("EXAMPLE_MANIFEST", "EXAMPLE_CODE"), ("WATCH_MANIFEST", "WATCH_CODE"), ("SCREENS_MANIFEST", "SCREENS_CODE"))


def test_every_topic_is_in_english() -> None:
    left = {name: found for name in guide.TOPICS if (found := french(guide.topic(name)))}
    assert not left


@pytest.mark.parametrize(("manifest", "code"), EXAMPLES)
def test_every_example_is_the_english_one_and_is_valid(manifest: str, code: str) -> None:
    shown, program = getattr(guide, manifest), getattr(guide, code)
    assert (shown, program) == (getattr(guide_en, manifest), getattr(guide_en, code))
    read, problems = read_manifest(shown)
    code_problems, functions = signatures(program)
    assert problems == [] and code_problems == [] and coherence(read, functions) == []
    assert not french(shown) and not french(program)


def _app(code: str) -> dict[str, Any]:
    app: dict[str, Any] = {}
    exec(compile(code, "main.py", "exec"), app)  # noqa: S102 — l'exemple lui-même
    return app


def test_the_example_keeps_its_readings() -> None:
    read, _ = read_manifest(guide.EXAMPLE_MANIFEST)
    api, app = FakeApi({f["key"]: f["default"] for f in read["config_fields"]}), _app(guide.EXAMPLE_CODE)
    for i in range(15):
        assert app["action_readings_add"](api, {"city": "Paris", "temperature": float(i - 12), "note": ""})["ok"]
    view = json.loads(json.dumps(app["view_readings"](api, {"city": "Paris", "cold": False, "page": 2})))
    table = next(b for b in view["blocks"] if b.get("title") == "Readings in Paris")
    assert table["pagination"] == {"page": 2, "total": 15, "per_page": 10} and len(table["rows"]) == 5
    assert api.signals  # il gèle fort


def test_the_watch_example_watches_a_rate() -> None:
    class Web(FakeApi):
        fetched: list[str] = []

        def http_get(self, url: str, **_kw: Any) -> str:
            self.fetched.append(url)
            return json.dumps({"rates": {"2026-09-24": {"USD": 1.1, "GBP": 0.85}, "2026-09-25": {"USD": 1.131, "GBP": 0.86}}})

    read, _ = read_manifest(guide.WATCH_MANIFEST)
    api, app = Web({f["key"]: f["default"] for f in read["config_fields"]}), _app(guide.WATCH_CODE)
    assert app["tick"](api)["change"] == 2.82 and len(api.signals) == 1
    app["tick"](api)
    assert len(api.signals) == 1 and "EUR/USD" in app["context"](api)
    assert app["tool_now"](api, {"currency": "gbp"})["currency"] == "GBP"


@needs_bwrap
def test_the_screens_example_installs_and_every_action_works(tmp_path) -> None:
    shown, done = every_screen(tmp_path, guide.SCREENS_MANIFEST, guide.SCREENS_CODE, "list", {
        ("list", "add"): {"name": "Milk"}, ("list", "tick"): {"id": 1, "on": True},
        ("list", "clear"): {"confirmer": True}}, {"item": {"id": "1"}})
    assert all(o.ok and o.tone == "ok" for o in done.values()), done
    assert all(s.ok for s in shown.values()), {k: s.error for k, s in shown.items()}
