# Drawer

**An old Android phone as a private NAS and MCP server.**

No root. No custom ROM. Nothing exposed to the internet.

That dead phone in your drawer is a quad-core ARM box with 128GB of storage, a camera, a speaker, and a built-in UPS. This makes it useful again — and gives Claude Code a body in a room.

```
Claude Code ──HTTP:9000──▶ ┌─ MCP server (15 tools)
                           ├─ File Browser :8080
Browser ─────HTTP:8080──▶ ├─ OpenSSH :8022
                           └─ camera · speaker · sensors
```

Two parts, and you can stop after the first:

- **Part A — NAS.** File storage with a web UI and per-user folders.
- **Part B — MCP.** Tools that read those files, take a photo, and speak out loud.

> **Add a screenshot here** of Claude Code calling a tool on the phone. It sells this faster than any paragraph.

---

## Repo contents

| File | What |
|---|---|
| `server.py` | The MCP server, 15 tools |
| `requirements.txt` | `mcp>=1.2.0,<2.0` and `python-dotenv` |
| `.env.example` | Copy to `.env` and edit |
| `drawer-start.sh` | Start/stop/status for everything |
| `.gitignore` | Keeps `.env`, `*.db`, `snapshots/` out of git |

**Never commit** `.env`, `filebrowser.db` (password hashes), or `snapshots/` (photos of your home).

---

## Requirements

Android 7+ (arm64), a laptop with Claude Code installed, both on the same wifi, ~2GB free on the phone.

---

## Setup

### 1. Termux — from GitHub, not the Play Store

Three separately-signed builds exist and **Android won't let apps from different signing sources talk to each other.** The Play Store build can't load its addons: no camera, no speaker, no boot persistence.

