"""Un faux ``codex app-server`` : même JSON-RPC sur l'entrée et la sortie, même ordre des événements.

Le scénario voyage dans les consignes du fil (``baseInstructions`` : l'environnement est construit par
l'adaptateur) : une ligne ``SCENARIO: {json}``. Clés :

- ``responses`` : les messages successifs du modèle ; chacun, une liste d'éléments : ``{"say": texte, "phase": …}``
  (un message de l'assistant) ou ``{"call": outil, "args": {…}, "ns": "mika"}`` (un appel), avec au besoin
  ``"lag": s`` (le modèle met s secondes à l'écrire). Le dernier message n'a pas d'appel : c'est la réponse.
  Dans un texte, ``{results}`` reçoit les résultats rendus (``outil=texte``, séparés par `` | ``), ``{report}`` ce
  que le faux a reçu (argv, environnement, paramètres du fil et du tour, résultats) ;
- ``raw`` : annoncer ce que le modèle écrit (``rawResponseItem/completed``) ; vrai par défaut ;
- ``limits`` : l'usage de l'abonnement annoncé au début du tour (``primary``, ``secondary``) ;
- ``fail`` : le tour échoue d'emblée (``{"message": …, "info": "usageLimitExceeded"}``) ;
- ``native`` : un outil de Codex s'ouvre au début du tour (``commandExecution``…) ;
- ``hang`` : le tour ne finit jamais (annulation) ;
- ``model`` : le modèle que le fil annonce.

Comme le vrai (0.125, mesuré le 2026-12-13) : chaque appel est annoncé dès qu'il est écrit, le premier est demandé
aussitôt (``item/tool/call``), les suivants seulement quand le précédent a sa réponse ; la fin du message se dit par
``thread/tokenUsage/updated``. Son PID est écrit dans ``$CODEX_HOME/pid`` ; un fichier ``deconnecte`` dans ce
dossier : aucun compte.
"""

import json
import os
import sys
import time

home = os.environ.get("CODEX_HOME", "")
if home:
    with open(os.path.join(home, "pid"), "w") as f:
        f.write(str(os.getpid()))

state = {"rpc": 1000, "thread": {}, "turn": {}, "init": {}, "results": [], "usage": [0, 0, 0], "call": 0}


class Interrupted(Exception):
    pass


