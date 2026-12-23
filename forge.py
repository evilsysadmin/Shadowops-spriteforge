"""Local-first image workstation for native SDXL-compatible ComfyUI graphs."""
from contextlib import closing, asynccontextmanager
from live_progress import LiveProgress
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import sqlite3
from uuid import UUID, uuid4
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request, Query
from PIL import Image
from image_export import export_image as encode_export
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parent

class Generation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=250)
    prompt: str = Field(min_length=1, max_length=4000)
    negative: str = Field(default="", max_length=4000)
    width: int = Field(default=1216, ge=512, le=1536, multiple_of=64)
    height: int = Field(default=832, ge=512, le=1536, multiple_of=64)
    count: int = Field(default=1, ge=1, le=8)
    steps: int = Field(default=30, ge=1, le=50)
    cfg: float = Field(default=6, ge=1, le=12, allow_inf_nan=False)
    sampler: Literal["euler", "dpmpp_2m"] = "dpmpp_2m"
    scheduler: Literal["normal", "karras"] = "karras"
    seed: int | None = Field(default=None, ge=0, le=2**53-9)

    @model_validator(mode="after")
    def valid_canvas(self):
        if self.width * self.height > 1572864 or not self.prompt.strip():
            raise ValueError("Maximum 1.5 megapixels and nonempty prompt required")
        return self

def graph(g, seed, job_id):
    def node(kind, **inputs):
        return {"class_type": kind, "inputs": inputs}
    return {
        "4": node("CheckpointLoaderSimple", ckpt_name=g.model),
        "5": node("EmptyLatentImage", width=g.width, height=g.height, batch_size=1),
        "6": node("CLIPTextEncode", clip=["4", 1], text=g.prompt),
        "7": node("CLIPTextEncode", clip=["4", 1], text=g.negative),
        "3": node("KSampler", model=["4", 0], positive=["6", 0], negative=["7", 0],
                  latent_image=["5", 0], seed=seed, steps=g.steps, cfg=g.cfg,
                  sampler_name=g.sampler, scheduler=g.scheduler, denoise=1.0),
        "8": node("VAEDecode", samples=["3", 0], vae=["4", 2]),
        "9": node("SaveImage", images=["8", 0], filename_prefix="SpriteForge/" + job_id),
    }

