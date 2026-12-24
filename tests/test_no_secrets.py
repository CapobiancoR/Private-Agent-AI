"""The user's credentials and data stay on their machine: never in the repo."""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_ONLY = [
    ".env.local",
    "ios-client/.env.local",
    "coding-state/vault.dat",
    "coding-state/app.pass",
    "chat-state/push.json",
    "chat-state/devices.json",
    "rag.bin",
    "rag-data/kb/index.db",
    "AuthKey_ABC123.p8",
    "cert.pem",
]
PRIVATE = re.compile(r"tail[0-9a-f]{6}\.ts\.net|-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9]{32,}")


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


@unittest.skipUnless(git("rev-parse", "--git-dir").returncode == 0, "not a git copy")
class NoSecretsTest(unittest.TestCase):
    def test_local_files_are_ignored(self):
        for name in LOCAL_ONLY:
            with self.subTest(name=name):
                self.assertEqual(git("check-ignore", "-q", name).returncode, 0, f"{name} is not in .gitignore")

    def test_vault_lives_outside_the_repository(self):
        import vault

        self.assertNotIn(ROOT, vault.VAULT.parents)

    def test_no_tracked_secret_files(self):
        tracked = git("ls-files").stdout.splitlines()
        bad = [
            f
            for f in tracked
            if re.search(
                r"(^|/)(\.env(\.local)?|vault\.dat|app\.pass|push\.json|devices\.json|rag\.bin)$|\.(p8|p12|pem|key|jks|mobileprovision)$", f
            )
        ]
        self.assertEqual(bad, [])

    def test_no_private_values_in_tracked_text(self):
        for name in git("ls-files").stdout.splitlines():
            path = ROOT / name
            if not path.is_file() or path.suffix in {".png", ".gif", ".jpg"} or name.endswith("package-lock.json"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            with self.subTest(name=name):
                self.assertIsNone(PRIVATE.search(text), f"valore privato in {name}")


if __name__ == "__main__":
    unittest.main()