def out(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def notify(method, **params):
    out({"method": method, "params": params})


def read():
    line = sys.stdin.readline()
    if not line:
        sys.exit(0)
    return json.loads(line)


def scenario():
    text = str(state["thread"].get("baseInstructions") or "")
    for line in text.splitlines():
        if line.startswith("SCENARIO: "):
            return json.loads(line[len("SCENARIO: "):])
    return {}


def ask(cid, tool, args, ns):
    """Une demande d'outil ; rend son identifiant, sans attendre."""
    state["rpc"] += 1
    rid = state["rpc"]
    notify("item/started", item={"type": "dynamicToolCall", "id": cid, "namespace": ns, "tool": tool,
                                 "arguments": args, "status": "inProgress"}, threadId="th-1", turnId="tu-1")
    out({"id": rid, "method": "item/tool/call",
         "params": {"threadId": "th-1", "turnId": "tu-1", "callId": cid, "namespace": ns, "tool": tool,
                    "arguments": args}})
    return rid


def wait_answer(rid, tool):
    while True:
        msg = read()
        if msg.get("id") == rid and "method" not in msg:
            result = msg.get("result") or {}
            text = "".join(i.get("text", "") for i in result.get("contentItems") or ())
            state["results"].append({"tool": tool, "text": text, "success": result.get("success")})
            return
        handle(msg)


def usage(n_in, n_cached, n_out):
    total = state["usage"]
    total[0] += n_in
    total[1] += n_cached
    total[2] += n_out
    notify("thread/tokenUsage/updated", threadId="th-1", turnId="tu-1", tokenUsage={
        "total": {"inputTokens": total[0], "cachedInputTokens": total[1], "outputTokens": total[2]},
        "last": {"inputTokens": n_in, "cachedInputTokens": n_cached, "outputTokens": n_out}})


def fill(text):
    results = " | ".join(f"{r['tool']}={r['text']}" if r["success"] else f"ERREUR:{r['tool']}={r['text']}"
                         for r in state["results"])
    report = json.dumps({"argv": sys.argv[1:], "env": dict(os.environ), "init": state["init"],
                         "thread": state["thread"], "turn": state["turn"], "results": state["results"]},
                        ensure_ascii=False)
    return text.replace("{results}", results).replace("{report}", report)


def play(sc):
    raw = sc.get("raw", True)
    if sc.get("limits"):
        notify("account/rateLimits/updated", rateLimits={"limitId": "codex", **sc["limits"]})
    if sc.get("native"):
        notify("item/started", item={"type": sc["native"], "id": "n1"}, threadId="th-1", turnId="tu-1")
    if sc.get("fail"):
        fail = sc["fail"]
        notify("turn/completed", threadId="th-1", turn={"id": "tu-1", "status": "failed", "error": {
            "message": fail.get("message", ""), "codexErrorInfo": fail.get("info")}})
        return
    if sc.get("hang"):
        while True:
            handle(read())
    for n, response in enumerate(sc.get("responses") or [[{"say": "ok"}]], start=1):
        first, later = None, []
        for item in response:
            time.sleep(float(item.get("lag", 0)))
            if "say" in item:
                text = fill(item["say"])
                if raw:
                    notify("rawResponseItem/completed", threadId="th-1", turnId="tu-1", item={
                        "type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]})
                notify("item/completed", threadId="th-1", turnId="tu-1", item={
                    "type": "agentMessage", "id": f"m{n}", "text": text, "phase": item.get("phase")})
            else:
                state["call"] += 1
                cid, ns = f"call_{state['call']}", item.get("ns", "mika")
                if raw:
                    notify("rawResponseItem/completed", threadId="th-1", turnId="tu-1", item={
                        "type": "function_call", "name": item["call"], "namespace": ns, "call_id": cid,
                        "arguments": json.dumps(item.get("args", {}))})
                if first is None:
                    first = (ask(cid, item["call"], item.get("args", {}), ns), item["call"])
                else:
                    later.append((cid, item["call"], item.get("args", {}), ns))
        usage(100 * n, 40, 10)
        if first is None:
            break
        wait_answer(*first)
        for cid, tool, args, ns in later:
            wait_answer(ask(cid, tool, args, ns), tool)
    notify("turn/completed", threadId="th-1", turn={"id": "tu-1", "status": "completed"})


def handle(msg):
    method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if method is None:
        return
    if method == "initialize":
        state["init"] = params
        out({"id": rid, "result": {"userAgent": "mika/0.125.0 (faux)", "codexHome": home}})
    elif method == "account/read":
        logged = not os.path.exists(os.path.join(home, "deconnecte"))
        account = {"type": "chatgpt", "email": "quelquun@exemple.fr", "planType": "plus"} if logged else None
        out({"id": rid, "result": {"account": account, "requiresOpenaiAuth": True}})
    elif method == "model/list":
        out({"id": rid, "result": {"data": [{"id": "gpt-5.5", "model": "gpt-5.5", "hidden": False},
                                            {"id": "cache", "model": "gpt-cache", "hidden": True}]}})
    elif method == "thread/start":
        state["thread"] = params
        out({"id": rid, "result": {"thread": {"id": "th-1"}, "model": scenario().get("model", "gpt-faux")}})
    elif method == "turn/start":
        state["turn"] = params
        out({"id": rid, "result": {"turn": {"id": "tu-1", "status": "inProgress"}}})
        try:
            play(scenario())
        except Interrupted:
            pass
    elif method == "turn/interrupt":
        out({"id": rid, "result": {}})
        notify("turn/completed", threadId="th-1", turn={"id": "tu-1", "status": "interrupted"})
        raise Interrupted
    elif rid is not None:
        out({"id": rid, "error": {"code": -32601, "message": "inconnu"}})


while True:
    handle(read())
