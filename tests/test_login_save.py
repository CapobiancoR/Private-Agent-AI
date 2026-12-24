import json
import tempfile
import unittest
from pathlib import Path

import coding_api
import modes
import vault


class LoginSaveTest(unittest.TestCase):
    def test_label_and_details_hide_password(self):
        state = {"input": {"name": "Apple", "site": "apple.com", "username": "a@b.it", "password": "s3cret!!"}}
        self.assertNotIn("s3cret", coding_api.tool_label(state))
        request = {"action": "web_login_save", "source": {"id": "c1"}}
        messages = [{"content": [{"type": "tool", "id": "c1", "state": state}]}]
        details = " ".join(coding_api.approval_details(request, messages))
        self.assertIn("apple.com", details)
        self.assertNotIn("s3cret", details)

    def test_never_auto_approved(self):
        for mode in modes.MODES:
            self.assertIsNone(modes.decide(mode, "web_login_save", ["*"], {"site": "apple.com"}, "C:\\p"))

    def test_vault_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            vault.VAULT = Path(folder) / "vault.dat"
            vault.save("Apple", "https://www.apple.com/login", "a@b.it", "pw1234")
            self.assertEqual(vault.find("apple")["site"], "apple.com")
            self.assertNotIn("password", json.dumps(vault.public()))


if __name__ == "__main__":
    unittest.main()
