# ZTE-router-telnet-ssh

[中文](README.md) | **English**

Persistent Telnet / SSH toolkit for stock-firmware ZTE routers.

**Verified**: `SR7410` (BE7200 Pro+), `SR7420` (BE7200 MAX), `SR7110` (BE5100 Pro+), `SR7110_Black` (BE5100 Pro+ Black), `SR7310` (BE6800 Pro+).  
**Features**: offline, auto model-key detection, zero-log, idempotent, silent boot autostart. Other models welcome via Issue / PR.

Verification log:

| Date         | Model    | Firmware                              | Notes                                                                                                                                              | Source                                                                                                                                                                            |
| :----------- | :------- | :------------------------------------ | :------------------------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Initial      | `SR7410` | `V1.0.0.8B1.8000` / `V1.0.0.8B2.8000` | Verified                                                                                                                                           | Author                                                                                                                                                                            |
| `2026.12.05` | `SR7420` | `V1.0.0.2B4.8000`                     | Verified                                                                                                                                           | [@tesssar](https://github.com/tesssar) · [Issue #1](https://github.com/geekdex/ZTE-router-telnet-ssh/issues/1) / [PR #2](https://github.com/geekdex/ZTE-router-telnet-ssh/pull/2) |
| `2026.12.17` | `SR7110` | `V1.0.0.4B8.8000`                     | Full flow & post-reboot `verify-ssh` passed; restoring stock `config.bin` closed Telnet while SSH/Mesh/admin stayed fine (~24MB free in `/Plugin`) | [@hrzg-gh](https://github.com/hrzg-gh) · [Issue #3](https://github.com/geekdex/ZTE-router-telnet-ssh/issues/3)                                                                    |
| `2026.12.18` | `SR7420` | `V1.0.0.3B6.8000`                     | In-system upgrade kept Telnet unlock, SSH, and AdGuard Home working                                                                                | [@tesssar](https://github.com/tesssar) · [PR #4](https://github.com/geekdex/ZTE-router-telnet-ssh/pull/4)                                                                         |
| `2026.12.24` | `SR7310` | `V1.0.0.4B8.8000` | Reuses SR7110 key; full flow and post-reboot `verify-ssh` passed; no `DLSPEEDPLUGIN.Enable` tweak needed | [@xedema-x](https://github.com/xedema-x) · [Issue #5](https://github.com/geekdex/ZTE-router-telnet-ssh/issues/5) |
| `2026.12.25` | `SR7110_Black` | `V1.0.0.4B8.8000` | BE5100 Pro+ Black reuses SR7110 key; factory-reset reinstall, full flow and post-reboot `verify-ssh` passed | [@xedema-x](https://github.com/xedema-x) · [Issue #7](https://github.com/geekdex/ZTE-router-telnet-ssh/issues/7) |

---

> **Disclaimer**: Hobby open-source utility maintained by community contributors, intended solely for lawful research and personal use on devices you own or are authorized to manage. Provided "AS IS" without warranty or support, and not affiliated with ZTE or any carrier. Users assume all risks, including device damage, data loss, warranty/ToS violations, or legal liability. Back up your stock config before use.

---

## Third-Party Apps

After persistent SSH is set up, you can deploy userspace extensions on stock firmware (no flashing, read-only rootfs untouched):

- **[uniproxy](https://github.com/geekdex/uniproxy)**: lightweight transparent proxy with a LAN-only web UI (domain-group routing, latency sorting, one-click toggle). Unmatched traffic stays on stock FFE hardware offload.

---

## Key Design Notes

- **Telnet unlock & key detection**: `config.bin` is a bare Type 4 (AES-256-CBC) payload with no model header. `unlock-telnet` tries `devices/*.json` sorted by `order` (`SR7410`/`SR7420` first, then `SR7110`), matches via **decompression + dual CRC32 + length + XML check**, then verifies strict round-trips on both original and patched configs (or pass `--model`). Only sets `TS_Enable=1` and `Lan_Enable=1` (`Wan_Enable` stays `0`).
- **Isolated runtime**: prebuilt **Dropbear 2025.89 + Glibc 2.27** under `/Plugin/sr7410-ssh` (path kept for compatibility) with its own `devpts`; read-only rootfs untouched.
- **Layout**: core logic in `core/`, model keys in `devices/*.json` (add one JSON file for a new model); entrypoint is `manage.py`.
- **Autostart**: hooks `/Plugin/dlspeed_rt/dlspeed_monitor.sh`, run by `dlspeedplugind` only when `DLSPEEDPLUGIN.Enable = 1` (auto-set to `1` during unlock if present and `0`).
- **UID 0 account**: **`Z500_w9bZ`** (9 chars, trailing uppercase `Z`; BusyBox `ls -l` truncates to 8 chars).
- **Zero-log & idempotent**: Dropbear logs discarded to `/dev/null`, no polling loop; safe to re-run, missing prerequisites abort with hints.

---

## Offline Files & Router Paths

### 1. Prebuilt Offline Packages (`packages/`)

- 6 official `.ipk` archives (`dropbear_2025.89-1_aarch64-3.10.ipk`, `libc_2.27-12_aarch64-3.10.ipk`, etc.)
- `ssh-runtime.tar.gz`: pre-relocated standalone runtime (~943 KB, no build or internet needed)

### 2. Files Written on Router

| Path on router                          |  Mode  | Purpose                                    |
| :-------------------------------------- | :----: | :----------------------------------------- |
| `/Plugin/sr7410-ssh/`                   | `0700` | Persistent SSH root (Dropbear, libs, keys) |
| `/Plugin/sr7410-ssh/authorized_keys`    | `0600` | Authorized SSH public keys                 |
| `/Plugin/sr7410-ssh/autostart.enabled`  | `0600` | Autostart enable flag                      |
| `/Plugin/dlspeed_rt/dlspeed_monitor.sh` | `0755` | Monitor script with autostart hook         |
| `/var/sr7410-ssh/dropbear.pid`          | `0600` | Dropbear PID file (RAM only)               |

---

## Quick Start

### Step 0: Environment Setup (`uv` recommended)

```bash
# Option A: uv (recommended)
uv sync

# Option B: pip
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### Step 1: Export Config & Unlock Telnet

1. In the router web UI (e.g. `http://192.168.0.1`), go to **Management → Config Management → Backup** and save `config.bin`.
2. Decrypt and patch:
   ```bash
   uv run manage.py unlock-telnet config.bin
   # Optional explicit model key: uv run manage.py unlock-telnet --model sr7110 config.bin
   # With pip venv: python3 manage.py unlock-telnet config.bin
   ```
   _Auto-detects the model key (`SR7410`/`SR7420`/`SR7110`), LAN IP, and Telnet credentials, then writes the patched config to `private/telnet/`._

### Step 2: Restore Config to Enable Telnet

1. Go to **Management → Config Management → Restore**.
2. Upload `private/telnet/config-telnet-lan-only.bin`.
3. Click Restore and wait ~1 minute for reboot.

### Step 3: Install Dropbear SSH

Generate an Ed25519 key if you do not already have `~/.ssh/sr7410_ed25519` or `~/.ssh/id_ed25519`:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/sr7410_ed25519
```

Run the installer (reads Telnet credentials from Step 1 and picks up your local public key):

```bash
uv run manage.py install-ssh --host 192.168.0.1
# Replace with your actual router LAN IP if different (e.g. 192.168.1.1)
```

### Step 4: Enable Autostart

```bash
uv run manage.py enable-autostart --host 192.168.0.1
```

### Step 5: Key-Only SSH Login

Add to `~/.ssh/config`:

```ssh-config
Host sr7410
  HostName 192.168.0.1
  Port 22
  User Z500_w9bZ
  IdentityFile ~/.ssh/sr7410_ed25519
  IdentitiesOnly yes
  PasswordAuthentication no
```

Connect:

```bash
chmod 600 ~/.ssh/sr7410_ed25519
ssh sr7410
```

_(Tip: after confirming SSH works and rebooting once for `verify-ssh`, you can restore your original `config.bin` to close Telnet again; SSH remains active.)_

---

## Common Commands

Use `uv run manage.py` (or `python3 manage.py`):

- **Verify SSH & PTY**: `uv run manage.py verify-ssh`
- **Check status**: `uv run manage.py status --host 192.168.0.1`
- **Manual Telnet fallback**: `telnet 192.168.0.1` (default `root` / `abc123!@#`)
- **Foreground debug**: `/Plugin/sr7410-ssh/sbin/dropbear -F -E -s -D /Plugin/sr7410-ssh -p 22`
- **Uninstall SSH**: `uv run manage.py uninstall-ssh --host 192.168.0.1`

---

## License

**[MIT License](https://opensource.org/licenses/MIT)** (bundled third-party packages such as Dropbear and Entware Glibc retain their own licenses).
