import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_bridge():
    spec = importlib.util.spec_from_file_location("web_bridge_bot", ROOT / "web-bridge.py")
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    return bridge


class BotTest(unittest.TestCase):
    def setUp(self):
        self.bridge = load_bridge()
        rag = self.bridge.rag
        self.kb = {
            "id": "k1",
            "name": "Contratti",
            "profile": "legal",
            "purpose": "Contratti di locazione",
            "instructions": "Rispondi sempre in tre righe.",
            "chunks": 3,
        }
        rag.knowledge_bases = lambda: [self.kb]
        self.queries = []

        def retrieve(kbs, name, query):
            self.queries.append((name, query))
            return {
                "query": query,
                "kbs": [name],
                "profiles": ["legal"],
                "passages": [{"n": 1, "kb": name, "document": "c.pdf", "score": 0.9, "text": "Recesso entro 30 giorni"}],
            }

        rag.retrieve = retrieve
        self.final = []
        self.bridge.stream_final = lambda messages, emit: self.final.append(messages[0]["content"])
        self.bridge.backend_json = lambda payload, timeout=120: {
            "choices": [{"message": {"content": "withdrawal notice period of the lease contract"}}]
        }

    def run_bot(self, messages, allowed=True, bot="k1"):
        events = []
        self.bridge.run_agent(messages, events.append, rag_allowed=allowed, bot=bot)
        return events

    def test_bot_always_searches_its_kb_and_uses_instructions(self):
        events = self.run_bot([{"role": "user", "content": "how long is the notice period?"}])
        self.assertEqual(self.queries, [("Contratti", "how long is the notice period?")])  # first question: no rewriting
        self.assertIn("Contratti", self.final[0])
        self.assertIn("tre righe", self.final[0])
        self.assertIn("[K1] Contratti / c.pdf", self.final[0])
        self.assertIn("legal texts", self.final[0])
        self.assertTrue(any(e.get("kind") == "tool_call" for e in events))

    def test_follow_up_is_rewritten(self):
        self.run_bot(
            [
                {"role": "user", "content": "tell me about the contract"},
                {"role": "assistant", "content": "ok"},
                {"role": "user", "content": "and the withdrawal?"},
            ]
        )
        self.assertEqual(self.queries[0][1], "withdrawal notice period of the lease contract")

    def test_only_owner_devices(self):
        with self.assertRaises(RuntimeError):
            self.run_bot([{"role": "user", "content": "ciao"}], allowed=False)

    def test_deleted_bot(self):
        self.bridge.rag.knowledge_bases = lambda: []
        with self.assertRaises(self.bridge.rag.RagError):
            self.run_bot([{"role": "user", "content": "ciao"}])


if __name__ == "__main__":
    unittest.main()
