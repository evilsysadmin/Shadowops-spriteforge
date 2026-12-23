import json
import unittest
from uuid import uuid4

from live_progress import LiveProgress

class LiveProgressTest(unittest.TestCase):
    def setUp(self):
        self.live = LiveProgress("http://127.0.0.1:8188")
        self.live.connected = True
        self.pid = str(uuid4())
    def send(self, kind, **data):
        self.live.ingest(json.dumps({"type": kind, "data": {"prompt_id": self.pid, **data}}))
    def test_progress_and_isolation(self):
        self.send("execution_start")
        self.assertEqual(self.live.snapshot(self.pid), {"phase":"starting"})
        self.send("executing", node="3")
        self.send("progress", node="3", value=14, max=30)
        self.assertEqual(self.live.snapshot(self.pid), {"phase":"progress","node":"3","value":14,"max":30})
        self.assertIsNone(self.live.snapshot(str(uuid4())))
        self.send("executing", node="8")
        self.assertEqual(self.live.snapshot(self.pid), {"phase":"node","node":"8"})
        self.send("execution_success")
        self.assertEqual(self.live.snapshot(self.pid), {"phase":"finishing"})
        self.live.connected = False
        self.assertIsNone(self.live.snapshot(self.pid))
    def test_invalid_events(self):
        self.send("progress", node="3", value=31, max=30)
        self.send("progress", value=3, max=30)
        self.live.ingest("not json")
        self.live.ingest(b"preview")
        self.assertIsNone(self.live.snapshot(self.pid))
    def test_url(self):
        self.assertTrue(self.live.url.startswith("ws://127.0.0.1:8188/ws?clientId="))
    def test_bounded_storage(self):
        for i in range(300):
            self.live.ingest(json.dumps({"type":"execution_start","data":{"prompt_id":str(uuid4())}}))
        self.assertEqual(len(self.live.items), 256)
