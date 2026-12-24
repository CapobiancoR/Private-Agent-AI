"""Writes the benchmark plans: context scale (one user) and context x users matrix."""

import json
import sys
from pathlib import Path

Q4 = ["--cache-type-k", "q4_0", "--cache-type-v", "q4_0"]
# From fastest to most frugal: (name, KB per cache token, MiB for the experts, arguments)
CONFIGS = [
    ("q8 experts 8 GB", 13.0, 8192, []),
    ("q8 experts 4 GB", 13.0, 4096, []),
    ("q4 experts 4 GB", 6.8, 4096, Q4),
    ("q4 1 GB experts", 6.8, 1024, Q4),
    ("q4 experts 256 MB", 6.8, 256, Q4),
]


def vram_gb(total, users, kb, moe):
    """Estimate: weights and misc, cache, compute (grows with context), recurrent state per user, experts."""
    return 3.2 + total * kb / 2**20 + 0.1 + 4.4 * total / 2**20 + 0.072 * users + moe / 1024


def server(total, users, **more):
    for name, kb, moe, extra in CONFIGS:
        if vram_gb(total, users, kb, moe) <= 15.5:
            return {"ctx": total, "parallel": users, "mtp": False, "moe": moe, "extra": extra, "name": name, **more}
    return None


def main(folder):
    folder = Path(folder)
    matrix, excluded = [], []
    for context in (4096, 16384, 32768, 65536, 131072):
        for users in (1, 10, 20, 50):
            total = context * users
            cfg = server(total, users)
            if not cfg:
                excluded.append({"context": context, "users": users, "vram_estimate_gb": round(vram_gb(total, users, 6.8, 256), 1)})
                continue
            runs = [{"users": users, "prompt": min(2000, context - 600), "gen": 256, "kind": "typical", "context": context}]
            if total <= 850_000:
                runs.append({"users": users, "prompt": context - 600, "gen": 256, "kind": "full", "context": context, "limit": 3600})
            matrix.append({"server": cfg, "runs": runs})
    (folder / "matrix.json").write_text(json.dumps(matrix, indent=1))
    (folder / "esclusi.json").write_text(json.dumps(excluded, indent=1))

    one = lambda prompt, **k: {"users": 1, "prompt": prompt, "gen": 256, "limit": 7200, **k}
    ladder = [
        {
            "server": {"ctx": 1048576, "mtp": False, "moe": 1024, "extra": Q4, "name": "q4 1 GB experts"},
            "runs": [one(p) for p in (131072, 262144, 524288, 1040000)],
        },
        {
            "server": {"ctx": 135000, "mtp": False, "moe": 8192, "extra": [], "name": "q8 without MTP"},
            "runs": [one(p) for p in (1000, 32000, 131072)],
        },
        {
            "server": {"ctx": 135000, "mtp": True, "moe": 8192, "extra": [], "name": "q8 with MTP"},
            "runs": [one(p) for p in (1000, 32000, 131072)],
        },
    ]
    extra = [
        {
            "server": {"ctx": 81920, "parallel": users, "mtp": False, "moe": 8192, "extra": [], "name": "long generation"},
            "runs": [{"users": users, "prompt": 1000, "gen": 2048, "kind": "long", "limit": 3600}],
        }
        for users in (1, 10, 20)
    ] + [
        # Beyond VRAM: cache in the computer's RAM.
        {
            "server": {
                "ctx": 1310720,
                "parallel": 20,
                "mtp": False,
                "moe": 4096,
                "extra": Q4 + ["--no-kv-offload"],
                "name": "cache in RAM",
            },
            "runs": [{"users": 20, "prompt": 2000, "gen": 128, "kind": "typical", "context": 65536}],
        },
    ]
    (folder / "scala.json").write_text(json.dumps(ladder, indent=1))
    (folder / "extra.json").write_text(json.dumps(extra, indent=1))
    print("matrix", len(matrix), "cells; excluded", [(e["context"], e["users"]) for e in excluded])


if __name__ == "__main__":
    main(sys.argv[1])
