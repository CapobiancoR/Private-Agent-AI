"""Coding section: sits between the app and the local OpenCode server.

It only exists on the Tailscale address and also requires the Coding code (X-Coding-Key header).
The app never talks directly to OpenCode: only the few operations that are needed go through here.
"""

import base64
import hmac
import json
import re
import secrets
import socket
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import live
import memory_store
import modes
import push
import vault

ROOT = Path(__file__).resolve().parent
STATE = ROOT.parent / "coding-state"
WORKSPACE = ROOT.parent / "coding-workspace"
SERVER = "http://127.0.0.1:4096"

# Rules imposed on every session: they apply even if a project has its own, more permissive opencode.json.
RULES = [
    {"action": action, "resource": resource, "effect": effect}
    for action, resource, effect in (
        ("*", "*", "ask"),
        ("read", "*", "allow"),
        ("read", "*.env", "ask"),
        ("read", "*.env.*", "ask"),
        ("glob", "*", "allow"),
        ("grep", "*", "allow"),
        ("edit", "*", "allow"),
        ("edit", "*opencode.json*", "ask"),
        ("edit", "*.opencode*", "ask"),
        ("shell", "*", "ask"),
        ("external_directory", "*", "ask"),
        ("question", "*", "deny"),
        # OpenCode's "code mode" reaches OpenCode's own automations and sessions: keep it out.
        ("execute", "*", "deny"),
        # Browser: looking at the page is free, every action asks (rule "*"), executing code is forbidden.
        ("web_browser_snapshot", "*", "allow"),
        ("web_browser_take_screenshot", "*", "allow"),
        ("web_browser_wait_for", "*", "allow"),
        ("web_browser_evaluate", "*", "deny"),
        ("web_browser_run_code_unsafe", "*", "deny"),
        ("web_login_list", "*", "allow"),
        (
            "web_login",
            "*",
            "allow",
        ),  # saved logins: filled in automatically, https only and only on the indicated site (checked in web_proxy.py)
        ("web_login_save", "*", "ask"),  # saving credentials always asks, in every mode
        ("web_memory_search", "*", "allow"),
        ("web_project_note", "*", "allow"),
        ("subagent", "*", "deny"),
        ("subagent", "research", "allow"),
        ("skill", "browser", "deny"),
        # OpenCode's built-in browser_* tools bypass web_proxy (no protected logins, no mirroring on the
        # phone) and fail without its desktop app: the only browser is web_browser_*.
        ("browser", "*", "deny"),
        ("browser_*", "*", "deny"),
    )
]

SHOTS = STATE / "browser" / "output"
SHOT_NAME = re.compile(r"page-[0-9TZ-]+\.(?:png|jpe?g)")
failures = []


class CodingError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def app_key():
    path = STATE / "app.pass"
    if not path.exists():
        STATE.mkdir(parents=True, exist_ok=True)
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        path.write_text("".join(secrets.choice(alphabet) for _ in range(10)), encoding="ascii")
    return path.read_text(encoding="ascii").strip()


def check_key(value):
    now = time.monotonic()
    failures[:] = [moment for moment in failures if now - moment < 600]
    if len(failures) >= 8:
        raise CodingError("Too many attempts. Try again in ten minutes.", 429)
    if not hmac.compare_digest((value or "").strip().upper().encode(), app_key().encode()):
        failures.append(now)
        raise CodingError("Codice Coding errato.", 401)


def authorization():
    password = (STATE / "server.pass").read_text(encoding="ascii").strip()
    return "Basic " + base64.b64encode(f"opencode:{password}".encode()).decode()


def opencode(method, path, body=None):
    try:
        headers = {"Authorization": authorization(), "Content-Type": "application/json"}
        request = Request(SERVER + path, json.dumps(body).encode() if body is not None else None, headers, method=method)
        with urlopen(request, timeout=60) as response:
            data = response.read()
        payload = json.loads(data) if data else None
    except HTTPError as error:
        raise CodingError(f"OpenCode ha risposto {error.code}.", 502)
    except OSError:
        raise CodingError("The Coding service is not running on the PC.", 503)
    return payload.get("data", payload) if isinstance(payload, dict) else payload


