"""Sits between OpenCode (Qwen) and the browser (Playwright MCP).

- Adds login_list, login and ask_user: passwords are typed into the field from here, only on the right site,
  and removed from everything that goes back to the model.
- Hides the tools that would allow reading them (in-page code, network, console).
- Opens a local command (127.0.0.1) through which the app shows the browser and lets you touch it (codes, CAPTCHA).
"""

import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, quote_plus, urlsplit

import memory_store
import projects_index
import vault

STATE = Path(__file__).resolve().parent.parent / "coding-state" / "browser"
OUTPUT = STATE / "output"
CONTROL = STATE / "control"
CLI = STATE / "node_modules" / "@playwright" / "mcp" / "cli.js"
HIDDEN = re.compile(r"^browser_(mouse_.*|evaluate|run_code_unsafe|console_messages|network_request|network_requests)$")
CUSTOM = [
    {
        "name": "project_note",
        "description": "(web_project_note) Saves a short note about a project for the next sessions: where things are, how to publish, a pitfall. No passwords or keys.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "Project folder"}, "note": {"type": "string"}},
            "required": ["project", "note"],
        },
    },
    {
        "name": "memory_search",
        "description": "(web_memory_search) Searches the shared memory: what the user said or did in the other chats and sessions, and the known facts about them.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "login_list",
        "description": "Lists the logins saved by the user (name and site, never the passwords).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "login",
        "description": "Writes a saved login into the page's fields without showing it to you. ALWAYS use it for passwords. First do browser_snapshot and pass the fields' refs; if the page only asks for the email, pass only username_target. It does not submit the form: you click afterwards.",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "username_target": {"type": "string"}, "password_target": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "login_save",
        "description": "Offers the user to save a login. ALWAYS call it after the user signed in to a site with credentials they gave you (typed in chat or in the browser from the phone) that are not already in login_list, even if they did not ask. The user sees name, site and username and decides: if they refuse, do not insist. Pass password only if the user typed it in chat; if they typed it in the browser from the phone, omit it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Short name, for example Apple"},
                "site": {"type": "string", "description": "Domain, for example apple.com"},
                "username": {"type": "string"},
                "password": {"type": "string"},
            },
            "required": ["name", "site", "username"],
        },
    },
    {
        "name": "ask_user",
        "description": "Asks the user to do a step in the browser from the phone: two-factor code, CAPTCHA, confirmation on the device. Returns when they are done. Do not try to solve CAPTCHAs yourself.",
        "inputSchema": {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]},
    },
]

# Signals of a step that belongs to the user. Qwen must stop and call it, not try to get past it.
HUMAN_STEP = re.compile(
    r"captcha|non sono un robot|i'm not a robot|verify (that )?you are human|verifica di essere umano|cloudflare challenge|just a moment|verification code|codice di verifica|two-factor|autenticazione a due fattori|one-time (code|password)",
    re.I,
)
HANDOFF = "ATTENTION: the page seems to require a step from the user (CAPTCHA or verification code). Do not try to solve it, do not look for other ways and do not use other tools: call ask_user NOW explaining what they must do."
# While it is the user's turn, Qwen cannot touch the page. After ask_user the block stays off until the next page.
ACTS = re.compile(r"^browser_(click|type|fill_form|press_key|select_option|drag|drop|hover|file_upload)$")
REMIND = "REMINDER: the user just typed a password in the browser. When the sign-in is done, call login_save (name, site, username) to ask them whether they want to save it."
step = {"waiting": False, "handled": False}
action_calls = set()
output_lock = threading.Lock()
child_lock = threading.Lock()
pending = {}
tool_lists = set()
typed = set()
offer = {"password": "", "remind": False}  # last password typed by the user in the browser and reminder to save it
counter = 0
child = None


def to_client(message):
    with output_lock:
        sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def to_child(message):
    with child_lock:
        child.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        child.stdin.flush()


def secret_variants():
    values = {item["password"] for item in vault.load()} | typed
    variants = set()
    for value in values:
        if len(value) >= 4:
            variants |= {value, json.dumps(value)[1:-1], quote(value, safe=""), quote_plus(value)}
    return sorted(variants, key=len, reverse=True)


