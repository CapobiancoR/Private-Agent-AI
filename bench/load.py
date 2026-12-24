"""Measures llama-server: speed per session and in total, first token, VRAM and RAM.

  python -I bench/load.py NAME plan.json
plan.json: [{"server": {"ctx": 131072, "parallel": 1, ...}, "runs": [{"users": 1, "prompt": 1000, "gen": 256}]}]
Results are appended to ..\\coding-bench\\load\\NAME.jsonl (one line per run, even if it fails).
"""

import ctypes
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / "coding-bench" / "load"
SERVER = ROOT.parent / "runtime" / "llama-server.exe"
MODEL = ROOT / "model" / "Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf"
DRAFT = ROOT / "model" / "mtp-Qwen4-35B-A3B-Q4_0.gguf"
PORT = 8080
BASE = f"http://127.0.0.1:{PORT}"


class Memory(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (n, ctypes.c_ulonglong) for n in ("total", "free", "total_page", "free_page", "total_virtual", "free_virtual", "extended")
    ]


def ram():
    m = Memory(length=ctypes.sizeof(Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return (m.total - m.free) / 2**30, m.free / 2**30, m.free_page / 2**30


class Sampler:
    """Every 2 s: GPU VRAM, utilization and temperature, RAM."""

    def __init__(self):
        self.rows, self.stop = [], threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        while not self.stop.is_set():
            try:
                gpu = subprocess.run(
                    ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu,temperature.gpu,power.draw", "--format=csv,noheader,nounits"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                ).stdout.split(",")
                used, free, _ = ram()
                self.rows.append(
                    (
                        float(gpu[0]) / 1024,
                        float(gpu[1]),
                        float(gpu[2]),
                        used,
                        free,
                        float(gpu[3]) if gpu[3].strip().replace(".", "").isdigit() else 0,
                    )
                )
            except Exception:
                pass
            self.stop.wait(2)

    def summary(self):
        self.stop.set()
        if not self.rows:
            return {}
        col = list(zip(*self.rows))
        return {
            "vram_gb": round(max(col[0]), 1),
            "gpu_uso": round(sum(col[1]) / len(col[1])),
            "gpu_temp": max(col[2]),
            "ram_usata_gb": round(max(col[3]), 1),
            "free_ram_min_gb": round(min(col[4]), 1),
            "watt": round(max(col[5])),
        }


def post(path, body, timeout):
    return urlopen(Request(BASE + path, json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=timeout)


def corpus_tokens(wanted):
    """Real and varied tokens (code and documents), kept aside so they are not rebuilt."""
    cache = OUT / "tokens.json"
    tokens = json.loads(cache.read_text()) if cache.exists() else []
    if len(tokens) >= wanted:
        return tokens
    text, size = [], 0
    for path in sorted((ROOT / "web-deps").rglob("*.py")) + sorted(ROOT.glob("*.md")) + sorted((ROOT / "voice-deps").rglob("*.py")):
        part = path.read_text(encoding="utf-8", errors="ignore")
        text.append(part)
        size += len(part)
        if size > wanted * 5:
            break
    text = "\n".join(text)
    tokens = []
    for start in range(0, len(text), 200_000):
        with post("/tokenize", {"content": text[start : start + 200_000]}, 300) as response:
            tokens += json.load(response)["tokens"]
        if len(tokens) >= wanted:
            break
    cache.write_text(json.dumps(tokens))
    return tokens


class Server:
    def __init__(self, name, cfg):
        args = [
            str(SERVER),
            "-m",
            str(MODEL),
            "-ngl",
            "all",
            "--cpu-moe",
            "--moe-cache-mib",
            str(cfg.get("moe", 8192)),
            "--moe-cache-cpu-share",
            "0",
            "--load-mode",
            "none",
            "--lazy-mode",
            "off",
            "--threads",
            "12",
            "--threads-batch",
            "12",
            "--ctx-size",
            str(cfg["ctx"]),
            "--flash-attn",
            "on",
            "--cache-type-k",
            "q8_0",
            "--cache-type-v",
            "q8_0",
            "--fit",
            "off" if cfg.get("nofit") else "on",
            "--fit-target",
            "512",
            "--no-webui",
            "--parallel",
            str(cfg.get("parallel", 1)),
            "--cache-ram",
            "0",
            "--ctx-checkpoints",
            "0",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
        ]
        if cfg.get("mtp", True):
            args += ["--spec-type", "draft-mtp", "--spec-draft-model", str(DRAFT), "--spec-draft-ngl", "all", "--spec-draft-n-max", "4"]
        args += cfg.get("extra", [])
        self.log = OUT / f"{name}.log"
        self.handle = open(self.log, "wb")
        self.proc = subprocess.Popen(
            args, cwd=SERVER.parent, stdout=self.handle, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW
        )
        (OUT / "server.pid").write_text(str(self.proc.pid))

    def ready(self, limit=900):
        start = time.time()
        while time.time() - start < limit:
            if self.proc.poll() is not None:
                return False
            if ram()[1] < 1.0:
                return False
            try:
                with urlopen(BASE + "/health", timeout=3) as response:
                    if json.load(response).get("status") == "ok":
                        return round(time.time() - start)
            except OSError:
                pass
            time.sleep(2)
        return False

    def errors(self):
        lines = self.log.read_text(encoding="utf-8", errors="ignore").splitlines()
        bad = [l[-220:] for l in lines if any(w in l.lower() for w in ("error", "failed", "out of memory", "unable", "cudamalloc"))]
        return (bad or [l[-220:] for l in lines])[:6]

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(60)
        self.handle.close()
        time.sleep(5)


def session(index, prompt, gen, out, limit):
    result = out[index]
    body = {
        "prompt": prompt,
        "n_predict": gen,
        "ignore_eos": True,
        "stream": True,
        "cache_prompt": False,
        "temperature": 0.7,
        "timings_per_token": False,
    }
    try:
        result["start"] = time.time()
        with post("/completion", body, limit) as response:
            for line in response:
                if not line.startswith(b"data: "):
                    continue
                event = json.loads(line[6:])
                now = time.time()
                if event.get("error"):
                    raise RuntimeError(str(event["error"])[:200])
                if event.get("content"):
                    result.setdefault("first", now)
                    result["last"] = now
                if event.get("stop"):
                    result["timings"] = event.get("timings", {})
                    result["last"] = now
    except Exception as exc:
        detail = exc.read()[:200].decode("utf-8", "ignore") if hasattr(exc, "read") else ""
        result["error"] = f"{exc} {detail}"[:250]


def measure(users, length, gen, tokens, limit):
    out = [{} for _ in range(users)]
    prompts = []
    for i in range(users):
        offset = (i * 7919 + 101) % max(1, len(tokens) - length)
        prompts.append([tokens[0], 1000 + i, 2000 + i] + tokens[offset : offset + max(1, length - 3)])
    sampler, begin = Sampler(), time.time()
    threads = [threading.Thread(target=session, args=(i, prompts[i], gen, out, limit), daemon=True) for i in range(users)]
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        time.sleep(1)
        if ram()[1] < 0.6 or time.time() - begin > limit:
            break
    total = time.time() - begin
    good = [r for r in out if r.get("timings") and "error" not in r]
    row = {
        "riuscite": len(good),
        "errors": sorted({r["error"] for r in out if "error" in r})[:3],
        "secondi": round(total, 1),
        **sampler.summary(),
    }
    if good:

        def stats(values):
            return {"min": round(min(values), 2), "media": round(sum(values) / len(values), 2), "max": round(max(values), 2)}

        made = [r["timings"].get("predicted_n", 0) for r in good]
        # Speed seen by each user: from the first to the last token.
        row["tok_s"] = stats([(n - 1) / max(r["last"] - r["first"], 1e-3) for r, n in zip(good, made)])
        row["primo_token_s"] = stats([r["first"] - r["start"] for r in good])
        row["total_tok_s"] = round(sum(made) / max(max(r["last"] for r in good) - min(r["first"] for r in good), 1e-3), 1)
        row["prefill_tok_s"] = round(
            sum(r["timings"].get("prompt_n", 0) for r in good) / max(max(r["first"] for r in good) - min(r["start"] for r in good), 1e-3)
        )
        row["prompt_token"] = good[0]["timings"].get("prompt_n")
        row["mtp"] = [sum(r["timings"].get("draft_n_accepted", 0) for r in good), sum(r["timings"].get("draft_n", 0) for r in good)]
    return row


def main(name, plan):
    OUT.mkdir(parents=True, exist_ok=True)
    results = OUT / f"{name}.jsonl"

    def record(row):
        with open(results, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)

    for number, block in enumerate(json.loads(Path(plan).read_text())):
        cfg = block["server"]
        server = Server(f"{name}-{number}", cfg)
        try:
            loaded = server.ready()
            if loaded is False:
                record({"server": cfg, "start": "failed", "free_ram_gb": round(ram()[1], 1), "errors": server.errors()})
                continue
            record({"server": cfg, "start": "ok", "load_s": loaded, "free_ram_gb": round(ram()[1], 1)})
            need = max((r["prompt"] for r in block["runs"]), default=0)
            tokens = corpus_tokens(min(need * 2 + 20000, 1_200_000)) if need else []
            for run in block["runs"]:
                if server.proc.poll() is not None:
                    record({"server": cfg, "run": run, "errors": ["server died"] + server.errors()})
                    break
                row = measure(run["users"], run["prompt"], run.get("gen", 256), tokens, run.get("limit", 1800))
                record({"server": cfg, "run": run, **row})
                if row["riuscite"] < run["users"]:
                    break
        finally:
            server.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