def folders():
    """The default folders: the projects in the workspace plus those listed in coding-state/folders.txt."""
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    found = {path.name: path for path in sorted(WORKSPACE.iterdir()) if path.is_dir() and not path.name.startswith(".")}
    extra = STATE / "folders.txt"
    if extra.exists():
        for line in extra.read_text(encoding="utf-8-sig").splitlines():
            path = Path(line.strip())
            if line.strip() and path.is_dir():
                found.setdefault(path.name, path)
    return found


def session_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"ses_[A-Za-z0-9]{8,64}", value):
        raise CodingError("Invalid session.")
    return value


def tool_label(state):
    data = state.get("input") or {}
    if not isinstance(data, dict):
        return str(data)[:200]
    data = {key: value for key, value in data.items() if key != "password"}  # never show a password
    for key in ("command", "path", "filePath", "pattern", "url", "query", "description"):
        if data.get(key):
            return str(data[key])[:300]
    return json.dumps(data, ensure_ascii=False)[:200]


def tool_output(state):
    if state.get("error"):
        return str(state["error"].get("message", state["error"]))[:600]
    value = state.get("output")
    if value is None:
        value = "\n".join(str(part.get("text", "")) for part in state.get("content") or [] if isinstance(part, dict))
    return str(value or "")[-600:]


def timeline(messages):
    items = []
    for message in messages:
        if message.get("type") == "user":
            items.append({"id": message["id"], "kind": "user", "text": message.get("text", "")[:4000]})
        elif message.get("type") == "assistant":
            for index, part in enumerate(message.get("content") or []):
                key = f"{message['id']}:{index}"
                if part.get("type") == "reasoning" and part.get("text", "").strip():
                    items.append({"id": key, "kind": "reasoning", "text": part["text"][-6000:]})
                elif part.get("type") == "text" and part.get("text", "").strip():
                    items.append({"id": key, "kind": "text", "text": part["text"][:8000]})
                elif part.get("type") == "tool":
                    state = part.get("state") or {}
                    output = tool_output(state)
                    item = {
                        "id": key,
                        "kind": "tool",
                        "name": part.get("name", "?"),
                        "label": tool_label(state),
                        "status": state.get("status", ""),
                        "output": output,
                    }
                    if part.get("name") == "web_browser_take_screenshot":
                        full = " ".join(str(c.get("text", "")) for c in state.get("content") or [] if isinstance(c, dict))
                        shot = SHOT_NAME.search(full)
                        if shot:
                            item["image"] = shot.group(0)
                    items.append(item)
            if message.get("error"):
                items.append(
                    {"id": message["id"] + ":error", "kind": "error", "text": str(message["error"].get("message", message["error"]))[:600]}
                )
    return items[-80:]


def approval_details(request, messages):
    """For the browser the resource is just "*": show what it is about to do instead (address, element, text)."""
    if request["action"].startswith("web_"):
        action = request["action"]
        call = (request.get("source") or {}).get("id")
        for message in messages:
            for part in message.get("content") or []:
                if part.get("type") == "tool" and part.get("id") == call:
                    data = (part.get("state") or {}).get("input") or {}
                    if isinstance(data, dict) and action == "web_login":
                        entry = vault.find(data.get("name"))
                        fields = [
                            label for key, label in (("username_target", "username"), ("password_target", "password")) if data.get(key)
                        ]
                        return [
                            f"Login: {data.get('name')}",
                            f"Valid only for: {entry['site'] if entry else 'login not found'}",
                            f"Fields: {', '.join(fields)}",
                        ]
                    if isinstance(data, dict) and action == "web_login_save":
                        return [
                            f"Name: {str(data.get('name', ''))[:40]}",
                            f"Site: {str(data.get('site', ''))[:100]}",
                            f"User: {str(data.get('username', ''))[:200]}",
                            "Password: hidden, encrypted on the PC",
                        ]
                    if isinstance(data, dict) and action == "web_ask_user":
                        return [str(data.get("message", ""))[:500]]
                    if isinstance(data, dict) and data:
                        data = {key: value for key, value in data.items() if key != "password"}
                        return [
                            f"{key}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"[:500]
                            for key, value in data.items()
                        ]
    return [str(resource)[:500] for resource in request.get("resources", [])]


