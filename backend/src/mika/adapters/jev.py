"""Question binaire à l'instance JEV locale, sans génération de texte."""

import asyncio
import http.client
import json


def _score(body: bytes) -> float:
    try:
        result = json.loads(body)
        answer = result["answers"]["decision"]
        value = answer["noul"]
        if result["model"] != "jevos-v5" or answer["type"] != "noul":
            raise ValueError("Réponse JEV incompatible")
        if type(value) not in (float, int) or not 0 <= value <= 1:
            raise ValueError("Score JEV invalide")
        return float(value)
    except (KeyError, TypeError, RecursionError) as exc:
        raise ValueError("Réponse JEV illisible") from exc


def _query(state: str, question: str) -> float:
    if not (0 < len(state) <= 512 and 0 < len(question) <= 256):
        raise ValueError("Question JEV hors limites")
    body = json.dumps(
        {
            "model": "jev-latest",
            "state": state,
            "questions": {"decision": {"type": "noul", "instructions": question}},
        }
    )
    connection = http.client.HTTPConnection("127.0.0.1", 8017, timeout=0.08)
    try:
        connection.request("POST", "/v1/systemone", body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("JEV indisponible")
        data = response.read(8193)
        if len(data) > 8192:
            raise ValueError("Réponse JEV trop longue")
        return _score(data)
    except http.client.HTTPException as exc:
        raise ValueError("Réponse HTTP invalide") from exc
    finally:
        connection.close()


async def judge(state: str, question: str) -> float:
    return await asyncio.to_thread(_query, state, question)