def redact(value, variants):
    if isinstance(value, str):
        for secret in variants:
            value = value.replace(secret, "•••")
        return value
    if isinstance(value, list):
        return [redact(item, variants) for item in value]
    if isinstance(value, dict):
        return {key: redact(item, variants) for key, item in value.items()}
    return value


def scrub_files(variants):
    """Snapshots saved to disk must not contain passwords."""
    if not variants or not OUTPUT.is_dir():
        return
    for path in OUTPUT.iterdir():
        if path.suffix.lower() in (".yml", ".yaml", ".md", ".txt", ".log", ".json") and time.time() - path.stat().st_mtime < 120:
            text = path.read_text(encoding="utf-8", errors="replace")
            clean = redact(text, variants)
            if clean != text:
                path.write_text(clean, encoding="utf-8")


def call(name, arguments, timeout=60):
    global counter
    counter += 1
    key = f"p-{counter}-{secrets.token_hex(3)}"
    pending[key] = queue.Queue()
    try:
        to_child({"jsonrpc": "2.0", "id": key, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        reply = pending[key].get(timeout=timeout)
    finally:
        pending.pop(key, None)
    result = reply.get("result") or {}
    text = "\n".join(str(part.get("text", "")) for part in result.get("content", []) if part.get("type") == "text")
    if reply.get("error") or result.get("isError"):
        raise RuntimeError(redact(text or str(reply.get("error")), secret_variants())[:400])
    return result, text


def evaluated(function, target):
    _, text = call("browser_evaluate", {"function": function, "target": target})
    found = re.search(r"### Result\s*\n(.*?)(?=\n###|\Z)", text, re.S)
    if not found:
        raise RuntimeError("I cannot check the field.")
    return json.loads(found.group(1).strip())


def login(arguments):
    entry = vault.find(arguments.get("name"))
    if not entry:
        raise RuntimeError("Login not found: use login_list.")
    fields = [(key, arguments.get(f"{key}_target")) for key in ("username", "password") if arguments.get(f"{key}_target")]
    if not fields:
        raise RuntimeError("Indica username_target o password_target.")
    done = []
    for key, target in fields:
        # The check is on the document that contains the field, even if it sits inside a frame.
        url, kind = evaluated("(el) => [el.ownerDocument.location.href, el.type || '']", target)
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" and host not in ("localhost", "127.0.0.1"):
            raise RuntimeError("Page is not secure (https): I am not entering the login.")
        if not vault.site_matches(host, entry["site"]):
            raise RuntimeError(
                f"This field is on {host}, the login '{entry['name']}' is only valid for {entry['site']}. I am not entering it."
            )
        if key == "password" and kind != "password":
            raise RuntimeError("The indicated field is not a password field.")
        if entry[key]:
            call("browser_type", {"target": target, "text": entry[key]})
            done.append("username" if key == "username" else "password")
    scrub_files(secret_variants())
    return f"Entered ({', '.join(done)}) for {entry['name']}."


def save_login(arguments):
    """We only get here after the user's yes on the phone (web_login_save permission, never automatic)."""
    password = str(arguments.get("password") or offer["password"] or "")
    if not password:
        raise RuntimeError("I have no password to save: ask the user for it or have them type it in the browser.")
    vault.save(str(arguments.get("name") or ""), str(arguments.get("site") or ""), str(arguments.get("username") or ""), password)
    typed.add(password)
    offer.update(password="", remind=False)
    return f"Login '{str(arguments.get('name'))[:40]}' saved in the PC's encrypted vault."


def touch():
    path = CONTROL / f"{os.getpid()}.json"
    if path.exists():
        os.utime(path)


def custom_tool(request_id, name, arguments):
    try:
        if name == "project_note":
            if os.environ.get("CODING_BENCH"):
                text = "Note saved."
            else:
                projects_index.add_note(arguments.get("project"), arguments.get("note"))
                projects_index.build()
                text = "Note saved."
        elif name == "memory_search":
            found = {
                "fatti": [item["text"] for item in memory_store.facts()[:60]],
                "conversazioni": memory_store.search(arguments.get("query", ""), limit=10),
            }
            text = json.dumps(found, ensure_ascii=False)
        elif name == "login_list":
            text = json.dumps([{"name": item["name"], "site": item["site"]} for item in vault.public()], ensure_ascii=False)
        elif name == "login":
            text = login(arguments)
        elif name == "login_save":
            text = save_login(arguments)
        else:
            step.update(waiting=False, handled=True)
            text = "The user completed the step in the browser. Check the page with browser_snapshot."
        result = {"content": [{"type": "text", "text": text}]}
    except Exception as exc:
        result = {"content": [{"type": "text", "text": redact(str(exc), secret_variants())[:400]}], "isError": True}
    to_client({"jsonrpc": "2.0", "id": request_id, "result": result})


def page_text(result):
    text = " ".join(str(part.get("text", "")) for part in result.get("content", []))
    for name in re.findall(r"[\w.-]+\.yml", text):
        path = OUTPUT / name
        if path.is_file():
            text += path.read_text(encoding="utf-8", errors="replace")
    return text


def from_child():
    for line in child.stdout:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = message.get("id")
        if isinstance(key, str) and key.startswith("p-"):
            if key in pending:
                pending[key].put(message)
            continue
        result = message.get("result")
        if isinstance(result, dict):
            if key in tool_lists and "tools" in result:
                result["tools"] = [tool for tool in result["tools"] if not HIDDEN.match(tool["name"])] + CUSTOM
            elif "content" in result:
                # Qwen does not see images: they stay on disk and the app shows them to you.
                result["content"] = [part for part in result["content"] if part.get("type") != "image"]
                variants = secret_variants()
                scrub_files(variants)
                result = redact(result, variants)
                if offer["remind"] and key in action_calls:
                    offer["remind"] = False
                    result["content"].append({"type": "text", "text": REMIND})
                if key in action_calls:
                    action_calls.discard(key)
                    # Large snapshots end up in files: the text and the file just written are checked.
                    if not step["handled"] and HUMAN_STEP.search(page_text(result)):
                        step["waiting"] = True
                        result["content"].append({"type": "text", "text": HANDOFF})
                message["result"] = result
        elif message.get("error"):
            message["error"] = redact(message["error"], secret_variants())
        to_client(message)
    os._exit(0)


view_lock = threading.Lock()  # one phone action at a time
viewport = None


def resize(width, height):
    global viewport
    if viewport != (width, height):
        call("browser_resize", {"width": width, "height": height})
        viewport = (width, height)


def screen():
    result, _ = call("browser_take_screenshot", {"type": "jpeg", "scale": "css"})
    image = next((part for part in result.get("content", []) if part.get("type") == "image"), None)
    if not image:
        raise RuntimeError("Screenshot not available.")
    _, text = call("browser_evaluate", {"function": "() => location.href"})
    found = re.search(r'### Result\s*\n"(.*?)"', text)
    return {"uri": f"data:{image.get('mimeType', 'image/jpeg')};base64,{image['data']}", "url": found.group(1) if found else ""}


FIELDS = re.compile(r"^\s*- (textbox|searchbox|combobox|spinbutton)\b.*\[active\].*$", re.M)


def focused_field():
    """The field where you can type after a tap, even if it sits in a frame of another site."""
    result, _ = call("browser_snapshot", {})
    found = FIELDS.search(page_text(result))
    ref = re.search(r"\[ref=(\w+)\]", found.group(0)) if found else None
    if not ref:
        return None
    kind, value = "text", ""
    try:
        kind, value = evaluated(
            "(el) => [el.getAttribute('inputmode') === 'numeric' || el.autocomplete === 'one-time-code' ? 'number' : (el.type || 'text'), el.type === 'password' ? '' : String(el.value ?? el.innerText ?? '').slice(0, 300)]",
            ref.group(1),
        )
    except RuntimeError:
        pass
    return {"ref": ref.group(1), "type": kind, "value": redact(value, secret_variants())}


KEYS = {"Enter", "Tab", "Backspace", "Escape"}


def act(body):
    kind = body.get("kind")
    field = None
    if kind == "tap":
        call("browser_mouse_click_xy", {"x": float(body["x"]), "y": float(body["y"])})
        field = focused_field()
    elif kind == "scroll":
        call("browser_mouse_move_xy", {"x": float(body["x"]), "y": float(body["y"])})
        call("browser_mouse_wheel", {"deltaX": float(body.get("dx", 0)), "deltaY": float(body["dy"])})
    elif kind == "drag":
        call(
            "browser_mouse_drag_xy",
            {"startX": float(body["x"]), "startY": float(body["y"]), "endX": float(body["toX"]), "endY": float(body["toY"])},
        )
    elif kind == "fill" and re.fullmatch(r"\w{1,20}", str(body.get("ref", ""))):
        text = str(body.get("text", ""))[:500]
        if body.get("secret") and len(text) >= 4:
            typed.add(text)  # a password typed by hand must not reach the model
            offer.update(password=text, remind=True)  # then Qwen must offer to save it
        call("browser_type", {"target": body["ref"], "text": text, "submit": bool(body.get("submit"))})
        scrub_files(secret_variants())
        if not body.get("submit"):
            return {}  # while typing there is no need to resend the screenshot
    elif kind == "key" and body.get("key") in KEYS:
        call("browser_press_key", {"key": body["key"]})
    elif kind == "back":
        call("browser_navigate_back", {})
    elif kind == "goto":
        url = str(body.get("url", "")).strip()[:500]
        if "://" not in url:
            url = "https://" + url
        if urlsplit(url).scheme not in ("http", "https"):
            raise RuntimeError("Invalid address.")
        call("browser_navigate", {"url": url})
    elif kind == "desktop":
        resize(1280, 720)  # back as it was for Qwen
        return {}
    else:
        raise RuntimeError("Invalid action.")
    return {**screen(), "field": field}


class Control(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        try:
            if not secrets.compare_digest(self.headers.get("X-Token", ""), self.server.token):
                status, payload = 403, {"error": "no"}
            else:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
                with view_lock:
                    if self.path == "/screen":
                        if body.get("width") and body.get("height"):
                            resize(max(320, min(1600, int(body["width"]))), max(320, min(1600, int(body["height"]))))
                        status, payload = 200, screen()
                    else:
                        status, payload = 200, act(body)
        except Exception as exc:
            status, payload = 502, {"error": str(exc)[:300]}
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    global child
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    CONTROL.mkdir(parents=True, exist_ok=True)
    child = subprocess.Popen(
        [
            "node",
            str(CLI),
            "--browser",
            os.environ.get("PRIVATE_AGENT_BROWSER") or ("msedge" if os.name == "nt" else "chrome"),
            "--caps",
            "vision",
            "--user-data-dir",
            str(STATE / "profile"),
            "--output-dir",
            str(OUTPUT),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    threading.Thread(target=from_child, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Control)
    server.token = secrets.token_hex(24)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    record = (
        STATE / "bench-control.json" if os.environ.get("CODING_BENCH") else CONTROL / f"{os.getpid()}.json"
    )  # the benchmark does not take the place of the app's browser
    used = False
    try:
        for line in sys.stdin:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            method, params = message.get("method"), message.get("params") or {}
            if method == "tools/list":
                tool_lists.add(message.get("id"))
            elif method == "tools/call":
                name = params.get("name", "")
                if not used and name not in ("memory_search", "project_note"):
                    # Only whoever really used the browser makes itself findable by the app.
                    record.write_text(json.dumps({"port": server.server_address[1], "token": server.token}), encoding="ascii")
                    used = True
                touch()
                if name in ("project_note", "memory_search", "login_list", "login", "login_save", "ask_user"):
                    threading.Thread(target=custom_tool, args=(message.get("id"), name, params.get("arguments") or {}), daemon=True).start()
                    continue
                if HIDDEN.match(name):
                    to_client(
                        {
                            "jsonrpc": "2.0",
                            "id": message.get("id"),
                            "result": {"content": [{"type": "text", "text": "Tool not available."}], "isError": True},
                        }
                    )
                    continue
                if name == "browser_navigate":
                    step.update(waiting=False, handled=False)
                if step["waiting"] and ACTS.match(name):
                    to_client(
                        {
                            "jsonrpc": "2.0",
                            "id": message.get("id"),
                            "result": {"content": [{"type": "text", "text": HANDOFF}], "isError": True},
                        }
                    )
                    continue
                if name != "browser_take_screenshot":
                    action_calls.add(message.get("id"))
            to_child(message)
    finally:
        record.unlink(missing_ok=True)
        child.terminate()


if __name__ == "__main__":
    main()
