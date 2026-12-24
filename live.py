"""What Qwen is doing right now, taken from OpenCode's event stream and the model's state."""

import json
import os
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

BACKEND = "http://127.0.0.1:8080"
TAIL = 900
lock = threading.Lock()
sessions = {}
UNREAD = Path(__file__).resolve().parent.parent / "coding-state" / "unread.json"  # finished answers not yet opened


def unread():
    try:
        return set(json.loads(UNREAD.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def mark(session, fresh):
    known = unread()
    if (session in known) == fresh:
        return
    known = known | {session} if fresh else known - {session}
    UNREAD.parent.mkdir(parents=True, exist_ok=True)
    temporary = UNREAD.with_suffix(".tmp")
    temporary.write_text(json.dumps(sorted(known)), encoding="utf-8")
    os.replace(temporary, UNREAD)


def update(session, phase=None, name=None, detail=None, append=None):
    state = sessions.setdefault(session, {"phase": "", "name": "", "detail": "", "since": time.time(), "started": time.time()})
    if phase is not None and (phase != state["phase"] or (name or "") != state["name"]):
        state.update(phase=phase, name=name or "", detail="", since=time.time())
    if detail is not None:
        state["detail"] = str(detail)[-TAIL:]
    if append:
        state["detail"] = (state["detail"] + str(append))[-TAIL:]


def describe(data):
    """A tool's input in readable form."""
    if not isinstance(data, dict):
        return str(data)
    return "\n".join(f"{key}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}" for key, value in data.items())


def handle(event):
    kind, data = event.get("type", ""), event.get("data") or {}
    session = data.get("sessionID")
    if not session or not kind.startswith("session."):
        return
    kind = kind[len("session.") :]
    names = sessions.get(session, {}).get("tools", {})
    with lock:
        if kind == "execution.started":
            sessions.pop(session, None)
            update(session, "avvio")
        elif kind.startswith("execution."):
            sessions.pop(session, None)
            mark(session, True)
        elif kind == "step.started":
            update(session, "lettura")
        elif kind == "reasoning.started":
            update(session, "ragiona")
        elif kind == "reasoning.delta":
            update(session, "ragiona", append=data.get("delta"))
        elif kind == "text.started":
            update(session, "answer")
        elif kind == "text.delta":
            update(session, "answer", append=data.get("delta"))
        elif kind == "tool.input.started":
            sessions.setdefault(session, {"phase": "", "name": "", "detail": "", "since": time.time(), "started": time.time()}).setdefault(
                "tools", {}
            )[data.get("id")] = data.get("name", "")
            update(session, "prepara", data.get("name"))
        elif kind == "tool.input.delta":
            update(session, "prepara", names.get(data.get("id"), ""), append=data.get("delta"))
        elif kind == "tool.called":
            update(session, "esegue", names.get(data.get("id"), ""), detail=describe(data.get("input")))
        elif kind in ("tool.success", "tool.failed"):
            update(session, "tra-passi", names.get(data.get("id"), ""))
        elif kind == "compaction.started":
            update(session, "compatta")
        elif kind == "compaction.delta":
            update(session, "compatta", append=data.get("text"))


def listen(authorization):
    """Resta in ascolto sugli eventi; se OpenCode si riavvia, si ricollega."""
    while True:
        try:
            request = Request("http://127.0.0.1:4096/api/event", headers={"Authorization": authorization()})
            with urlopen(request, timeout=300) as stream:
                for line in stream:
                    if line.startswith(b"data:"):
                        handle(json.loads(line[5:]))
        except Exception:
            with lock:
                sessions.clear()
            time.sleep(3)


def slot():
    try:
        with urlopen(BACKEND + "/slots", timeout=3) as response:
            data = json.load(response)[0]
        return data if data.get("is_processing") else None
    except (OSError, ValueError, IndexError):
        return None


TITLES = {
    "avvio": "Avvio",
    "lettura": "The model is reading the conversation",
    "ragiona": "Sta ragionando",
    "answer": "Writing the answer",
    "prepara": "Sta scrivendo la chiamata",
    "esegue": "Sta eseguendo",
    "tra-passi": "Result received, moving to the next step",
    "compatta": "Sta riassumendo la conversazione (memoria piena)",
}


def view(session, others):
    """others: how many other Coding sessions are using the model right now."""
    with lock:
        state = dict(sessions.get(session) or {})
    phase = state.get("phase", "")
    title = TITLES.get(phase, "In lavorazione")
    if state.get("name") and phase in ("prepara", "esegue"):
        title += f": {state['name']}"
    note = ""
    if phase in ("", "avvio", "lettura", "tra-passi"):
        current = slot()
        if current and current.get("n_prompt_tokens_processed"):
            note = f"{current['n_prompt_tokens_processed']:,} token letti".replace(",", ".")
    if others:
        note = (note + " · " if note else "") + "the model is shared and another session is using it too: they take turns"
    now = time.time()
    return {
        "title": title,
        "detail": state.get("detail", "") if phase != "tra-passi" else "",
        "note": note,
        "seconds": int(now - state.get("since", now)),
        "total": int(now - state.get("started", now)),
    }
