"""Le mode d'emploi de la Forge en anglais (ADR 0381) : les mêmes textes que ``guide.py``, qui choisit entre les deux.

Les exemples sont valides ici aussi (un test les installe, les fait tourner et décode leurs écrans). Les sujets de
``forge_help`` et les mots du manifeste (``lit``) gardent leur nom : ce sont des codes."""

from __future__ import annotations

MANIFESTO = """\
An app = a manifest (manifest.yaml) + code (main.py), written together by forge_write.

An app says nothing by itself: what it stores stays in its database. If someone has to learn it (a temperature
morning and evening, new articles, an alert), it signals it (api.signal) and “signals” says what to do with it —
whom to tell, one by one or grouped together (forge_help veille: three recipes).

The manifest (YAML):
- title (required), description;
- schedule: manual (the default), interval:30m, cron:0 8 * * *… — the rhythm of tick(api); timeout: the time tick
  and on_event have, in seconds (1 to 120; without it: the Forge’s default limit, 5 s unless set otherwise);
- services: other scheduled tasks, each with its own rhythm — [{name, schedule, description, timeout}] →
  service_<name>(api); each is followed separately (its last run, its failures: one that breaks doesn’t stop
  the others) and has its own time limit (1 to 120 s);
- context: true if context(api) returns a line to show you in conversation (quoted, never an instruction);
- events: what you want to receive in on_event(api, event) (“rss.noticed”, “body.*”, and what another of your apps
  emits: “forge.<app>.*”, with its data in event["data"]);
- tools: [{name, description, args, timeout, lit}] → tool_<name>(api, args): each one becomes a tool of yours,
  “<app>_<name>” (and “<app>_pages” reads your pages), for whoever the access lines of its project allow; “lit: true”
  (lit: it reads) if all it does is read (nothing changes elsewhere), otherwise it acts; its arguments are declared
  like the fields of an action (see forge_help outils);
- config: your typed settings (see forge_help reglages);
- views: your views for the console (the operator only), with their parameters and their actions (forge_help vues);
- interface: your screens for the people you serve, in their client (forge_help interface);
- allowed_domains: optional, a mere indication (your network is open: forge_help reseau);
- signals: what you do with its signals — {queue: 20, per_call: 1, quota: 12, instructions: "…"}: each
  api.signal goes into the app’s queue (queue: its size, from 1 to 100; once full, the oldest leaves); you read it in
  batches of per_call signals (1 to 20: one by one for alerts, by 10 for articles), quota times a day at
  most (1 to 96), and instructions tells you what to do with them (whom to tell, what matters). Without it: these
  defaults.

The code (main.py, standard library only; the network goes through api):
- tick(api), service_<name>(api), context(api), on_event(api, event), tool_<name>(api, args);
- view_<view>(api, params) for each declared view, action_<view>_<action>(api, data) for each action;
- api.query(sql, params) / api.execute(sql, params): an SQL database of your own (see forge_help base);
- api.kv_get(key, default) / api.kv_set / api.kv_delete / api.kv_keys(prefix): simple storage, in your database
  (16 KB per value, 1,000 keys);
- api.config(key, default): a setting (the operator’s, otherwise the manifest’s default);
- api.log(…) or print(…): your log; api.signal(summary, relevance, emotion): getting your attention
  (into its queue, which you will read); api.emit(type, data);
- api.http_get(url): the text of a page; api.http(url, method, headers, json, form, body…): any request,
  with its status and its headers (see forge_help reseau);
- api.password(key), api.totp(key), api.credentials(key), api.login(key): a password from the vault, without ever
  seeing it (see forge_help coffre).

Only the declared functions are called. A refused write changes nothing and says why, field by
field (views[0].actions[1].fields[2] (“city”): …). Try every function with forge_test: it is a real
run — what it stores in your database stays there (remove what you made up for the test: forge_db_execute), what
it signals goes into its queue (only on_event receives an invented event, whose signals don’t go out).

To change an app: forge_read (its numbered lines), forge_search (a text in your apps), then forge_edit
(replace exact fragments) — forge_write rewrites everything, it is for creating.
"""

