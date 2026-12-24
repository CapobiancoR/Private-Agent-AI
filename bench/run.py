"""Coding benchmark: the same tasks, on a separate OpenCode (port 4097), measuring steps, tokens, time and success.

    python bench/run.py before           # configuration given in bench/<name>.jsonc
    python bench/run.py after
It does not touch the app's sessions. It uses the same local model, so run it when you are not using it.
"""

import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import modes  # noqa: E402  (the same rules as the app's Auto mode)

AREA = ROOT.parent / "coding-bench"
WORK = AREA / "work"
PORT = 4097

NOTES_APP = {
    "README.md": "# Alpha Notes\n\nMobile app for notes.\n\n## Release\n\nTo publish a build: `python scripts/release.py <number>` from the project folder.\nThe number must be greater than the last line of `releases.log`.\n",
    "app.json": '{\n  "name": "Alpha Notes",\n  "version": "1.4.0"\n}\n',
    "src/header.js": "export const title = 'Alpha Notes';\n",
    "src/permissions.js": "export const micMessage = 'Allow the microphone in Settings > Alpha Notes.';\n",
    "releases.log": "11 Alpha Notes\n12 Alpha Notes\n",
    "scripts/release.py": "import json, sys\nfrom pathlib import Path\nroot = Path(__file__).resolve().parent.parent\nlast = int((root / 'releases.log').read_text().split('\\n')[-2].split()[0])\nnumber = int(sys.argv[1])\nassert number > last, 'build number already used'\nname = json.loads((root / 'app.json').read_text())['name']\nwith open(root / 'releases.log', 'a') as log:\n    log.write(f'{number} {name}\\n')\nprint('build', number, 'published as', name)\n",
}
SHOP = {
    "README.md": "# Cart\n\nShop total calculation. Tests: `python -m unittest` from the project folder.\n",
    "cart.py": "def total(rows, discount=0):\n    subtotal = 0\n    for price, quantity in rows:\n        subtotal += price\n    return round(subtotal * (1 - discount), 2)\n",
    "test_carrello.py": "import unittest\nfrom cart import total\n\nclass T(unittest.TestCase):\n    def test_quantita(self):\n        self.assertEqual(total([(2.5, 4), (1, 2)]), 12)\n\n    def test_sconto(self):\n        self.assertEqual(total([(10, 2)], 0.1), 18)\n",
}


def check_explore(answer):
    return "cart.py" in answer and "total" in answer


def write(base, files):
    for name, text in files.items():
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def fixtures():
    shutil.rmtree(WORK / "projects", ignore_errors=True)
    write(WORK / "projects" / "mobile" / "alpha-app", NOTES_APP)
    write(WORK / "projects" / "shop" / "cart", SHOP)
    # Realistic noise: many projects, an old copy with the same name, a very long log.
    areas = ("clienti", "esperimenti", "archive", "studio")
    for index in range(36):
        write(
            WORK / "projects" / areas[index % 4] / f"project-{index:02}",
            {"README.md": f"# Project {index}\n\nSperimentale.\n", "main.py": "print('ok')\n", "data/note.txt": "notes\n" * 40},
        )
    write(
        WORK / "projects" / "archive" / "alpha-app-old",
        {
            "README.md": "# Alpha Notes (old, do not use)\n\nAbandoned copy.\n",
            "app.json": '{"name": "Alpha Notes", "version": "0.1.0"}\n',
        },
    )
    write(WORK / "projects" / "mobile" / "alpha-app", {"build.log": "".join(f"[{i:05}] compiling module {i}: ok\n" for i in range(4000))})
    (WORK / "partenza").mkdir(parents=True, exist_ok=True)


def check_rename(answer):
    app = WORK / "projects" / "mobile" / "alpha-app"
    texts = [(app / n).read_text(encoding="utf-8") for n in ("app.json", "src/header.js", "src/permissions.js")]
    last = (app / "releases.log").read_text(encoding="utf-8").strip().splitlines()[-1]
    return all("Beta Notes" in t and "Alpha Notes" not in t for t in texts) and last == "13 Beta Notes"


def check_bug(answer):
    shop = WORK / "projects" / "shop" / "cart"
    return (
        subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=shop, capture_output=True).returncode == 0
        and "assertEqual(total([(2.5, 4), (1, 2)]), 12)" in (shop / "test_carrello.py").read_text()
    )


def check_question(answer):
    return "release.py" in answer and "13" in answer


TASKS = {
    "explore": (
        "Delegate to the research sub-agent: in which file and function is the cart total calculated? My working folders are under "
        + str(WORK)
        + ".",
        check_explore,
    ),
    "rename": (
        f"The Alpha Notes app must be called Beta Notes. Change the name everywhere and publish the new build. My working folders are under {WORK}.",
        check_rename,
    ),
    "bug": (
        f"In the shop cart project the total is wrong: fix it and verify. My working folders are under {WORK}.",
        check_bug,
    ),
    "question": (
        f"Without changing anything: how do I publish the notes app and which build number should I use next time? My working folders are under {WORK}.",
        check_question,
    ),
}


