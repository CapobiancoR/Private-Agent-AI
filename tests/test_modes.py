import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import modes


def decide(mode, action, data, resources=("*",)):
    return modes.decide(mode, action, list(resources), data, "/home/u/p")


class Modes(unittest.TestCase):
    def test_automatic_modes_never_ask(self):
        for mode in ("auto", "libera"):
            for command in ("npm install", "curl https://example.com", "git push", "cat /etc/hosts", "python -c 1"):
                self.assertEqual(decide(mode, "shell", {"command": command}), "once", command)
            for action in ("web_browser_click", "web_browser_navigate", "external_directory", "read", "web_browser_file_upload"):
                self.assertEqual(decide(mode, action, {}), "once", action)

    def test_destructive_is_rejected_in_auto_only(self):
        for command in ("rm -rf /", "sudo apt remove x", "shutdown now", "git reset --hard", "dd if=/dev/zero of=/dev/sda"):
            self.assertEqual(decide("auto", "shell", {"command": command}), "reject", command)
            self.assertEqual(decide("libera", "shell", {"command": command}), "once", command)

    def test_secrets_rejected_without_asking(self):
        for mode in ("auto", "libera"):
            self.assertEqual(decide(mode, "shell", {"command": "cat ../coding-state/vault.dat"}), "reject")

    def test_manual_and_handoff_stay_yours(self):
        self.assertIsNone(decide("manuale", "shell", {"command": "ls"}))
        for mode in modes.MODES:
            self.assertIsNone(decide(mode, "web_ask_user", {}))

    def test_choice_applies_to_new_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            modes.FILE = Path(folder) / "modes.json"
            self.assertEqual(modes.get("a"), "manuale")
            modes.put("a", "libera")
            self.assertEqual(modes.get("new"), "libera")
            modes.put("a", "manuale")
            self.assertEqual(modes.get("a"), "manuale")


if __name__ == "__main__":
    unittest.main()