VIEWS = """\
A view is a page of the console that the operator opens from your app’s page (the “Vues” tab).

Declaration (8 views at most):
  views:
    - key: readings           # lowercase letters, digits, _ (24 at most)
      label: Readings
      description: …
      order: 10               # the order of the view tabs
      params:                 # 10 at most
        - {key: city, label: City, kind: search}                        # a text
        - {key: period, label: Period, kind: select, choices: [day, week], default: day}
        - {key: n, label: How many, kind: int, default: 10}
        - {key: cold, label: Below zero, kind: bool}
      actions: [...]          # see forge_help actions

The code: def view_readings(api, params): … return {"version": 2, "blocks": [...]}
- params contains every declared parameter, already checked (a text, an integer or None, true/false, a known choice),
  plus “page” and the “page_<name>” present in the request (integers ≥ 1, for pagination);
  the names page, page_<name>, taille, onglet, vue, fait, avant,
  q_global and flash are reserved. Declared parameters become native filter fields
  (search, list, number, yes/no), above the view. Submitting them sends the tables back to the first page.
- The view returns a JSON envelope (see forge_help blocs). An invalid envelope is replaced by a note that
  names the faulty path; a view of more than 3 s or more than 256 KB is not shown. None of that
  counts against your app (the circuit breaker only looks at tick, on_event and the services).
- A link to another of your views: {"kind": "link", "text": "Lyon", "view": "readings",
  "params": {"city": "Lyon"}} (only the declared parameters of that view go through, along with “page” and “page_<name>”).
- An action form in place: {"type": "form", "action": "add", "initial": {"city": "Lyon"}}.
- An old view(api) without declared views becomes the view “principale”.
forge_test view_readings {"city": "Lyon"} renders the view and tells you whether the envelope is valid.
"""

ACTIONS = """\
An action is a form the operator fills in inside one of your views; it runs in your code.

Declaration (in a view, 10 at most):
  actions:
    - key: add
      label: Add a reading
      description: …
      confirm: Are you sure?    # optional: a box to tick before sending
      danger: false             # true: the button is marked as dangerous
      fields:                   # 30 at most
        - {key: city, type: text, label: City, required: true, max_length: 60}
        - {key: temperature, type: number, label: Temperature, min: -60, max: 60}
        - {key: day, type: select, choices: [monday, tuesday]}
        - {key: urgent, type: bool}
        - {key: contact, type: email}
Types: text, textarea, int, number, bool, select, email, url, lines (a list of texts). The keys app, vue,
action, csrf and confirmer are reserved. A tool’s arguments are declared the same way (forge_help outils).

The code: def action_<view>_<action>(api, data): … return {"ok": True, "message": "Reading added."}
- data contains every field, already checked (required, bounds, choice, length, shape of an email or of an
  address); an optional number left empty is None.
- Always return {"ok": true|false, "message": text}: the message (500 characters at most) is shown to
  the operator. What the action emits or signals is recorded as coming from the operator; a failure is
  not counted against your app.
In your view: {"type": "form", "action": "add", "initial": {"city": "Paris"}}.
forge_test action_readings_add {"city": "Paris", "temperature": 12} checks its data the way the console does and
that it returns {ok, message} — the reading stays in your database: remove it afterwards if it was made up.
"""

SETTINGS = """\
Your settings are what an operator can adjust for your app, in the console (the “Réglages” tab),
even when it is broken. You read them with api.config(key, default).

  config:                     # 30 at most
    - {key: city, type: str, label: City, group: Place, default: Paris, description: …}
    - {key: summary, type: text, label: Long text}
    - {key: n, type: int, min: 1, max: 20, default: 5}
    - {key: threshold, type: float, min: 0, max: 1, default: 0.5}
    - {key: active, type: bool, default: true}
    - {key: unit, type: select, choices: [celsius, fahrenheit], default: celsius}
    - {key: cities, type: lines, default: [Paris, Lyon]}      # a list of texts
    - {key: api_key, type: secret, label: API key}            # never a default
Types: str, text, int, float, bool, secret, select, lines. A secret is sealed at rest and never
shown (the console only says whether it is set); you, for your part, read it in clear.
The old flat form (config: {threshold: 3, active: false}) is still understood.
"""

