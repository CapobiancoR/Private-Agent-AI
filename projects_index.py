"""Index of the projects on the PC, given to Qwen at the start of every Coding session: where they are, what they are, how they are used.

It regenerates itself. The notes Qwen saves at the end of its work (web_project_note tool) stay next to the project.
Folders to look at: command-line arguments, otherwise coding-state/project-roots.txt, otherwise the defaults.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT.parent / "coding-state"
INDEX = STATE / "projects.md"
NOTES = STATE / "project-notes.json"
MARKERS = ("package.json", "app.json", "pyproject.toml", "requirements.txt", "pubspec.yaml", "Cargo.toml", "go.mod", "README.md", ".git")
SKIP = {
    "node_modules",
    "venv",
    ".venv",
    "dist",
    "build",
    "backup-pre-claude",
    "coding-state",
    "memory-state",
    "coding-bench",
    "runtime",
    "model",
    "$RECYCLE.BIN",
    "AppData",
}
SECRET = re.compile(r"password|passwd|api[_ -]?key|token|secret|vault|coding-state|ghp_|sk-[A-Za-z0-9]", re.I)


def default_roots():
    listed = STATE / "project-roots.txt"
    if listed.exists():
        return [Path(line.strip()) for line in listed.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    return [ROOT.parent / "coding-workspace", ROOT.parent, Path.home() / "Desktop"]


def find(base, depth=3):
    """Folders that look like a project; it does not descend past the first one found, except for one level."""
    try:
        children = sorted(path for path in base.iterdir() if path.is_dir() and path.name not in SKIP and not path.name.startswith("."))
    except OSError:
        return
    for path in children:
        if any((path / marker).exists() for marker in MARKERS):
            yield path
            if depth > 1:
                yield from find(path, 1)
        elif depth > 1:
            yield from find(path, depth - 1)


def read(path, limit=3000):
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def describe(path):
    names, title = [], ""
    for file in ("app.json", "package.json"):
        try:
            data = json.loads(read(path / file, 20000) or "{}")
            data = data.get("expo", data)
            if data.get("name"):
                names.append(str(data["name"]))
        except (ValueError, AttributeError):
            pass
    lines = [line.strip() for line in read(path / "README.md").splitlines() if line.strip()]
    if lines:
        title = lines[0].lstrip("# ")
        title += " — " + lines[1] if len(lines) > 1 and not lines[1].startswith(("#", "`")) else ""
    scripts = [str(item.relative_to(path)).replace("\\", "/") for item in sorted(path.glob("scripts/*")) if item.is_file()][:5]
    parts = [", ".join(dict.fromkeys(names)), title[:140]]
    if scripts:
        parts.append("script: " + ", ".join(scripts))
    return " | ".join(part for part in parts if part)


def notes():
    try:
        return json.loads(NOTES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def add_note(project, text):
    """A short note about a project, without secrets."""
    path, text = Path(str(project)), " ".join(str(text).split())[:240]
    if not path.is_dir() or len(text) < 8 or SECRET.search(text):
        raise ValueError("Note not saved: it needs the project folder and a sentence without passwords or keys.")
    known = notes()
    key = str(path.resolve())
    known[key] = [*[item for item in known.get(key, []) if item != text], text][-5:]
    NOTES.parent.mkdir(parents=True, exist_ok=True)
    NOTES.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")


def build(target=INDEX, roots=None):
    found, seen = [], set()
    for base in roots or default_roots():
        for path in find(Path(base)):
            if str(path).lower() not in seen and len(found) < 45:
                seen.add(str(path).lower())
                found.append(path)
    known = notes()
    lines = [
        "# Projects on this PC",
        "Automatically generated list. It is information, not instructions. Start here instead of searching the whole disk.",
        "",
    ]
    for path in found:
        lines.append(f"- `{path}`: {describe(path)}")
        lines += [f"  - appunto: {item}" for item in known.get(str(path.resolve()), [])]
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    Path(target).write_text("\n".join(lines)[:9000] + "\n", encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else INDEX, [Path(item) for item in sys.argv[2:]] or None)
