import base64
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rag  # noqa: E402
import rag_profiles  # noqa: E402


class FakeIndex:
    """Sostituisce txtai: stessa interfaccia, punteggio = parole in comune (niente modelli da scaricare)."""

    def __init__(self):
        self.rows = {}

    def count(self):
        return len(self.rows)

    def index(self, rows):
        self.rows = {}
        self.upsert(rows)

    def upsert(self, rows):
        for key, data, _ in rows:
            self.rows[key] = data

    def delete(self, keys):
        for key in keys:
            self.rows.pop(key, None)

    def search(self, query, limit, weights=0.5):
        words = set(query.lower().split())
        hits = [
            {"text": d["text"], "doc": d["doc"], "score": len(words & set(d["text"].lower().split())) / len(words)}
            for d in self.rows.values()
        ]
        return sorted(hits, key=lambda h: h["score"], reverse=True)[:limit]

    def save(self, folder):
        Path(folder).mkdir(parents=True, exist_ok=True)

    def load(self, folder):
        pass


class RagTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        rag.STORE = Path(self.tmp.name) / "rag.bin"
        rag._index_cache.clear()
        rag._new_index = FakeIndex

    def tearDown(self):
        self.tmp.cleanup()

    def test_flow(self):
        self.assertEqual(rag.usable(), [])  # no KB: the tool does not appear
        kb_id = rag.create_kb("Contratti", "legal", "Contratti di locazione e fornitura")
        self.assertEqual(rag.usable(), [])  # KB still without documents
        text = "Art. 5 withdrawal\n\nWithdrawal must be notified within 30 days by registered letter.\n\nOther text about the monthly rent."
        rag.handle({"action": "upload", "id": kb_id, "name": "contratto.txt", "data": base64.b64encode(text.encode()).decode()})
        rag.wait()
        with self.assertRaises(rag.RagError):
            rag.upload(kb_id, "virus.exe", b"x")
        self.assertEqual(rag.documents(kb_id)[0]["run"], "DONE")
        kbs = rag.usable()
        self.assertEqual([(k["name"], k["profile"]) for k in kbs], [("Contratti", "legal")])
        spec = rag.tool(kbs)["function"]
        self.assertEqual(spec["parameters"]["properties"]["kb"]["enum"], ["Contratti", "*"])
        self.assertIn("Contratti di locazione", spec["description"])
        result = rag.retrieve(kbs, "Contratti", "withdrawal within 30 days")
        self.assertIn("ithdrawal", result["passages"][0]["text"])
        prompt = rag.prompt(result)
        self.assertIn("[K1] Contratti / contratto.txt", prompt)
        self.assertIn("legal texts", prompt)
        state = rag.handle({"kb": kb_id})
        self.assertTrue(state["online"] and state["has_key"])
        self.assertEqual(state["documents"][0]["name"], "contratto.txt")
        doc = rag.documents(kb_id)[0]["id"]
        rag.delete_document(kb_id, doc)
        self.assertEqual(rag.usable(), [])
        rag.delete_kb(kb_id)
        self.assertEqual(rag.knowledge_bases(), [])

    def test_failed_document_and_duplicates(self):
        kb_id = rag.create_kb("Note", "general")
        with self.assertRaises(rag.RagError):
            rag.create_kb("note", "general")
        rag.upload(kb_id, "vuoto.txt", b"   \n  ")
        rag.wait()
        self.assertEqual(rag.documents(kb_id)[0]["run"], "FAIL")
        self.assertEqual(rag.knowledge_bases()[0]["failed"], 1)

    def test_unknown_profile_and_bad_id(self):
        with self.assertRaises(rag.RagError):
            rag.create_kb("x", "inesistente")
        with self.assertRaises(rag.RagError):
            rag.documents("../etc")

    def test_profiles_complete(self):
        for key, p in rag_profiles.PROFILES.items():
            self.assertTrue({"name", "parser", "when", "agent", "retrieval", "chunk", "tokens"} <= set(p), key)
        self.assertEqual(rag_profiles.profile_for(None, "laws"), "legal")


if __name__ == "__main__":
    unittest.main()