BLOCKS = """\
The envelope of a view: {"version": 2, "blocks": [ … ]} — closed objects (an unknown field makes the view
invalid), 200 blocks at most, 8 levels, 200 rows, 30 columns, 10,000 characters per text,
300,000 in total, finite numbers.

Blocks ("type"):
- note {text, tone?, title?} — tone: info, ok, warn, danger, muted;
- prose {text, title?, clamp?, reading?} (reading: long reading with clickable links); code {text, title?};
- For several tables paginated by the app: give each one its own param (page_readings, page_alerts),
  read params.get("page_readings", 1), bound the page, then return that name in pagination.param.
  Without explicit pagination, the console splits every table up by itself, those of the charts included.
- fields {items: [{label, value, hint?}], title?, columns? (1 to 3)};
- table {columns, rows, title?, caption?, empty?, pagination?, layout?, link_label?} — columns: ["name", …] or
  [{key, label, align? ("", "num", "fit"), hint?, detail?, role?}]; detail: true puts the column
  in the row’s extra information, which unfolds, without losing its value.
  layout ("cards", "list" or "feed") shows the table as cards, as a list or as a feed (the operator can switch back
  to a table); role ("title", "badge", "body") places the column there: the card’s title, badge or body;
  link_label names the link of a row that has an href (by default “Ouvrir la fiche”).
  Keep the columns that matter for daily reading. A row: a list of cells, or
  {cells, tone?, href?, detail?: [blocks]}; pagination: {page, total, per_page, param?} (the console adds
  “page” to the parameters of your view);
- stats {items: [{label, value, sub?, tone?, href?, trend?: a chart block}], title?};
- timeline {items: [{at, title, text?, meta?, tone?, href?}], title?, empty?};
- chart {series: [{label, points: [[instant, value], …], slot? (0 to 4)}], kind? (line, bars, spark),
  title?, unit? ("", "%", "$"), y? [low, high], zero?, since?, until?, empty?, table?} — at most
  4 series, 2,000 points, a single scale; with unit "%", a value is a share: 0.012 is shown as
  “1%” (pass -0.0017 for -0.17%, never -0.17);
- grid {items: [blocks], columns?}; section {title, items, description?}; disclosure {title, items, open?};
- workspace {sidebar: [blocks], items: [blocks]}: side navigation, content; stacked on mobile.
- toolbar {items: [blocks], title?}: actions side by side.
- form {action, initial?, title?, compact?, presentation? (form or button)} — a declared action of the same view.
  presentation: button opens the form on click; with no field, it shows the button directly.

Cells: a text, a number, true/false, null, or an object {"kind": …}:
- text / mono / num / muted {text, tone?, hint?, clamp?, secondary?, emphasis?}; badge {text, tone?};
- meter {ratio (0 to 1), text?, tone?}; emotion {key (one of the 30 emotions), text?, weight?};
- when {at, relative?}; link {text, view, params?} (another of your views) or {text, url} (http(s)).
An instant (at, the points of a curve) is in microseconds since 1970: int(time.time() * 1_000_000).
"""

EXAMPLE_HEAD = """\
A complete, valid example: a view with parameters, a paginated table, a curve, links to
the same view, and two actions with fields (one of them dangerous, confirmed).
"""

EXAMPLE_MANIFEST = """\
title: Weather notebook
description: Temperature readings by city, noted by the operator, with their curve.
schedule: manual
config:
  - {key: city, type: str, label: Default city, group: Place, default: Paris}
  - {key: per_page, type: int, label: Readings per page, min: 5, max: 50, default: 10}
  - {key: unit, type: select, label: Unit, choices: [celsius, fahrenheit], default: celsius}
views:
  - key: readings
    label: Readings
    description: The readings of a city, page by page, and their curve.
    params:
      - {key: city, label: City, kind: search}
      - {key: cold, label: Only below zero, kind: bool}
    actions:
      - key: add
        label: Add a reading
        fields:
          - {key: city, type: text, label: City, required: true, max_length: 60}
          - {key: temperature, type: number, label: Temperature (°C), required: true, min: -60, max: 60}
          - {key: note, type: text, label: Remark, max_length: 80}
      - key: clear
        label: Erase this city
        danger: true
        confirm: Erase every reading of this city?
        fields:
          - {key: city, type: text, label: City, required: true}
"""