Install all three `arm64-v8a` APKs from GitHub releases: [termux-app](https://github.com/termux/termux-app/releases), [termux-api](https://github.com/termux/termux-api/releases), [termux-boot](https://github.com/termux/termux-boot/releases). Play Protect will complain — **More details → Install anyway**. Open Termux:API once.

```bash
pkg update && pkg upgrade -y
pkg install openssh termux-api git python -y
termux-wake-lock
termux-battery-status        # JSON = the hardware bridge works
```

Then **Settings → Apps → Termux → Battery → Unrestricted**, or Android kills your server the moment the screen sleeps. Xiaomi/Samsung/Oppo have a second auto-start menu — whitelist there too.

### 2. SSH

```bash
whoami          # u0_aXXX — your only user, can't be changed
passwd
sshd            # port 8022, not 22 (Android blocks <1024)
ifconfig        # your LAN IP
```

From your laptop: `ssh u0_aXXX@<ip> -p 8022`, then `ssh-copy-id -p 8022 ...` and disable passwords once keys work. Set a DHCP reservation in your router or the IP drifts.

### 3. Storage

```bash
termux-setup-storage         # run ON THE PHONE — the permission dialog
                             # needs a foreground window, silently fails over SSH
mkdir -p ~/storage/shared/fileserver
```

USB drives mount somewhere unrooted Termux can't read. Internal storage only, unless you root.

---

## Part A — NAS

File Browser is a static Go binary; its installer detects Termux. No Docker needed ([Docker can't run on Android](#limits)).

```bash
curl -fsSL https://raw.githubusercontent.com/filebrowser/get/master/get.sh | bash

mkdir -p ~/fb && cd ~/fb
filebrowser config init
filebrowser config set --address 0.0.0.0 --port 8080
filebrowser users add admin 'atleast12characters' --perm.admin
filebrowser users ls
```

Open `http://<phone-ip>:8080`.

> ⚠️ **File Browser will be archived on 2026-09-01** — no more security fixes, advisories already published. Fine LAN-only; migrate to [Copyparty](https://github.com/9001/copyparty) before long.

Four things that will confuse you:

- **`--address 0.0.0.0` is mandatory** — the default is localhost-only.
- **Passwords must be 12+ chars.** Shorter ones are rejected while the UI still says "updated". Set them from the CLI and verify with `users ls`.
- **The database is per-directory.** Running a command from the wrong folder silently creates a *new empty DB* with a random admin. Always `cd ~/fb`. Check the `Using database:` line.
- **Only one process can hold it.** `Error: timeout` means a server is already running — check before you kill.

Per-user folders use a scope the user can't escape:

```bash
filebrowser users add rahul 'theirpassword12' --scope /rahul
```

---

## Part B — MCP server

The SDK needs `pydantic-core`, `cryptography`, `rpds-py` — all Rust or C, none with Android wheels. Pick a path:

| | **B1 — Debian (proot)** | **B2 — Native Termux** |
|---|---|---|
| Install | Seconds | 30–45 min compile |
| File tools | ✅ | ✅ |
| Camera, speaker, battery | ✅ (proot bind-mounts Termux's prefix) | ✅ |
| Cost | ~1GB rootfs | 30% faster, no syscall overhead |

**B1 is the one to use.** proot bind-mounts Termux's own `/data/data/com.termux/files/usr` into the container, so `termux-camera-photo`, `termux-tts-speak` and the rest of Termux:API are reachable from inside Debian — file tools and hardware tools both work from the same server. B2 only earns its 30–45 minute compile if you specifically want the extra runtime speed or want to avoid the ~1GB rootfs.

---

### B1 — Debian

```bash
pkg install proot-distro -y
proot-distro install debian
proot-distro login debian        # 'exit' returns to Termux
```

Prompt tells you where you are: `~ $` is Termux, `root@localhost:~#` is Debian.

```bash
apt update && apt install python3-venv git -y
cd /root && git clone https://github.com/Akshat-Gandhi/Drawer.git && cd Drawer
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Debian 12+ blocks system pip (PEP 668) — hence the venv, which also gives you an exact interpreter path for the start script.

In `.env`, use the **absolute** NAS path (`~` means `/root` in here):

```
NAS_ROOT=/data/data/com.termux/files/home/storage/shared/fileserver
```

```bash
./venv/bin/python server.py
```

> **Note your real path.** If you cloned somewhere else, `drawer-start.sh` needs updating to match — a wrong path fails with `No such file or directory`.

> **This doesn't touch the NAS.** proot is just a folder in Termux's home; `proot-distro remove debian` deletes it and nothing else.

### B2 — Native Termux (optional)

Only worth it for the runtime speed or to skip the rootfs. Everything works either way.

```bash
pkg install rust binutils build-essential python-dev -y
cd ~ && git clone https://github.com/Akshat-Gandhi/Drawer.git && cd Drawer
pip install -r requirements.txt
```

Then wait 30–45 minutes. A moving spinner means it's compiling, not stuck. Keep the wake lock held and the phone plugged in.

*uv doesn't reliably work in Termux — its installer refuses `aarch64-linux-android`, and its managed interpreters are glibc builds that can't run on Android's bionic. Use pip.*

### B3 — Connect Claude Code

```bash
curl -i http://<phone-ip>:9000/mcp                                  # reachable?
claude mcp add --transport http phone http://<phone-ip>:9000/mcp
claude mcp list
```

`--transport http`, not `stdio` — stdio only works for same-machine processes, and this is the usual silent-failure cause. `/mcp` inside Claude Code shows status and tools.

**SDK pin:** `mcp 2.0.0` (2026-07-28) renamed `FastMCP` to `MCPServer` and *removed* `mcp.server.fastmcp`. Hence `<2.0` in requirements. Porting is small — `from mcp.server import MCPServer`; all `@mcp.tool()` definitions carry over.

**Claude mobile app won't work.** Custom connectors are fetched from Anthropic's cloud, not your device — so LAN addresses fail, and so does Tailscale. Claude Code on your laptop is the local-only path.

**Persist the registration across projects:** `claude mcp add --scope user ...` is meant to make a server available in every project, but it's had open bugs where it stays scoped to the directory you ran it from. Verify by `cd`-ing elsewhere and running `claude mcp list`. If `phone` doesn't show up, re-add per project, or stick with the plain (local-scope) command shown above — it's the one guaranteed to work.

---

## Running it

```bash
./drawer-start.sh            # start anything not already running
./drawer-start.sh status     # what's up, plus current IP and URLs
./drawer-start.sh stop
./drawer-start.sh restart
```

**Run `status` before restarting anything, and before assuming a tool failure means the server died.** A tool erroring inside a running server (a missing dependency, a bad path) looks identical from Claude's side to the server being down — but they need different fixes, and starting a second server on the same port just gets you `address already in use` or a database lock. Check what's actually running first.

Survive reboots — install Termux:Boot, open it once:

```bash
mkdir -p ~/.termux/boot
ln -s ~/drawer-start.sh ~/.termux/boot/drawer
```

Verify separately, since Termux's `pgrep` takes one pattern at a time:

```bash
pgrep -a filebrowser
pgrep -a proot
```

Update: `git pull` in the repo, then `./drawer-start.sh restart`.

---

## Remote access — Tailscale

Install the Tailscale **app** on the phone and the Windows client on your laptop (not inside WSL — Windows shares it automatically). Same account.

You get a permanent `100.x.x.x` that survives IP changes, works behind CGNAT, opens no ports, and exposes nothing publicly. Everything works the same: `ssh`, the NAS UI, `claude mcp add`.

This also fixes a fragility worth knowing about: the MCP registration and every photo link `check_door` returns are built from your LAN IP. When DHCP hands the phone a new address, both break silently at once, and it looks like the whole stack died when only the address changed. Tailscale's address never changes; a DHCP reservation in your router is the other fix.

---

## Tools

**Files:** `list_files` · `search_files` · `read_text_file` · `save_note` · `storage_info`

**Hardware:** `check_door` · `recent_snapshots` · `speak` · `notify` · `find_phone` · `torch` · `battery` · `phone_status` · `wifi_info` · `clipboard`

All fifteen work whether the server runs under proot (B1) or natively (B2) — both can reach Termux:API.

Three deliberate choices: photos return **links, not base64** (a 3MB image would blow out the context window, and the link points at your LAN File Browser, which Claude can't fetch but you can open); every path goes through a **resolve-and-reject guard** so `../../.ssh/` isn't reachable; and there is **no `run_command` or `delete_file`** — on an unauthenticated LAN service those are a remote shell.

`check_door` answers "right now", not "what happened" — Termux:API opens the camera, captures, releases, 2–5s per call. A real door log needs a background motion loop.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Termux:API is not yet available on Google Play` | Wrong build — reinstall all three APKs from GitHub |
| `termux-battery-status` returns nothing | The Termux:API **app** is missing; the pkg is only half |
| Dies when screen sleeps | `termux-wake-lock` + battery Unrestricted |
| `termux-setup-storage` does nothing | Run it on the phone, not over SSH |
| Folder invisible in file manager | `termux-media-scan -r <path>` — MediaStore is stale |
| NAS "wrong credentials" | Password under 12 chars, silently rejected |
| `Error: timeout` (File Browser) | A server already holds the DB — `pgrep` before you `pkill` |
| `address already in use` (MCP server) | Already running — check with `pgrep -a proot` or `./drawer-start.sh status` before starting another |
| `users ls` shows wrong users | Wrong directory → new empty DB. `cd ~/fb` |
| Service seems dead but isn't | `./drawer-start.sh status` before restarting |
| `command not found` for apt/pkg | Wrong shell — check the prompt |
| `externally-managed-environment` | Debian PEP 668 — use the venv |
| `No module named 'mcp.server.fastmcp'` | mcp 2.0 removed it — pin `<2.0` |
| Stuck "Building wheel for pydantic-core" | Not stuck, compiling. Wait, or use B1 |
| `speak` fails with a TTS error | No Android TTS engine installed. Check with `termux-tts-engines` in Termux — if empty, install Google Text-to-Speech from the Play Store |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | Termux reinstalled — `ssh-keygen -R "[ip]:8022"` |
| Everything breaks after a few days | LAN IP changed — DHCP reservation or Tailscale |

---

## Security

**Nothing is public, by design.** No tunnel, no forwarding, no DNS. That single choice removes most of the attack surface.

**The MCP server has no auth** — anyone on your wifi can call every tool. Fine for a home network with a narrow toolset; don't add shell or delete tools without adding auth first, and don't expose it.

**Scope the NAS root** to a dedicated folder. Never `~/storage/shared` or `~/`, or the web UI and MCP tools reach your photos and SSH keys.

**Battery:** a phone at 100% charge 24/7 swells within a year or two — a real fire risk. Watch the `health` field. Don't leave a swollen phone plugged in.

---

## Limits

**No Docker** — needs root plus kernel features stock Android compiles out; even rooted you'd recompile a kernel. **No video or streaming** through Termux:API, stills only. **No USB storage** unrooted. **No ports under 1024.** 3–4GB shared RAM rules out heavy services — SQLite over Postgres, embeddings over generation.

---

## Roadmap

Motion-triggered snapshots (a real door log, not a live peek) · semantic search with `sqlite-vec` and a small embedding model · scheduled agent work, since agents structurally can't act at 3am but an always-on box can · power-outage alerts over cellular · replace File Browser · a small auth layer so the server can be exposed without being an open door.

---

## Why

Not because a phone is a good server — a used mini PC is faster and takes real disks. The phone wins where its weirdness is the point: a battery, so it survives a power cut and can say so; a cell radio; a camera; a speaker. And it cost nothing.

A NAS makes the storage useful. MCP makes it reachable by an agent that can also see and speak. That's a different thing from a tool that calls an API.

---

MIT. Issues and PRs at [Akshat-Gandhi/Drawer](https://github.com/Akshat-Gandhi/Drawer) — notes on phone models that behave differently are genuinely useful.