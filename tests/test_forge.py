import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from forge import create_app

class FakeEngine:
    def __init__(self):
        self.sent = {}
        self.fail = False
    def models(self):
        return ["sdxl.safetensors"]
    def submit(self, graph):
        if self.fail:
            raise httpx.ReadTimeout("timeout")
        pid = str(uuid4())
        self.sent[pid] = graph
        return pid
    def get(self, path):
        pid = path.rsplit("/", 1)[-1]
        return {pid: {"status": {"completed": True}, "outputs": {"9": {"images": [
            {"filename": "test.png", "subfolder": "SpriteForge", "type": "output"}
        ]}}}}
    def image(self, metadata):
        return b"mock-png", "image/png"

class ForgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "db.sqlite"
        self.engine = FakeEngine()
        self.client = TestClient(create_app(self.engine, self.path))
        self.params = {"model": "sdxl.safetensors", "prompt": "weathered metal", "count": 2, "seed": 10}
    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()
    def submit(self, **changes):
        return self.client.post("/api/jobs", json=self.params | changes, headers={"X-Forge-Request": "1"})
    def test_batch_and_persistence(self):
        response = self.submit()
        self.assertEqual(response.status_code, 201)
        jobs = response.json()["jobs"]
        self.assertEqual(len(jobs), 2)
        self.assertEqual([j["params"]["seed"] for j in jobs], [10, 11])
        self.assertEqual(len(self.engine.sent), 2)
        for job in jobs:
            graph = self.engine.sent[job["prompt_id"]]
            self.assertEqual(graph["5"]["inputs"]["batch_size"], 1)
            self.assertEqual(graph["6"]["inputs"]["text"], "weathered metal")
            self.assertEqual(len(graph), 7)
            base = "/api/jobs/" + job["id"]
            self.assertEqual(self.client.get(base).json()["state"], "done")
            self.assertEqual(self.client.get(base + "/image").content, b"mock-png")
            self.assertEqual(self.client.get(base + "/workflow").json(), graph)
        with TestClient(create_app(self.engine, self.path)) as restored:
            self.assertEqual(len(restored.get("/api/jobs").json()), 2)
    def test_limits_and_origin(self):
        self.assertEqual(self.submit(count=9).status_code, 422)
        self.assertEqual(self.submit(width=1536,height=1536).status_code, 422)
        self.assertEqual(self.submit(model="missing").status_code, 422)
        self.assertEqual(self.client.post("/api/jobs",json=self.params).status_code,403)
        self.assertEqual(self.client.post("/api/jobs",json=self.params,headers={"X-Forge-Request":"1","Origin":"https://external.test"}).status_code,403)
        self.assertEqual(self.client.get("/",headers={"Host":"external.test"}).status_code,403)
        self.assertFalse(self.engine.sent)
    def test_export_route(self):
        from io import BytesIO
        from PIL import Image
        data = BytesIO()
        Image.new("RGB", (64, 32), "red").save(data, format="PNG")
        self.engine.image = lambda metadata: (data.getvalue(), "image/png")
        job = self.submit(count=1).json()["jobs"][0]
        base = "/api/jobs/" + job["id"]
        self.assertEqual(self.client.get(base+"/export").status_code, 404)
        self.assertEqual(self.client.get(base).json()["state"], "done")
        result = self.client.get(base+"/export?width=480&height=256&flip=true")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["content-type"], "image/webp")
        with Image.open(BytesIO(result.content)) as out:
            self.assertEqual(out.size, (480, 256))
        self.assertEqual(self.client.get(base+"/export?width=4096").status_code, 422)
        self.assertEqual(self.client.get(base+"/export?tolerance=10").status_code, 422)
        self.assertEqual(self.client.get(base+"/image").content, data.getvalue())
    def test_uncertain_submission(self):
        self.engine.fail = True
        jobs = self.submit().json()["jobs"]
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["state"], "unknown")
        self.assertEqual(self.client.get("/api/jobs/"+jobs[0]["id"]).json()["state"], "unknown")
        self.assertFalse(self.engine.sent)

if __name__ == "__main__":
    unittest.main()