EXAMPLE_CODE = '''\
import time


def _readings(api, city):
    return api.kv_get("readings:" + city.lower(), [])


def _degrees(api, celsius):
    if api.config("unit", "celsius") == "fahrenheit":
        return round(celsius * 9 / 5 + 32, 1), "°F"
    return round(celsius, 1), "°C"


def view_readings(api, params):
    city = (params.get("city") or api.config("city", "Paris")).strip()
    per_page = api.config("per_page", 10)
    every = sorted(_readings(api, city), key=lambda r: r["at"], reverse=True)
    if params.get("cold"):
        every = [r for r in every if r["temperature"] < 0]
    total = len(every)
    last_page = max(1, (total + per_page - 1) // per_page)
    page = min(max(1, params.get("page", 1)), last_page)
    shown = every[(page - 1) * per_page:page * per_page]
    rows = []
    for r in shown:
        value, unit = _degrees(api, r["temperature"])
        rows.append([{"kind": "when", "at": r["at"]}, {"kind": "num", "text": f"{value} {unit}"},
                     r.get("note") or ""])
    points = [[r["at"], _degrees(api, r["temperature"])[0]] for r in reversed(every[:200])]
    latest = _degrees(api, every[0]["temperature"]) if every else None
    cities = sorted(api.kv_get("cities", []))
    return {"version": 2, "blocks": [
        {"type": "stats", "items": [
            {"label": "Readings", "value": total},
            {"label": "The latest", "value": f"{latest[0]} {latest[1]}" if latest else "—"},
        ]},
        {"type": "chart", "kind": "line", "title": f"Temperature in {city}",
         "series": [{"label": city, "points": points}], "empty": "no reading yet"},
        {"type": "table", "title": f"Readings in {city}",
         "columns": ["when", {"key": "t", "label": "temperature", "align": "num"}, "remark"],
         "rows": rows, "empty": "no reading", "pagination": {"page": page, "total": total, "per_page": per_page}},
        {"type": "table", "title": "The cities", "columns": ["city"],
         "rows": [[{"kind": "link", "text": c, "view": "readings", "params": {"city": c}}] for c in cities],
         "empty": "no city"},
        {"type": "form", "action": "add", "initial": {"city": city}},
        {"type": "disclosure", "title": "Erase", "items": [
            {"type": "form", "action": "clear", "initial": {"city": city}}]},
    ]}


def action_readings_add(api, data):
    city = data["city"].strip()
    readings = _readings(api, city)
    readings.append({"temperature": float(data["temperature"]), "note": data.get("note") or "",
                     "at": int(time.time() * 1_000_000)})
    api.kv_set("readings:" + city.lower(), readings[-60:])
    cities = api.kv_get("cities", [])
    if city not in cities:
        api.kv_set("cities", (cities + [city])[-50:])
    if data["temperature"] <= -10:
        api.signal("it is freezing hard in " + city, pertinence=0.4, emotion="surprised")
    return {"ok": True, "message": "Reading added for " + city + "."}


def action_readings_clear(api, data):
    city = data["city"].strip()
    n = len(_readings(api, city))
    api.kv_delete("readings:" + city.lower())
    api.kv_set("cities", [c for c in api.kv_get("cities", []) if c != city])
    return {"ok": True, "message": str(n) + " readings erased in " + city + "."}
'''

WATCH_MANIFEST = """\
title: Exchange rate watch
description: The rate of the euro (ECB rates), read every weekday evening; a large move lets me know.
schedule: "cron:0 17 * * 1-5"
timeout: 20
context: true
config:
  - {key: currency, type: str, label: Currency, default: USD}
  - {key: threshold, type: float, label: Move worth a signal (%), min: 0.1, max: 20, default: 1.0}
tools:
  - name: now
    description: Read a rate right now
    args:
      - {key: currency, type: text, label: Currency, description: "another one than in the settings (GBP, CHF, JPY…)"}
views:
  - key: rates
    label: Rates
"""

WATCH_CODE = '''\
import json
import time

# the ECB reference rates, published around 4 pm every working day: an open API, with no key
URL = "https://api.frankfurter.dev/v1/{start}..?from=EUR&to={currency}"


def _rates(api, currency=None):
    currency = (currency or api.config("currency", "USD")).upper()
    start = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 10 * 86400))  # enough for two working days
    days = json.loads(api.http_get(URL.format(start=start, currency=currency)))["rates"]
    before, latest = [float(days[d][currency]) for d in sorted(days)[-2:]]
    return currency, latest, before


def tick(api):
    currency, rate, before = _rates(api)
    change = round((rate - before) / before * 100, 2)
    readings = api.kv_get("readings", [])
    readings.append({"at": int(time.time() * 1_000_000), "rate": rate, "change": change})
    api.kv_set("readings", readings[-150:])
    day = time.strftime("%Y-%m-%d")
    if abs(change) >= api.config("threshold", 1.0) and api.kv_get("signalled", "") != day:
        api.kv_set("signalled", day)
        api.signal("EUR/" + currency + ": " + str(change) + "%", pertinence=0.7,
                   emotion="surprised" if change > 0 else "anxious")
    return {"currency": currency, "rate": rate, "change": change}


def context(api):
    readings = api.kv_get("readings", [])
    if not readings:
        return ""
    latest = readings[-1]
    return "EUR/" + api.config("currency", "USD") + ": " + str(latest["rate"]) + " (" + str(latest["change"]) + "%)"


def tool_now(api, args):
    if args.get("currency"):  # another currency, just to tell it: nothing is kept
        currency, rate, before = _rates(api, args["currency"])
        return {"currency": currency, "rate": rate, "change": round((rate - before) / before * 100, 2)}
    return tick(api)


def view_rates(api, params):
    readings = api.kv_get("readings", [])
    latest = readings[-1] if readings else None
    return {"version": 2, "blocks": [
        {"type": "stats", "items": [
            {"label": "Latest", "value": latest["rate"] if latest else "-"},
            {"label": "Change", "value": str(latest["change"]) + "%" if latest else "-"},
        ]},
        {"type": "chart", "kind": "line", "title": "EUR/" + api.config("currency", "USD"),
         "series": [{"label": "rate", "points": [[r["at"], r["rate"]] for r in readings]}],
         "empty": "no reading yet"},
    ]}
'''