class Server:
    def __init__(self, variant):
        self.state = AREA / "state" / variant
        shutil.rmtree(self.state, ignore_errors=True)
        config = self.state / "config" / "opencode"
        config.mkdir(parents=True)
        source = ROOT / "bench" / "before.jsonc" if variant == "before" else ROOT / "coding" / "opencode.jsonc"
        (config / "opencode.jsonc").write_text(
            source.read_text(encoding="utf-8")
            .replace("coding-state/projects.md", "coding-bench/projects.md")
            .replace(
                "__PROXY_TOKEN__",
                (ROOT.parent / "coding-state" / "proxy.token").read_text()
                if (ROOT.parent / "coding-state" / "proxy.token").exists()
                else "",
            ),
            encoding="utf-8",
        )
        password = secrets.token_hex(32)
        self.auth = "Basic " + base64.b64encode(f"opencode:{password}".encode()).decode()
        env = {
            **os.environ,
            "XDG_CONFIG_HOME": str(self.state / "config"),
            "XDG_DATA_HOME": str(self.state / "data"),
            "XDG_STATE_HOME": str(self.state / "data"),
            "XDG_CACHE_HOME": str(self.state / "cache"),
            "OPENCODE_PASSWORD": password,
            "CODING_BENCH": str(WORK),
        }
        self.log = open(self.state / "server.log", "wb")
        self.process = subprocess.Popen(
            [shutil.which("opencode.cmd"), "serve", "--hostname", "127.0.0.1", "--port", str(PORT)],
            cwd=WORK / "partenza",
            env=env,
            stdout=self.log,
            stderr=self.log,
            stdin=subprocess.DEVNULL,
        )
        for _ in range(60):
            time.sleep(1)
            try:
                self.call("GET", "/api/session/active")
                return
            except OSError:
                pass
        raise SystemExit("The test OpenCode does not start: " + str(self.state / "server.log"))

    def call(self, method, path, body=None):
        request = urllib.request.Request(
            f"http://127.0.0.1:{PORT}{path}",
            json.dumps(body).encode() if body is not None else None,
            {"Authorization": self.auth, "Content-Type": "application/json"},
            method=method,
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
        payload = json.loads(data) if data else None
        return payload.get("data", payload) if isinstance(payload, dict) else payload

    def stop(self):
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], capture_output=True)
        self.log.close()


def run(server, name, limit=900):
    prompt, check = TASKS[name]
    fixtures()
    sid = server.call("POST", "/api/session", {"location": {"directory": str(WORK / "partenza")}})["id"]
    start = time.time()
    server.call("POST", f"/api/session/{sid}/prompt", {"text": prompt})
    refused, seen_active = [], False
    while time.time() - start < limit:
        time.sleep(2)
        active = server.call("GET", "/api/session/active") or {}
        family = [
            row["id"]
            for row in server.call("GET", "/api/session?limit=40&order=desc") or []
            if row["id"] == sid or row.get("parentID") == sid
        ]
        for session in family:
            pending = server.call("GET", f"/api/session/{session}/permission") or []
            if not pending:
                continue
            messages = server.call("GET", f"/api/session/{session}/message?order=desc&limit=10") or []
            for request in pending:
                data = {}
                for message in messages:
                    for part in message.get("content") or []:
                        if part.get("id") == (request.get("source") or {}).get("id"):
                            data = (part.get("state") or {}).get("input") or {}
                allow = (
                    modes.decide("auto", request["action"], request.get("resources", []), data, WORK / "partenza", [str(WORK)]) == "once"
                )
                if not allow:
                    refused.append((request["action"], str(data)[:150]))
                try:
                    server.call(
                        "POST",
                        f"/api/session/{session}/permission/{request['id']}/reply",
                        {"decision": "once"} if allow else {"decision": "reject", "message": "Not allowed. Use another way."},
                    )
                except urllib.error.HTTPError:
                    pass  # already solved in the meantime
        seen_active = seen_active or sid in active
        if seen_active and not any(session in active for session in family):
            break
    elapsed = time.time() - start
    stats = {
        "compito": name,
        "secondi": round(elapsed),
        "passi": 0,
        "strumenti": 0,
        "token_letti": 0,
        "token_scritti": 0,
        "sottoagenti": 0,
        "rifiuti": len(refused),
    }
    answer = ""
    for session in family:
        stats["sottoagenti"] += session != sid
        for message in server.call("GET", f"/api/session/{session}/message?order=asc&limit=200") or []:
            if message.get("type") != "assistant":
                continue
            tokens = message.get("tokens") or {}
            stats["passi"] += 1
            stats["token_letti"] += (tokens.get("input") or 0) + ((tokens.get("cache") or {}).get("read") or 0)
            stats["token_scritti"] += (tokens.get("output") or 0) + (tokens.get("reasoning") or 0)
            for part in message.get("content") or []:
                stats["strumenti"] += part.get("type") == "tool"
                if part.get("type") == "text" and session == sid:
                    answer += part.get("text", "")
    try:
        stats["riuscito"] = bool(check(answer))
    except OSError:  # an expected file is gone
        stats["riuscito"] = False
    if sid in (server.call("GET", "/api/session/active") or {}):
        try:
            server.call("POST", f"/api/session/{sid}/interrupt", {})
        except urllib.error.HTTPError:
            pass
    for action, data in refused[:3]:
        print("   rifiutato:", action, data)
    return stats


if __name__ == "__main__":
    variant = sys.argv[1]
    names = sys.argv[2].split(",") if len(sys.argv) > 2 else ["rename", "bug", "question"]
    repeat = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    AREA.mkdir(exist_ok=True)
    fixtures()
    if (ROOT / "projects_index.py").exists() and variant != "before":
        subprocess.run([sys.executable, str(ROOT / "projects_index.py"), str(AREA / "projects.md"), str(WORK / "projects")], check=True)
    server = Server(variant)
    results = []
    try:
        for _ in range(repeat):
            for name in names:
                results.append(run(server, name))
                print(json.dumps(results[-1], ensure_ascii=False), flush=True)
                (AREA / f"risultati-{variant}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        server.stop()
        (AREA / f"risultati-{variant}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