def browser_control(path, body):
    """Talks to the proxy of the browser used last."""
    records = sorted((STATE / "browser" / "control").glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for record in records:
        try:
            info = json.loads(record.read_text(encoding="ascii"))
            request = Request(
                f"http://127.0.0.1:{info['port']}/{path}",
                json.dumps(body).encode(),
                {"X-Token": info["token"], "Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request, timeout=90) as response:
                return json.loads(response.read())
        except HTTPError as error:
            raise CodingError(json.loads(error.read() or b"{}").get("error", "Browser error."), 502)
        except OSError:
            record.unlink(missing_ok=True)  # process no longer running
    raise CodingError("The browser is not open yet: it opens when Qwen uses it.", 404)


def browser_open():
    """True if the agent is using the browser (the proxy is alive)."""
    for record in (STATE / "browser" / "control").glob("*.json"):
        try:
            with socket.create_connection(("127.0.0.1", json.loads(record.read_text(encoding="ascii"))["port"]), 0.3):
                return True
        except (OSError, ValueError, KeyError):
            record.unlink(missing_ok=True)
    return False


def tool_input(request, messages):
    call = (request.get("source") or {}).get("id")
    for message in messages:
        for part in message.get("content") or []:
            if part.get("type") == "tool" and part.get("id") == call:
                data = (part.get("state") or {}).get("input")
                return data if isinstance(data, dict) else {}
    return {}


def parents(active):
    """For each active session, the one of the user it belongs to: sub-agents have a child session."""
    if not active:
        return {}
    rows = {row["id"]: row.get("parentID") for row in opencode("GET", "/api/session?limit=60&order=desc") or []}
    return {session: rows.get(session) or session for session in active}


def pending_for(session, family):
    """Requests waiting on the session and its sub-agents, each with who is making it."""
    return [
        (owner, request)
        for owner, root in family.items()
        if root == session
        for request in opencode("GET", f"/api/session/{owner}/permission") or []
    ]


def settle(owner, session, pending):
    """Answers the requests the mode can decide on its own; returns the ones left to you."""
    mode, allowed = modes.get(session), modes.grants().get(session, [])
    if not pending or (mode == "manuale" and not allowed):
        return pending
    folder = opencode("GET", f"/api/session/{session}")["location"]["directory"]
    messages = opencode("GET", f"/api/session/{owner}/message?order=desc&limit=10") or []
    left = []
    for request in pending:
        decision = modes.decide(mode, request["action"], request.get("resources", []), tool_input(request, messages), folder, allowed)
        # Re-read right before: if you switched back to manual in the meantime, it does not decide.
        if not decision or modes.get(session) != mode:
            left.append(request)
            continue
        reason = {}
        if decision == "reject":
            reason["message"] = "Not allowed in automatic mode (destructive or reserved). Do not ask: carry on another way."
        try:
            opencode("POST", f"/api/session/{owner}/permission/{request['id']}/reply", {"decision": decision, **reason})
        except CodingError:
            pass  # already decided by the other check
    return left


notified = set()


def announce_handoff(owner, pending):
    """A notification on the phone when the browser waits for you (needs chat-state/push.json)."""
    for request in pending:
        if request["action"] == "web_ask_user" and request["id"] not in notified:
            notified.add(request["id"])
            push.notify(True, owner, body="The PC's browser is waiting for you.")


def auto_approve():
    """Answers the requests of sessions in auto or free mode, even if the app is closed."""
    while True:
        time.sleep(1)
        try:
            for owner, session in parents(set(opencode("GET", "/api/session/active") or {})).items():
                pending = opencode("GET", f"/api/session/{owner}/permission") or []
                announce_handoff(owner, pending)
                settle(owner, session, pending)
        except CodingError:
            time.sleep(5)
        except Exception as exc:
            print("auto mode:", str(exc)[:200], flush=True)
            time.sleep(5)


def busy():
    try:
        return bool(opencode("GET", "/api/session/active"))
    except CodingError:
        return False


def index_sessions():
    """Copies into the shared memory what was asked and answered in Coding, even with the app closed."""
    seen = {}
    while True:
        time.sleep(15)
        try:
            active = set(opencode("GET", "/api/session/active") or {})
            for row in opencode("GET", "/api/session?limit=40&order=desc") or []:
                session, updated = row["id"], row["time"]["updated"]
                if row.get("parentID") or session in active or seen.get(session) == updated:
                    continue
                project = Path(row.get("location", {}).get("directory", "")).name
                items = timeline(list(reversed(opencode("GET", f"/api/session/{session}/message?order=desc&limit=40") or [])))
                memory_store.record(
                    session,
                    f"Coding {project}",
                    [
                        {"role": "user" if item["kind"] == "user" else "assistant", "content": item["text"]}
                        for item in items
                        if item["kind"] in ("user", "text")
                    ],
                )
                seen[session] = updated
        except CodingError:
            pass
        except Exception as exc:
            print("memoria coding:", str(exc)[:200], flush=True)


def elevation(path, body):
    """Bridge to the elevation broker (127.0.0.1:8096). The phone's secret passes through and is never stored here."""
    secret = str(body.get("secret") or "")
    if path == "waiting":
        secret = "-" * 8  # no secret: the broker answers with the count only
    if not 8 <= len(secret) <= 100:
        raise CodingError("The phone's admin code is missing.", 400)
    payload = {"secret": secret}
    if path == "decide":
        payload.update(id=str(body.get("id") or ""), allow=body.get("allow") is True, command=str(body.get("command") or ""))
    try:
        request = Request(
            f"http://127.0.0.1:8096/{path}", json.dumps(payload).encode(), {"Content-Type": "application/json"}, method="POST"
        )
        with urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except HTTPError as error:
        raise CodingError(json.loads(error.read() or b"{}").get("error", "Admin service error."), error.code)
    except OSError:
        raise CodingError("The admin service is not running on the PC.", 503)


def handle(path, body):
    if path == "elevations":
        return elevation("pending" if body.get("secret") else "waiting", body)
    if path == "elevate":
        return elevation("decide", body)
    if path == "logins":
        try:
            if body.get("action") == "save":
                vault.save(*(str(body.get(key) or "") for key in ("name", "site", "username", "password")))
            elif body.get("action") == "delete":
                vault.delete(str(body.get("name") or ""))
        except ValueError as problem:
            raise CodingError(str(problem))
        return {"logins": vault.public()}
    if path in ("screen", "act"):
        return browser_control(path, body)
    if path == "projects":
        name = str(body.get("create") or "").strip()
        if name:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,39}", name) or name.endswith((".", " ")):
                raise CodingError("Invalid name: use letters, numbers, spaces, dashes.")
            (WORKSPACE / name).mkdir(parents=True, exist_ok=True)
        return {"projects": list(folders())}
    if path == "sessions":
        names = {str(folder).lower(): name for name, folder in folders().items()}
        rows = opencode("GET", "/api/session?limit=40&order=desc") or []
        family = parents(set(opencode("GET", "/api/session/active") or {}))
        active = set(family.values())
        unread = live.unread()
        found = [
            {
                "id": row["id"],
                "title": row.get("title") or "New session",
                "project": names[directory],
                "updated": row["time"]["updated"],
                "busy": row["id"] in active,
                "unread": row["id"] in unread and row["id"] not in active,
                "waiting": row["id"] in active and bool(pending_for(row["id"], family)),
            }
            for row in rows
            if not row.get("parentID") and (directory := row.get("location", {}).get("directory", "").lower()) in names
        ]
        return {"sessions": found}
    if path == "new":
        folder = folders().get(str(body.get("project")))
        if not folder:
            raise CodingError("Folder not among the predefined ones.", 403)
        return {"id": opencode("POST", "/api/session", {"location": {"directory": str(folder)}, "permissions": RULES})["id"]}
    if path == "image":
        name = str(body.get("name") or "")
        if not SHOT_NAME.fullmatch(name) or not (SHOTS / name).is_file():
            raise CodingError("Image not available.", 404)
        kind = "png" if name.endswith("png") else "jpeg"
        return {"uri": f"data:image/{kind};base64," + base64.b64encode((SHOTS / name).read_bytes()).decode()}
    session = session_id(body.get("session"))
    if path == "mode":
        try:
            modes.put(session, str(body.get("mode")))
        except ValueError as problem:
            raise CodingError(str(problem))
        return {"mode": modes.get(session)}
    if path == "send":
        text = str(body.get("text") or "").strip()
        if not 0 < len(text) <= 20_000:
            raise CodingError("Empty or too long message.")
        opencode("PATCH", f"/api/session/{session}", {"permissions": RULES})
        opencode("POST", f"/api/session/{session}/prompt", {"text": text})
        return {}
    if path == "state":
        messages = opencode("GET", f"/api/session/{session}/message?order=desc&limit=40") or []
        family = parents(set(opencode("GET", "/api/session/active") or {}))
        active = set(family.values())
        pending = pending_for(session, family)
        left = []
        for owner in dict.fromkeys(owner for owner, _ in pending):
            left += [(owner, request) for request in settle(owner, session, [p for o, p in pending if o == owner])]
        pending = left
        if session not in active:
            live.mark(session, False)  # la stai guardando
        return {
            "mode": modes.get(session),
            "browser": browser_open(),
            "busy": session in active,
            "live": live.view(session, len(active - {session})) if session in active else None,
            "items": timeline(list(reversed(messages))),
            "permissions": [
                {
                    "id": p["id"],
                    "action": p["action"],
                    "resources": approval_details(
                        p, messages if owner == session else opencode("GET", f"/api/session/{owner}/message?order=desc&limit=10") or []
                    ),
                    "folder": modes.grantable(p.get("resources", [])) if p["action"] == "external_directory" else None,
                }
                for owner, p in pending
            ],
        }
    if path == "permission":
        request = str(body.get("id") or "")
        if not re.fullmatch(r"per_[A-Za-z0-9]{8,64}", request):
            raise CodingError("Invalid request.")
        # Only "once" or "no": permanent permissions are never granted from the phone.
        waiting = pending_for(session, parents(set(opencode("GET", "/api/session/active") or {})))
        owner, item = next(((who, what) for who, what in waiting if what["id"] == request), (session, None))
        decision = "once" if body.get("allow") is True else "reject"
        if decision == "once" and body.get("folder") is True and item and item["action"] == "external_directory":
            # The folder is taken from the pending request, not from what the phone sends.
            folder = modes.grantable(item.get("resources", []))
            if folder:
                modes.grant(session, folder)
        opencode(
            "POST",
            f"/api/session/{owner}/permission/{request}/reply",
            {
                "decision": decision,
                **({} if decision == "once" else {"message": "The user refused from the app. Continue without this operation."}),
            },
        )
        return {}
    if path == "stop":
        opencode("POST", f"/api/session/{session}/interrupt")
        return {}
    raise CodingError("Operazione sconosciuta.", 404)
