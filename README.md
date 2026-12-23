# ShadowOps Sprite Forge

Local-first image generation workstation. A small FastAPI adapter and native browser UI hide the ComfyUI graph editor. No Node build, no GPU dependencies on the client, no cloud services.

## Start

Run on the workstation (e.g. a laptop) while ComfyUI runs on a separate GPU host. Set the actual LAN address of the GPU host in an untracked .env file:

```sh
cp .env.example .env
# Edit COMFYUI_URL to your actual ComfyUI URL
docker compose up -d --build
```

Open http://localhost:8080. Or run natively:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export COMFYUI_URL=http://192.168.1.100:8188 # replace
uvicorn forge:create_app --factory --host 127.0.0.1 --port 8080
```

## Optional LAN worker mode

For a separate control plane such as Local IA Arena on the L14, run Sprite
Forge on the MSI and set `FORGE_BIND_IP` in the existing untracked `.env`
to the MSI's specific private LAN IPv4 address (example: 192.168.1.50).

```sh
# Keep your existing COMFYUI_URL and other settings.
FORGE_BIND_IP=192.168.1.50 docker compose up -d --build
# From the L14:
curl -fsS http://192.168.1.50:8080/api/engine
```

The default is still 127.0.0.1. For native Uvicorn, likewise replace
`--host 127.0.0.1` with the exact MSI private IP. Do not bind to 0.0.0.0.
No authentication or TLS is added by this option. Limit TCP 8080 to your
trusted control plane in the host firewall, including Docker forwarding
rules when using Compose, and confirm other hosts cannot access it. Never
publish it to the internet. Prefer SSH forwarding if the LAN is not trusted.
ComfyUI itself does not need to be exposed to the control plane.

## GPU host service

See [ComfyUI under systemd (Nobara)](docs/comfyui-systemd.md) to install a user service using your existing virtual environment, configure a restricted LAN binding, and optionally start it at boot.

## Scope

- Discover checkpoints from ComfyUI, positive/negative prompt, dimensions, 1–8 images.
- SDXL-compatible native seven-node graph; one queue submission per image.
- Optional sampler, scheduler, CFG, steps and seed.
- SQLite records exact prompt, graph, seed and state; gallery can reuse settings and download PNG/graph.
- Images remain on ComfyUI; history is not a backup of the files.
- Only a configured upstream URL is used. No arbitrary graph execution exposed. Loopback-only by default; optional explicit private LAN binding, no public exposure or authentication. ComfyUI itself should be restricted to trusted hosts (or SSH tunnel). Do not expose either service to the internet.
- Generation activity per job: polling /queue and /history distinguishes queued/running/completed jobs and persists supported execution events, error summaries and measured engine duration when timestamps are present. This is not a full log stream or step percentage. Unknown submissions are never retried automatically. For complete GPU-host logs use the ComfyUI user journal (see GPU host service guide).
- One server process; do not run multiple workers against this DB.
- Non-destructive WebP export from each completed job: configurable canvas (default 480×256), alpha trim, fit without distortion, horizontal flip and optional flat-background color removal. The tolerance samples the top-left pixel and clears only edge-connected matching pixels. Complex backgrounds need a separate segmentation tool; review the preview. Original stays on ComfyUI.
- Next: image-reference workflows, semantic background removal, presets, local artifact registry.

## Development

```sh
python -m unittest discover -s tests -v
```

Tests simulate the ComfyUI API; they do not prove compatibility with your actual GPU or model.

Live generation telemetry uses one reconnecting ComfyUI WebSocket per Forge process, with a matching client ID in new submissions. The UI displays real node/step counters when available, never extrapolated whole-job percentages. Polling history remains authoritative, so generations still work without WebSocket support. Live counters are transient; completion events persist in SQLite. Older jobs may lack telemetry. See the [ComfyUI WebSocket API example](https://github.com/Comfy-Org/ComfyUI/blob/master/script_examples/websockets_api_example.py).
