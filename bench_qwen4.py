import argparse
import csv
import json
import os
import re
import signal
import socket
import statistics
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNTIME = Path(os.environ.get("PA_RUNTIME_DIR") or Path(__file__).resolve().parent.parent / "runtime")
SERVER = RUNTIME / "llama-server.exe"
MODEL = ROOT / "model" / "Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf"
PROMPT = (
    "Explain in English, technically but clearly, how to design a cache system for Mixture of Experts models. "
    "Describe routing, temporal locality, PCIe transfers, hits and misses, host memory, VRAM and the trade-offs between latency and throughput. "
) * 5


def post_json(url, payload, timeout=3600):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def get_json(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.load(response)


def wait_ready(port, proc, logfile, timeout=1200):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"llama-server exited {proc.returncode}; see {logfile}")
        try:
            if get_json(f"http://127.0.0.1:{port}/health").get("status") == "ok":
                return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(2)
    raise TimeoutError(f"server did not become ready; see {logfile}")


def run_one(cache_mib, context, repeats, output_tokens, mtp=False):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    prefix = "mtp-" if mtp else ""
    log_path = ROOT / f"bench-{prefix}cache-{cache_mib}.log"
    args = [
        str(SERVER),
        "-m",
        str(MODEL),
        "-ngl",
        "all",
        "--cpu-moe",
        "--moe-cache-mib",
        str(cache_mib),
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
        str(context),
        "--flash-attn",
        "on",
        "--cache-type-k",
        "q8_0",
        "--cache-type-v",
        "q8_0",
        "--fit",
        "on",
        "--fit-target",
        "1024",
        "--no-webui",
        "--parallel",
        "1",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-lv",
        "4",
    ]
    if mtp:
        draft = ROOT / "model" / "mtp-Qwen4-35B-A3B-Q4_0.gguf"
        args.extend(["--spec-type", "draft-mtp", "--spec-draft-model", str(draft), "--spec-draft-ngl", "all", "--spec-draft-n-max", "4"])
    env = os.environ.copy()
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=env, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        try:
            print(f"Cache {cache_mib} MiB: loading model...", flush=True)
            wait_ready(port, proc, log_path)
            results = []
            for i in range(repeats + 1):
                result = post_json(
                    f"http://127.0.0.1:{port}/completion",
                    {
                        "prompt": PROMPT,
                        "n_predict": output_tokens,
                        "ignore_eos": True,
                        "cache_prompt": False,
                        "temperature": 0,
                        "seed": 1000 + i,
                    },
                )
                item = {"cache_mib": cache_mib, "run": i, **result.get("timings", {})}
                if i == 0:
                    item["smoke_reply"] = result.get("content", "").replace("\n", " ")[:160]
                    print(f"  smoke reply: {item['smoke_reply']}"[:190], flush=True)
                results.append(item)
                t = item.get("predicted_per_second", 0)
                label = "warm-up" if i == 0 else f"run {i}/{repeats}"
                print(f"  {label}: {t:.2f} tok/s", flush=True)
        finally:
            if proc.poll() is None:
                try:
                    proc.send_signal(signal.CTRL_BREAK_EVENT)
                    proc.wait(timeout=120)
                except Exception:
                    proc.kill()
                    proc.wait(timeout=15)
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    matches = re.findall(
        r"hits = (\d+), misses = (\d+)(?: \((\d+) on the CPU\))?, hit rate = ([0-9.]+)%, uploaded = ([0-9.]+) MiB", log_text
    )
    hits = sum(int(m[0]) for m in matches)
    misses = sum(int(m[1]) for m in matches)
    cpu = sum(int(m[2] or 0) for m in matches)
    uploaded = sum(float(m[4]) for m in matches)
    stats = {
        "cache_hits": hits,
        "cache_misses": misses,
        "cache_hit_rate": round(100 * hits / max(hits + misses, 1), 2),
        "cache_cpu_experts": cpu,
        "uploaded_mib": round(uploaded, 2),
    }
    for item in results:
        item.update(stats)
    print(f"  cache hit rate {stats['cache_hit_rate']:.1f}%; CPU experts {cpu}; uploaded {uploaded:.0f} MiB", flush=True)
    return results


def main():
    ap = argparse.ArgumentParser(description="Benchmark Qwen4 GGUF with MoE CPU share fixed at zero")
    ap.add_argument("--caches", nargs="+", type=int, default=[4096, 6144, 8192], help="MoE GPU cache sizes in MiB")
    ap.add_argument("--context", type=int, default=8192)
    ap.add_argument("--repeats", type=int, default=3, help="measured requests after one warm-up")
    ap.add_argument("--tokens", type=int, default=512, help="generated tokens per request")
    ap.add_argument("--mtp", action="store_true", help="test the Q4_0 MTP draft sidecar")
    args = ap.parse_args()
    if not SERVER.exists() or not MODEL.exists():
        raise SystemExit("Runtime or model not found; complete the setup/download before the benchmark.")
    if args.mtp and not (ROOT / "model" / "mtp-Qwen4-35B-A3B-Q4_0.gguf").exists():
        raise SystemExit("The MTP Q4_0 sidecar is missing.")
    rows = []
    suffix = "-mtp" if args.mtp else ""
    out = ROOT / f"benchmark-results{suffix}.json"
    for size in args.caches:
        rows.extend(run_one(size, args.context, args.repeats, args.tokens, args.mtp))
        out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    measured = [r for r in rows if r["run"] > 0]
    for size in args.caches:
        speeds = [r["predicted_per_second"] for r in measured if r["cache_mib"] == size]
        print(f"Cache {size} MiB: mediana {statistics.median(speeds):.2f} tok/s (min {min(speeds):.2f}, max {max(speeds):.2f})")
    with (ROOT / f"benchmark-results{suffix}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=sorted({k for r in measured for k in r}))
        writer.writeheader()
        writer.writerows(measured)
    print(f"Results written to {out}")


if __name__ == "__main__":
    main()
