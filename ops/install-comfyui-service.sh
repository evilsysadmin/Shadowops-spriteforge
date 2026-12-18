#!/usr/bin/env bash
# Install as the regular GPU-host user. Never run with sudo.
set -euo pipefail
if [[ $EUID -eq 0 ]]; then
  echo "Run this as your regular user, not root." >&2
  exit 1
fi
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
comfy="$HOME/ai/ComfyUI"
if [[ ! -x "$comfy/.venv/bin/python" || ! -f "$comfy/main.py" ]]; then
  echo "Expected existing ComfyUI installation at $comfy with .venv." >&2
  exit 1
fi
install -d -m 700 "$HOME/.config/systemd/user" "$HOME/.config/spriteforge"
unit="$HOME/.config/systemd/user/comfyui.service"
env="$HOME/.config/spriteforge/comfyui.env"
if [[ -e "$unit" ]] && ! cmp -s "$root/systemd/comfyui.service" "$unit"; then
  echo "Existing customized service detected. Review $unit before replacing." >&2
  exit 1
fi
install -m 644 "$root/systemd/comfyui.service" "$unit"
if [[ ! -e "$env" ]]; then
  (umask 077; set -o noclobber; printf 'COMFYUI_LISTEN=127.0.0.1\nCOMFYUI_PORT=8188\n' > "$env")
fi
systemctl --user daemon-reload
systemctl --user enable comfyui.service
printf 'Installed and enabled. Review %s, stop any manual instance, then run:\n' "$env"
printf '  systemctl --user start comfyui.service\n  journalctl --user -u comfyui.service -f\n'