class Engine:
    def __init__(self, url):
        self.url = url.rstrip("/")
        parsed = httpx.URL(self.url)
        if parsed.scheme not in ("http", "https") or not parsed.host or parsed.userinfo or parsed.query or parsed.fragment:
            raise ValueError("Invalid COMFYUI_URL")
        self.live = LiveProgress(self.url)

    def get(self, path, **params):
        with httpx.Client(timeout=5, trust_env=False) as client:
            response = client.get(self.url + path, params=params)
            response.raise_for_status()
            return response.json()

    def models(self):
        data = self.get("/object_info/CheckpointLoaderSimple")
        return data["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]

    def submit(self, workflow):
        with httpx.Client(timeout=15, trust_env=False) as client:
            response = client.post(self.url + "/prompt", json={"prompt": workflow, "client_id": self.live.client_id})
            response.raise_for_status()
            return str(UUID(response.json()["prompt_id"]))

    def image(self, metadata):
        with httpx.Client(timeout=15, trust_env=False) as client:
            with client.stream("GET", self.url + "/view", params=metadata) as response:
                response.raise_for_status()
                mime = response.headers.get("content-type", "").split(";")[0]
                if mime not in ("image/png", "image/jpeg", "image/webp"):
                    raise ValueError("Unexpected image type")
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > 32 * 1024 * 1024:
                        raise ValueError("Image too large")
                return bytes(data), mime

def history_activity(status, prompt_id):
    """Only documented execution events for this prompt; never raw queue payloads."""
    events = []
    kinds = {"execution_start", "execution_cached", "execution_success",
             "execution_error", "execution_interrupted"}
    messages = status.get("messages", [])
    if not isinstance(messages, list):
        return events
    for item in messages[:100]:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        kind, payload = item
        if not isinstance(kind, str) or kind not in kinds or not isinstance(payload, dict):
            continue
        if payload.get("prompt_id", prompt_id) != prompt_id:
            continue
        event = {"kind": kind}
        ts = payload.get("timestamp")
        if type(ts) is int and 0 < ts < 253402300800000:
            event["timestamp_ms"] = ts
        if kind == "execution_cached" and isinstance(payload.get("nodes"), list):
            event["cached_nodes"] = len(payload["nodes"])
        if kind == "execution_error":
            for key in ("node_id", "node_type", "exception_type", "exception_message"):
                value = payload.get(key)
                if isinstance(value, str):
                    event[key] = value[:1000]
        events.append(event)
    return events

def queue_running(queue, prompt_id):
    if not isinstance(queue, dict):
        return False
    rows = queue.get("queue_running", [])
    return isinstance(rows, list) and any(
        isinstance(row, (list, tuple)) and len(row) > 1 and row[1] == prompt_id
        for row in rows
    )

def execution_seconds(events):
    start = next((e.get("timestamp_ms") for e in events
                  if e["kind"] == "execution_start" and e.get("timestamp_ms")), None)
    end = next((e.get("timestamp_ms") for e in reversed(events)
                if e["kind"] in ("execution_success", "execution_error", "execution_interrupted")
                and e.get("timestamp_ms")), None)
    return round((end-start)/1000, 3) if start is not None and end is not None and end >= start else None

def create_app(engine=None, db_path=None):
    engine = engine or Engine(os.getenv("COMFYUI_URL", "http://127.0.0.1:8188"))
    db_path = Path(db_path or os.getenv("FORGE_DB", "data/forge.sqlite3"))
    db_path.parent.mkdir(parents=True, exist_ok=True)

    def db():
        conn = sqlite3.connect(db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    with closing(db()) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
          id TEXT PRIMARY KEY, created TEXT NOT NULL, params TEXT NOT NULL,
          workflow TEXT NOT NULL, state TEXT NOT NULL, prompt_id TEXT,
          image TEXT, error TEXT)""")
        if "activity" not in {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}:
            conn.execute("ALTER TABLE jobs ADD COLUMN activity TEXT NOT NULL DEFAULT '[]'")
        conn.execute("UPDATE jobs SET state='unknown', error='Interrupted submission; inspect ComfyUI queue before retrying' WHERE state='submitting'")

    def update(job_id, state, prompt_id=None, image=None, error=None, activity=None, active_only=False):
        with closing(db()) as conn, conn:
            condition = " AND state IN ('queued','running')" if active_only else ""
            conn.execute("UPDATE jobs SET state=?, prompt_id=COALESCE(?,prompt_id), image=COALESCE(?,image), error=?, activity=COALESCE(?,activity) WHERE id=?" + condition,
                         (state, prompt_id, json.dumps(image) if image else None, error,
                          json.dumps(activity) if activity is not None else None, job_id))

    def read(job_id):
        with closing(db()) as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Job not found")
        return row

    def public(row):
        events = json.loads(row["activity"])
        return {k: row[k] for k in ("id", "created", "state", "prompt_id", "error")} | {
            "params": json.loads(row["params"]), "has_image": bool(row["image"]),
            "activity": events, "execution_seconds": execution_seconds(events),
            "live": live.snapshot(row["prompt_id"]) if live and row["state"] in ("queued", "running") else None}

    live = getattr(engine, "live", None)

    @asynccontextmanager
    async def lifespan(app):
        if live:
            live.start()
        try:
            yield
        finally:
            if live:
                live.stop()

    app = FastAPI(title="ShadowOps Sprite Forge", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.url.hostname not in ("localhost", "127.0.0.1", "::1", "testserver"):
            return Response(status_code=403)
        if request.method == "POST":
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return Response(status_code=403)
            if request.headers.get("x-forge-request") != "1":
                return Response(status_code=403)
            if not request.headers.get("content-type", "").startswith("application/json"):
                return Response(status_code=415)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'"
        return response

    @app.get("/")
    def index():
        return FileResponse(ROOT / "web/index.html")

    @app.get("/api/engine")
    def status():
        try:
            return {"online": True, "models": engine.models()}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {"online": False, "models": []}

    @app.post("/api/jobs", status_code=201)
    def create_jobs(g: Generation):
        try:
            if g.model not in engine.models():
                raise HTTPException(422, "Checkpoint not available on ComfyUI")
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise HTTPException(503, "Cannot read ComfyUI checkpoints")
        ids = []
        for i in range(g.count):
            job_id = str(uuid4())
            seed = secrets.randbelow(2**53) if g.seed is None else g.seed + i
            params = g.model_dump() | {"seed": seed, "count": 1}
            workflow = graph(g, seed, job_id)
            with closing(db()) as conn, conn:
                conn.execute("INSERT INTO jobs (id,created,params,workflow,state) VALUES (?,?,?,?,?)",
                             (job_id, datetime.now(timezone.utc).isoformat(), json.dumps(params),
                              json.dumps(workflow), "submitting"))
            ids.append(job_id)
            try:
                update(job_id, "queued", prompt_id=engine.submit(workflow))
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                update(job_id, "failed" if 400 <= code < 500 else "unknown",
                       error=f"ComfyUI HTTP {code}; batch stopped")
                break
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                update(job_id, "unknown", error="Submission unconfirmed; inspect ComfyUI queue before retrying")
                break
        return {"jobs": [public(read(i)) for i in ids], "requested": g.count}

    @app.get("/api/jobs")
    def jobs():
        with closing(db()) as conn:
            return [public(row) for row in conn.execute("SELECT * FROM jobs ORDER BY created DESC LIMIT 100")]

    @app.get("/api/jobs/{job_id}")
    def refresh(job_id: str):
        row = read(job_id)
        if row["state"] in ("queued", "running"):
            pid = row["prompt_id"]
            try:
                entry = engine.get("/history/" + pid).get(pid)
                if entry:
                    status = entry.get("status", {})
                    images = entry.get("outputs", {}).get("9", {}).get("images", [])
                    events = history_activity(status, pid)
                    if status.get("status_str") == "error" or any(e["kind"] == "execution_interrupted" for e in events):
                        update(job_id, "failed", error="ComfyUI execution failed or interrupted",
                               activity=events, active_only=True)
                    elif images:
                        image = images[0]
                        if image.get("type") == "output" and image.get("filename"):
                            update(job_id, "done", image={k: image.get(k, "") for k in ("filename", "subfolder", "type")},
                                   activity=events, active_only=True)
                        else:
                            update(job_id, "failed", error="Invalid output metadata", activity=events, active_only=True)
                    elif status.get("completed"):
                        update(job_id, "failed", error="No image in completed workflow", activity=events, active_only=True)
                elif row["state"] == "queued" and queue_running(engine.get("/queue"), pid):
                    update(job_id, "running", active_only=True)
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                pass
        return public(read(job_id))

    @app.get("/api/jobs/{job_id}/image")
    def get_image(job_id: str):
        row = read(job_id)
        if not row["image"]:
            raise HTTPException(404, "Image not ready")
        try:
            content, mime = engine.image(json.loads(row["image"]))
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "Image unavailable on ComfyUI")
        return Response(content, media_type=mime)

    @app.get("/api/jobs/{job_id}/export")
    def export_image(job_id: str, width: int = Query(480, ge=32, le=2048),
                     height: int = Query(256, ge=32, le=2048), flip: bool = False,
                     tolerance: int = Query(0, ge=0, le=80),
                     margin: int = Query(8, ge=0, le=128),
                     format: Literal["png", "webp"] = "webp"):
        row = read(job_id)
        if not row["image"]:
            raise HTTPException(404, "Image not ready")
        try:
            content, _ = engine.image(json.loads(row["image"]))
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "Image unavailable on ComfyUI")
        try:
            result = encode_export(content, width, height, flip=flip,
                                   tolerance=tolerance, margin=margin, format=format)
        except (ValueError, OSError, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "Cannot export image: " + str(exc))
        return Response(result, media_type="image/" + format)

    @app.get("/api/jobs/{job_id}/workflow")
    def get_workflow(job_id: str):
        return json.loads(read(job_id)["workflow"])

    app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")
    return app
