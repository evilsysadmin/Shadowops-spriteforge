"""Best-effort ComfyUI WebSocket telemetry. History remains authoritative."""
from collections import OrderedDict
import json
import logging
from threading import Event, Lock, Thread
from urllib.parse import urlsplit, urlunsplit, urlencode
from uuid import UUID, uuid4

from websockets.sync.client import connect

log = logging.getLogger(__name__)

class LiveProgress:
    def __init__(self, base_url):
        self.client_id = str(uuid4())
        parts = urlsplit(base_url)
        self.url = urlunsplit(("wss" if parts.scheme == "https" else "ws",
                              parts.netloc, parts.path.rstrip("/") + "/ws",
                              urlencode({"clientId": self.client_id}), ""))
        self.lock = Lock()
        self.stop_event = Event()
        self.thread = None
        self.connected = False
        self.items = OrderedDict()

    def ingest(self, raw):
        if not isinstance(raw, str):
            return
        try:
            message = json.loads(raw)
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        kind, data = message.get("type"), message.get("data")
        if not isinstance(data, dict):
            return
        try:
            pid = str(UUID(data["prompt_id"]))
        except (KeyError, ValueError, TypeError, AttributeError):
            return
        if kind == "executing":
            node = data.get("node")
            if node is None:
                item = {"phase": "finishing"}
            elif isinstance(node, (str, int)):
                item = {"phase": "node", "node": str(node)[:64]}
            else:
                return
        elif kind == "progress":
            value, maximum = data.get("value"), data.get("max")
            if type(value) is not int or type(maximum) is not int or not 0 <= value <= maximum <= 100000 or maximum == 0:
                return
            node = data.get("node")
            # Do not guess which node emitted progress.
            if not isinstance(node, (str, int)):
                return
            item = {"phase": "progress", "node": str(node)[:64], "value": value, "max": maximum}
        elif kind == "execution_start":
            item = {"phase": "starting"}
        elif kind in ("execution_success", "execution_error", "execution_interrupted"):
            item = {"phase": "finishing"}
        else:
            return
        with self.lock:
            self.items[pid] = item
            self.items.move_to_end(pid)
            while len(self.items) > 256:
                self.items.popitem(last=False)

    def snapshot(self, pid):
        with self.lock:
            if not self.connected:
                return None
            return dict(self.items[pid]) if pid in self.items else None

    def start(self):
        if self.thread is not None and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = Thread(target=self.run, name="comfy-telemetry", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=8)

    def run(self):
        while not self.stop_event.is_set():
            try:
                with connect(self.url, open_timeout=4, close_timeout=1,
                             max_size=2*1024*1024, proxy=None) as socket:
                    with self.lock:
                        self.connected = True
                    while not self.stop_event.is_set():
                        try:
                            self.ingest(socket.recv(timeout=1))
                        except TimeoutError:
                            continue
            except Exception as exc:
                log.debug("ComfyUI telemetry disconnected: %s", type(exc).__name__)
            finally:
                with self.lock:
                    self.connected = False
                    self.items.clear()
            self.stop_event.wait(3)
