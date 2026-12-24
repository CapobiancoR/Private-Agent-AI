"""Real bridge with a fake, slow model, to try the client (tests/follow_chat.cjs)."""

import importlib.util
import sys
import tempfile
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import chat_jobs  # noqa: E402

chat_jobs.DIR = Path(tempfile.mkdtemp())
spec = importlib.util.spec_from_file_location("web_bridge", ROOT / "web-bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def agent(messages, emit, voice=False, notes=""):
    for word in "one two three four five".split():
        emit({"type": "token", "text": word + " "})
        time.sleep(0.3)
    emit({"type": "done"})


bridge.run_agent = agent
bridge.push.notify = lambda *args: 0
server = ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
server.tailnet = server.public = server.settings = server.desktop = False
print(server.server_address[1], flush=True)
server.serve_forever()
