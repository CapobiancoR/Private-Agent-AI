"""Chat answers as background jobs.

The answer continues even if the phone disconnects: every event (text chunks included) is saved in
`chat-state/<turn>.jsonl`, and the client resumes by asking for the events from a given number onwards.
Files are kept for 7 days.
"""

import json
import re
import threading
import time
from pathlib import Path

DIR = Path(__file__).resolve().parent / "chat-state"
TURN = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
KEEP_SECONDS = 7 * 86400
HEARTBEAT = 15
INTERRUPTED = {"type": "error", "message": "Answer interrupted: the server on the PC was restarted."}


class Canceled(Exception):
    pass


class Job:
    def __init__(self, turn, conversation):
        self.turn, self.conversation = turn, conversation
        self.events, self.finished, self.canceled = [], False, False
        self.changed = threading.Condition()


_jobs = {}
_lock = threading.Lock()


def path(turn):
    if not TURN.match(turn or ""):
        raise ValueError("Invalid turn identifier.")
    return DIR / f"{turn}.jsonl"


def cleanup():
    for file in DIR.glob("*.jsonl"):
        try:
            if time.time() - file.stat().st_mtime > KEEP_SECONDS:
                file.unlink()
        except OSError:
            pass


def start(turn, conversation, run, on_finish=None):
    """Starts run(emit) in a thread. The same turn is never generated twice."""
    file = path(turn)
    with _lock:
        if turn in _jobs or file.exists():
            return
        DIR.mkdir(exist_ok=True)
        cleanup()
        job = _jobs[turn] = Job(turn, conversation)
        file.write_text(json.dumps({"conversation": conversation}) + "\n", encoding="utf-8")

    def add(event):
        with job.changed:
            job.events.append(event)
            try:
                with file.open("a", encoding="utf-8") as out:
                    out.write(json.dumps(event, ensure_ascii=False) + "\n")
            except OSError as exc:
                print("chat-state:", str(exc)[:200], flush=True)
            job.changed.notify_all()

    def emit(event):
        if job.canceled:
            raise Canceled()
        add(event)

    def work():
        try:
            run(emit)
        except Canceled:
            pass
        except Exception as exc:
            add({"type": "error", "message": str(exc)[:700]})
        if job.canceled:
            add({"type": "canceled"})
        with job.changed:
            job.finished = True
            job.changed.notify_all()
        with _lock:
            _jobs.pop(turn, None)
        if on_finish and not job.canceled:
            try:
                on_finish(bool(job.events) and job.events[-1].get("type") == "done")
            except Exception as exc:
                print("notifica:", str(exc)[:200], flush=True)

    threading.Thread(target=work, daemon=True).start()


def _saved(file):
    events = []
    for line in file.read_text(encoding="utf-8").splitlines()[1:]:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            break
    if not events or events[-1].get("type") not in ("done", "error", "canceled"):
        events.append(INTERRUPTED)
    return events


def exists(turn):
    return turn in _jobs or path(turn).exists()


def follow(turn, after, send, heartbeat=lambda: None):
    """Sends the events from number `after` onwards and keeps listening until the answer ends."""
    file = path(turn)
    after = max(0, int(after))
    job = _jobs.get(turn)
    if job is None:
        for event in _saved(file)[after:]:
            send(event)
        return
    while True:
        with job.changed:
            if len(job.events) <= after and not job.finished:
                job.changed.wait(HEARTBEAT)
            pending, finished = job.events[after:], job.finished
        for event in pending:
            send(event)
        after += len(pending)
        if finished and after >= len(job.events):
            return
        if not pending:
            heartbeat()


def cancel(turn):
    job = _jobs.get(turn) if TURN.match(turn or "") else None
    if job:
        job.canceled = True
    return bool(job)


def forget(conversation):
    """Conversazione cancellata: ferma le risposte in corso e toglie i file."""
    for job in list(_jobs.values()):
        if job.conversation == conversation:
            job.canceled = True
    for file in DIR.glob("*.jsonl"):
        try:
            with file.open(encoding="utf-8") as source:
                header = json.loads(source.readline() or "{}")
            if header.get("conversation") == conversation:
                file.unlink()
        except (OSError, json.JSONDecodeError):
            pass