SCREENS_MANIFEST = """\
title: Shared list
description: A shopping list, ticked off by several people.
interface:
  icon: cart
  color: green
  screens:
    - key: list
      label: List
      icon: list-check
      actions:
        - key: add
          label: Add an item
          icon: plus
          submit: Add
          fields:
            - {key: name, type: text, label: Item, required: true, max_length: 60}
        - key: tick
          label: Tick
          fields:
            - {key: id, type: int, required: true}
            - {key: "on", type: bool}
        - {key: clear, label: Remove what is taken, icon: trash, danger: true, confirm: "Remove what is ticked?"}
    - key: item
      label: Item
      parent: list
      params:
        - {key: id, label: Item, kind: int}
"""

SCREENS_CODE = '''\
import time


def _items(api):
    return api.kv_get("items", [])


def screen_list(api, params):
    items = _items(api)
    taken = [a for a in items if a["taken"]]
    return {"ui": 1, "subtitle": str(len(items) - len(taken)) + " to get",
            "actions": [{"label": "Add", "icon": "plus", "style": "primary", "action": "add", "form": True}],
            "blocks": [
                {"type": "hero", "icon": "cart", "title": "Hello " + api.user["name"],
                 "text": "What is left to get.",
                 "progress": {"value": len(taken), "max": max(1, len(items)), "label": "taken"}},
                {"type": "form", "action": "add", "layout": "inline"},
                {"type": "list", "empty": "The list is empty.", "items": [
                    {"title": a["name"], "subtitle": "added by " + a["who"],
                     "check": {"action": "tick", "args": {"id": a["id"]}, "on": a["taken"]},
                     "href": {"screen": "item", "params": {"id": a["id"]}}} for a in items]},
                {"type": "buttons", "items": [
                    {"label": "Remove what is taken", "icon": "trash", "style": "plain", "action": "clear",
                     "form": True}]},
            ]}


def screen_item(api, params):
    a = next((a for a in _items(api) if a["id"] == params.get("id")), None)
    if a is None:
        return {"ui": 1, "title": "Item", "blocks": [
            {"type": "empty", "icon": "search", "title": "This item is no longer in the list"}]}
    return {"ui": 1, "title": a["name"], "blocks": [{"type": "facts", "items": [
        {"label": "Added by", "value": a["who"]},
        {"label": "On", "value": {"kind": "when", "at": a["at"]}},
        {"label": "State", "value": {"kind": "badge", "text": "taken" if a["taken"] else "to get",
                                     "tone": "ok" if a["taken"] else "muted"}}]}]}


def action_list_add(api, data):
    items = _items(api)
    n = max([a["id"] for a in items] + [0]) + 1
    items.append({"id": n, "name": data["name"], "taken": False, "who": api.user["name"],
                  "at": int(time.time() * 1000)})
    api.kv_set("items", items[-200:])
    return {"ok": True, "message": data["name"] + " added."}


def action_list_tick(api, data):
    items = _items(api)
    for a in items:
        if a["id"] == data["id"]:
            a["taken"] = bool(data["on"])
    api.kv_set("items", items)
    return {"ok": True, "message": ""}


def action_list_clear(api, data):
    items = _items(api)
    api.kv_set("items", [a for a in items if not a["taken"]])
    return {"ok": True, "message": "What was taken is off the list.", "go": {"screen": "list"}}
'''

VAULT_CODE = '''\
def tick(api):
    try:
        r = api.http("https://espace-client.edf.fr/api/connexion", method="POST",
                     form={"identifiant": api.login("edf"), "mot_de_passe": api.password("edf")})
    except RuntimeError as exc:  # not accepted yet, not one of the entry’s sites…
        api.log("vault:", exc)
        return None
    if not r["ok"]:
        api.log("sign-in:", r["status"])
        return None
    reading = api.http("https://espace-client.edf.fr/api/releves",
                       headers={"Cookie": r["headers"].get("set-cookie", "")})
    return reading["status"]
'''
