# GPU host: ComfyUI under systemd (Nobara)

Use the existing installation at `~/ai/ComfyUI`, with its existing NVIDIA driver and Python virtual environment at `.venv`. The user unit runs without root, restarts on failure with a bounded retry rate, and writes logs to the user journal. It does not update or download models.

## Install on the GPU host

Clone or pull this repository on the MSI, then run:

```bash
bash ops/install-comfyui-service.sh
```

The installer intentionally does not start the service or kill a running manual process. It preserves the local environment file and refuses to overwrite a modified unit.

## Connect from another workstation

Default: loopback only. For a direct LAN connection, edit `~/.config/spriteforge/comfyui.env` and set `COMFYUI_LISTEN` to the GPU host's specific LAN IPv4 address (prefer this over 0.0.0.0). Keep port 8188 unless already occupied. Confirm that the address is stable and exists at startup. Restrict access with the host firewall to the trusted workstation address; do not expose ComfyUI to the internet. This service does not provide authentication. Alternatively keep loopback and use an SSH tunnel.

To allow direct access with firewalld, inspect the active zone and add a rule scoped to the client's actual IP; replace both placeholders:

```bash
sudo firewall-cmd --get-active-zones
sudo firewall-cmd --zone=ZONE --add-rich-rule='rule family="ipv4" source address="CLIENT_IP/32" port port="8188" protocol="tcp" accept'
```

After testing the connection, persist that specific rule with the same command plus `--permanent`. Do not add a blanket open port. If you already opened port 8188, review the existing rules. The unit installer never modifies the firewall.

## Start and verify

Stop the old foreground ComfyUI process normally (Ctrl+C in its terminal) before starting:

```bash
systemctl --user start comfyui.service
systemctl --user status comfyui.service
journalctl --user -u comfyui.service -f
```

From the client, verify the existing ComfyUI URL using `curl --fail --max-time 10 http://GPU_HOST:8188/system_stats` (substitute your actual address). Then generate one test image through Sprite Forge.

To keep the user manager running after logout and start it at boot, optionally enable linger:

```bash
sudo loginctl enable-linger "$USER"
```

GPU access before login and availability of the LAN address depend on the host's session, permissions and networking. Verify after reboot if you enable linger. A user unit cannot reliably order itself against the system manager's network-online target; restart it after network connectivity returns if startup exhausts its retry limit.

## Operations

```bash
systemctl --user restart comfyui.service
systemctl --user stop comfyui.service
systemctl --user disable --now comfyui.service
systemctl --user reset-failed comfyui.service
```

If you disabled the service and no longer require user lingering, optionally run `sudo loginctl disable-linger "$USER"` after checking other user services.

Nothing changes in Sprite Forge: keep the actual `COMFYUI_URL` in its untracked local `.env`.
