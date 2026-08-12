# Drawer

**Turn an old Android phone into a private NAS and an MCP server.**

No root. No custom ROM. No cloud subscription. Nothing exposed to the public internet.

```bash
git clone https://github.com/Akshat-Gandhi/Drawer.git
```

Every developer has a drawer with two or three dead phones in it. Each is a quad-core ARM machine with 3–6GB of RAM, 128GB of storage, a camera, a speaker, a microphone, GPS, a cellular radio, and a built-in UPS. This turns one of them into infrastructure you actually use.

Two halves — you can stop after the first:

- **Part A — the NAS.** File storage with a web UI, per-user folders, reachable from anything on your wifi.
- **Part B — the MCP server.** Fifteen tools letting Claude Code read those files, take a photo, speak out loud, and report on the phone itself.

```
┌──────────────┐    LAN / Tailscale     ┌───────────────────────────┐
│  Claude Code │ ─────────────────────▶ │  Drawer (Android phone)   │
│  / MCP client│      HTTP :9000        │                           │
└──────────────┘                        │  ├── MCP server  :9000    │
                                        │  ├── File Browser :8080   │
┌──────────────┐                        │  ├── OpenSSH      :8022   │
│  Any browser │ ─────────────────────▶ │  └── Termux:API bridge    │
│  on your LAN │      HTTP :8080        │      camera · speaker     │
└──────────────┘                        └───────────────────────────┘
```

**Everything stays private.** Access is your own wifi, or Tailscale when you're away. No public URL, no port forwarding, nothing for an internet scanner to find.

---

## Contents

- [Requirements](#requirements)
- [Step 1 — Install Termux](#step-1--install-termux)
- [Step 2 — SSH from your laptop](#step-2--ssh-from-your-laptop)
- [Step 3 — Unlock storage](#step-3--unlock-storage)
- **[Part A — Build the NAS](#part-a--build-the-nas)**
- **[Part B — Build the MCP server](#part-b--build-the-mcp-server)**
- [Private remote access with Tailscale](#private-remote-access-with-tailscale)
- [Survive reboots](#survive-reboots)
- [Tool reference](#tool-reference)
- [Troubleshooting](#troubleshooting)
- [Security notes](#security-notes)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)

---

## Requirements

- An **Android phone**, Android 7+ (arm64). Anything from ~2017 works.
- A laptop to drive it from. This guide uses WSL on Windows; macOS and Linux are identical minus the WSL notes.
- Both on the same wifi to start.
- ~2GB free on the phone (Debian rootfs is ~1GB if you use Part B's recommended path).
- A charger the phone can stay on — read [battery health](#battery-health) first.

---

## Step 1 — Install Termux

### Do not install from the Play Store

Three separately-signed builds of Termux exist — Play Store, F-Droid, and GitHub — and **Android will not let apps from different signing sources talk to each other.** The Play Store build cannot load the addon apps: no camera, no speaker, no sensors, no boot persistence. You'll hit this and be confused:

```
Termux:API is not yet available on Google Play
```

Install all three APKs from **GitHub**, taking the `arm64-v8a` build from the **Assets** dropdown of the latest release:

| App | Repo | Why |
|---|---|---|
| Termux | [termux/termux-app](https://github.com/termux/termux-app/releases) | The terminal |
| Termux:API | [termux/termux-api](https://github.com/termux/termux-api/releases) | Camera, TTS, sensors, notifications |
| Termux:Boot | [termux/termux-boot](https://github.com/termux/termux-boot/releases) | Restart services after reboot |

"debug" in the filename is just how the project signs GitHub builds — it's the normal release.

Play Protect will flag them. Tap **More details → Install anyway**, or temporarily disable scanning in Play Store → Profile → Play Protect → gear → off, then **turn it back on**.

Open Termux:API once so Android registers it.

### First run

```bash
pkg update && pkg upgrade -y
pkg install openssh termux-api git python nano -y
```

### Stop Android killing it

Not optional. Android suspends Termux the moment the screen sleeps and your server dies silently.

```bash
termux-wake-lock
```

Then **Settings → Apps → Termux → Battery → Unrestricted**, same for Termux:API. On Xiaomi, Samsung, Oppo and OnePlus there's a second, more aggressive "auto-launch" menu — whitelist Termux there too.

Verify the hardware bridge:

```bash
termux-battery-status
```

JSON means it works. Nothing means the Termux:API **app** is missing — `pkg install termux-api` only installs the command-line half.

---

## Step 2 — SSH from your laptop

### On the phone

```bash
whoami          # e.g. u0_a123 — note it, you cannot change it
passwd          # temporary; disabled shortly
sshd            # prints nothing on success
pgrep sshd      # should print a PID
ifconfig        # find your 192.168.x.x under wlan0
```

Two gotchas:

- **The port is 8022, not 22.** Android blocks ports below 1024 for unprivileged apps.
- **No root, no `sudo`, no `useradd`.** Termux is an ordinary Android app; `u0_aXXX` is the sandbox UID Android assigned it, and it's the only account that will ever exist.

`ifconfig` warns `cannot open /proc/net/dev (Permission denied)` — harmless, that only blocks traffic *statistics*. In this limited mode `ifconfig wlan0` returns nothing; plain `ifconfig` works.

### From your laptop

```bash
ssh u0_a123@<your-ip> -p 8022
```

### Switch to keys

```bash
ssh-keygen -t ed25519                       # on your laptop
ssh-copy-id -p 8022 u0_a123@<your-ip>
```

Your private key never leaves your laptop — auth works by proving you can decrypt a challenge encrypted with your public key. Confirm keys work **before** disabling passwords, or you'll be fixing it on the touchscreen:

```bash
echo "PasswordAuthentication no" >> $PREFIX/etc/ssh/sshd_config
pkill sshd && sshd
```

### One-word login

`~/.ssh/config` on your laptop:

```
Host phone
    HostName <your-ip>
    User u0_a123
    Port 8022
    ServerAliveInterval 60
    LocalForward 8080 localhost:8080
```

```bash
chmod 600 ~/.ssh/config
```

`ServerAliveInterval` stops Android silently dropping idle sessions. `LocalForward` tunnels the NAS UI to `localhost:8080` on your laptop.

Now: `ssh phone`.

> **Set a DHCP reservation** for the phone's MAC in your router, or the IP drifts and this config goes stale every few days.

---

## Step 3 — Unlock storage

Termux's home (`/data/data/com.termux/files/home`) is a private sandbox invisible to every other app.

```bash
termux-setup-storage
```

**Run this in the Termux app on the phone, not over SSH.** The permission dialog needs a foreground window; over SSH the request is dropped silently and the command returns instantly having done nothing.

You now have:

```
~/storage/shared      → /storage/emulated/0   (Internal storage)
~/storage/dcim        → camera photos
~/storage/downloads   → Downloads
```

Create the NAS folder:

```bash
mkdir -p ~/storage/shared/fileserver
```

### MediaStore staleness

Folders created from a shell are **invisible to Android's file manager and gallery** until the media index catches up:

```bash
termux-media-scan -r ~/storage/shared/fileserver
```

Cosmetic only — the NAS and SSH read the filesystem directly.

### USB storage

Android mounts USB drives under `/mnt/media_rw/...`, which **unrooted Termux cannot read.** No clean workaround. USB-OTG also occupies the charging port, so you'd need a powered OTG hub with pass-through charging. If external storage is central to your plan, budget for rooting. Otherwise internal storage is plenty.

---

# Part A — Build the NAS

Private file storage on the **Android phone**, with a web UI, reachable from anything on your wifi.

> ⚠️ **File Browser is archived as of 2026-09-01** — no releases, no security fixes, known unfixed advisories. Used here because it installs in one command and proves the stack works. LAN-only deployment contains the risk, but plan to migrate to [Copyparty](https://github.com/9001/copyparty) (single Python file, very Termux-friendly).

### A1 — Install

The Docker image is just a static Go binary in a wrapper, and the official installer detects Termux and installs to `$PREFIX/bin`:

```bash
curl -fsSL https://raw.githubusercontent.com/filebrowser/get/master/get.sh | bash
```

No Docker needed — see [why Docker doesn't run](#known-limitations).

### A2 — Configure

```bash
mkdir -p ~/fb && cd ~/fb
filebrowser config init
filebrowser config set --address 0.0.0.0 --port 8080
filebrowser users add admin 'atleast12characters' --perm.admin
filebrowser users ls
```

### A3 — Run

```bash
filebrowser -r ~/storage/shared/fileserver
```

Open `http://<phone-ip>:8080` from any device on your wifi.

Point `-r` at a dedicated folder, never at `~/storage/shared`. File Browser cannot navigate above its root, so this is a real boundary keeping your photos, messages and app data out of the web UI.

### A4 — Per-user folders

Each user has a **scope** — a path relative to the root they cannot escape:

```bash
mkdir -p ~/storage/shared/fileserver/rahul
filebrowser users add rahul 'theirpassword12' --scope /rahul
```

Don't add `--perm.admin` to a scoped user — admins bypass scope entirely. This is an application-level boundary; anyone with SSH sees everything regardless.

### A5 — Background it

```bash
nohup filebrowser -r ~/storage/shared/fileserver > ~/fb/fb.log 2>&1 &
pgrep -a filebrowser
```

### Four things that will confuse you

**`--address 0.0.0.0` is mandatory.** The default is `127.0.0.1` and you'll get connection refused from every other device.

**Passwords must be 12+ characters.** Shorter ones are rejected — and the web UI often still says "user updated". Set passwords from the CLI where the error is visible, then verify with `users ls`.

**The database is per-directory.** File Browser uses `./filebrowser.db` relative to your working directory. Run a command from the wrong folder and it silently creates a *new empty database* with a fresh auto-generated admin. Read the `Using database:` line in the output. Always `cd ~/fb` first.

**Only one process can hold the database.** `Error: timeout` from any CLI command means the server is running:

```bash
pkill filebrowser
filebrowser users update 2 --password 'newpassword123'
nohup filebrowser -r ~/storage/shared/fileserver > ~/fb/fb.log 2>&1 &
```

**Part A is done.** You have a working NAS. Stop here if that's all you wanted.

---

# Part B — Build the MCP server

MCP (Model Context Protocol) lets an AI agent call typed, named tools. Hosting one on an **Android phone** gives an agent things no cloud server has: a camera, a speaker, a battery, and a room to be in.

### Pick your path first

The MCP SDK depends on `pydantic-core`, `cryptography` and `rpds-py` — all Rust or C, none with Android wheels. That forces a choice:

| | **B1 — Debian via proot** | **B2 — Native Termux** |
|---|---|---|
| Install time | Seconds (real aarch64 wheels) | 30–45 min compile |
| NAS file tools | ✅ Work | ✅ Work |
| Camera, speaker, battery | ❌ Termux:API not reachable | ✅ Work |
| Disk cost | ~1GB rootfs | None |
| Runtime speed | ~30% slower (syscall interception) | Native |

**Recommended: do B1 first** to confirm everything works, then B2 in the background if you want the hardware tools. Running both is a valid end state — two MCP servers registered with Claude Code, one for files and one for hardware.

---

## B1 — Debian via proot-distro (fast)

```bash
pkg install proot-distro -y
proot-distro install debian
proot-distro login debian
```

> **Getting in and out.** `proot-distro login debian` enters the container; `exit` returns you to Termux. Your prompt tells you where you are — `~ $` is Termux, `root@localhost:~#` is Debian. The container doesn't run in the background: it starts on login and stops when you leave, but the filesystem persists, so your venv and installed packages are still there next time.

Inside Debian:

```bash
apt update
apt install python3-venv git -y

cd /root
git clone https://github.com/Akshat-Gandhi/Drawer.git
cd Drawer

python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

Debian 12+ blocks system-wide pip (PEP 668), which is why this uses a venv. It also gives you an unambiguous interpreter path for the boot script later.

**Termux's storage is already visible from inside Debian** — no bind mount needed. Verify:

```bash
ls /data/data/com.termux/files/home/storage/shared/fileserver
```

Create `.env` (copy `.env.example`). Use the **absolute** NAS path, since `~` resolves to `/root` inside the container:

```
PORT=9000
HOST=0.0.0.0
NAS_ROOT=/data/data/com.termux/files/home/storage/shared/fileserver
FILEBROWSER_URL=http://<your-ip>:8080
```

Run it:

```bash
./venv/bin/python server.py
```

One-liner from Termux, which is what you want for the boot script:

```bash
proot-distro login debian -- /root/Drawer/venv/bin/python /root/Drawer/server.py
```

> **Hardware tools won't work here.** `termux-camera-photo` and `termux-tts-speak` are Termux binaries that talk to the Termux:API Android app; they aren't on Debian's PATH and generally don't function through proot. `check_door`, `speak`, `notify`, `torch`, `battery` and `wifi_info` will error. File and search tools work fine.

> **This doesn't affect the NAS.** proot-distro is just a directory inside Termux's home. File Browser keeps running, SSH is unaffected, your files aren't copied or moved. `proot-distro remove debian` deletes the rootfs and nothing else.

---

## B2 — Native Termux (slow, full hardware)

Install prebuilt binaries first so pip skips what it can:

```bash
pkg search cryptography          # install anything that turns up
pkg install rust binutils build-essential python-dev -y
```

```bash
cd ~
git clone https://github.com/Akshat-Gandhi/Drawer.git
cd Drawer
pip install -r requirements.txt
```

Then wait. `pydantic-core`, `cryptography` and `rpds-py` compile from source — **30–45 minutes is normal** on old ARM hardware. A moving spinner means it's alive, not stuck. Hold `termux-wake-lock` and keep the phone plugged in; if Android suspends Termux mid-build you lose the whole thing.

Copy `.env.example` to `.env` and leave `NAS_ROOT` as `~/storage/shared/fileserver`, then:

```bash
python server.py
```

**On uv:** it doesn't reliably work in Termux. The official installer refuses `aarch64-linux-android` outright, and the Termux package has known interpreter-detection problems — uv's managed interpreters are glibc builds that can't run on Android's bionic libc. If you want to try: `pkg install uv`, then set `UV_PYTHON_DOWNLOADS=never` and `UV_PYTHON=$PREFIX/bin/python3`. Otherwise use pip.

---

## B3 — Connect Claude Code

Check the server is reachable before involving Claude. From your laptop:

```bash
curl -i http://<your-ip>:9000/mcp
```

Any HTTP response means the network path works. Connection refused means it isn't listening, or `HOST` isn't `0.0.0.0`.

Then register it:

```bash
claude mcp add --transport http phone http://<your-ip>:9000/mcp
claude mcp list
```

Use `--transport http` for anything remote; `stdio` only works for processes on the same machine, and getting this wrong is the usual reason a setup silently fails to connect. Run `/mcp` inside Claude Code to see connection status and the tool list.

Running both servers? Different ports and names:

```bash
claude mcp add --transport http phone-files http://<your-ip>:9000/mcp
claude mcp add --transport http phone-hw    http://<your-ip>:9001/mcp
```

Then ask:

```
> what's in the fileserver folder?
> find every pdf on the NAS
> read notes/shopping.md
> who's at the door?
> say "dinner is ready" out loud
> what's the phone's battery and storage?
```

### SDK version note

`requirements.txt` pins `mcp>=1.2.0,<2.0` deliberately. The official SDK's **2.0.0 release on 2026-07-28 renamed `FastMCP` to `MCPServer`** and *removed* `mcp.server.fastmcp` rather than deprecating it. Without the upper bound you get:

```
ModuleNotFoundError: No module named 'mcp.server.fastmcp'
```

The 1.x line is also what most shipping MCP clients currently speak. To port to v2 instead, the change is small for a decorator-built server — `from mcp.server import MCPServer` and `MCPServer("phone", ...)`; all `@mcp.tool()` definitions carry over unchanged.

---

## Private remote access with Tailscale

To reach the NAS and MCP server from outside your house — without exposing anything publicly.

Install the **Tailscale app from the Play Store** on the phone (not the Termux package), and Tailscale for Windows on your laptop — not inside WSL; the Windows app shares its connection with WSL automatically. Same account on both.

Each device gets a permanent `100.x.x.x` address:

```bash
ssh u0_a123@100.x.x.x -p 8022
claude mcp add --transport http phone http://100.x.x.x:9000/mcp
```

NAS UI at `http://100.x.x.x:8080`.

Why this over a public tunnel:

- Works behind CGNAT, which most Indian ISPs use — port forwarding often isn't possible anyway
- No open ports, nothing for internet scanners to find
- End-to-end encrypted, usually device-to-device
- The address is **stable**, so your SSH config and MCP registration stop going stale when the LAN IP drifts

Mark Tailscale battery-unrestricted too.

---

## Survive reboots

Install **Termux:Boot** and open it once, then:

```bash
mkdir -p ~/.termux/boot
cat > ~/.termux/boot/start.sh <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
sshd
cd ~/fb && nohup filebrowser -r ~/storage/shared/fileserver > ~/fb/fb.log 2>&1 &
nohup proot-distro login debian -- /root/Drawer/venv/bin/python /root/Drawer/server.py > ~/mcp.log 2>&1 &
EOF
chmod +x ~/.termux/boot/start.sh
```

Reboot and verify with `pgrep -a sshd filebrowser proot`.

For auto-restart on crash (not just on boot):

```bash
pkg install termux-services -y
# log out and back in
sv-enable filebrowser
```

---

## Tool reference

### NAS / files — work everywhere

| Tool | Does |
|---|---|
| `list_files(subpath)` | Directory listing with sizes and timestamps |
| `search_files(pattern)` | Recursive glob search — `*.pdf`, `invoice*` |
| `read_text_file(subpath)` | Read notes, configs, logs, CSV |
| `save_note(name, content)` | Write a markdown note into `notes/` |
| `storage_info()` | Free and used space on the NAS volume |

### Hardware — native Termux only

| Tool | Does |
|---|---|
| `check_door(camera)` | Takes a photo now, returns a viewable link |
| `recent_snapshots(limit)` | Lists recent captures, newest first |
| `speak(text, pitch, rate)` | Says something out loud through the speaker |
| `notify(title, message)` | Pushes to the Android notification tray |
| `find_phone(seconds)` | Vibrates and announces itself |
| `torch(on)` | Flashlight |
| `battery()` | Percentage, charging state, temperature, health |
| `phone_status()` | One-shot overview |
| `wifi_info()` | SSID, IP, signal, link speed |
| `clipboard(text)` | Read or set the clipboard |

### Design decisions

**Photos return links, not base64.** A 3MB image encoded into an MCP response would blow out the context window. `check_door` saves to `snapshots/`, optionally downscales with ffmpeg, and returns a File Browser URL — which is why Part A is worth doing before Part B.

**Every file path goes through `safe_path()`,** which resolves the target and rejects anything outside `NAS_ROOT`. Without it, `../../.ssh/id_ed25519` would be readable by anyone on your wifi.

**No `run_command` or `delete_file` tool.** On an unauthenticated LAN service those amount to a remote shell.

**`check_door` answers "right now", not "what happened".** Termux:API opens the camera, captures, releases — no video, no stream, 2–5 seconds per call. A real door log needs a background motion loop writing timestamped files that `recent_snapshots` reads. See [Roadmap](#roadmap).

---

## Configuration

All settings live in `.env` (see `.env.example`):

| Variable | Default | Notes |
|---|---|---|
| `PORT` | `9000` | Must be above 1024 on Android |
| `HOST` | `0.0.0.0` | `127.0.0.1` makes it phone-only |
| `NAS_ROOT` | `~/storage/shared/fileserver` | Use an absolute path inside proot |
| `FILEBROWSER_URL` | — | Used to build photo links |

`.env` is gitignored. One codebase, two `.env` files if you run both a proot and a native instance.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Termux:API is not yet available on Google Play` | Play Store build installed | Reinstall all three APKs from GitHub |
| `termux-battery-status` returns nothing | Termux:API **app** missing | Install the APK; `pkg install termux-api` is only half |
| Termux dies when screen sleeps | Battery optimisation | `termux-wake-lock` + Unrestricted |
| `ssh: connection refused` | `sshd` not running | `sshd`, verify with `pgrep sshd` |
| SSH hangs, no response | Wrong IP, or guest wifi isolation | Check `ifconfig`, use the main network |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | Termux reinstalled, new host key | `ssh-keygen -R "[ip]:8022"` |
| `termux-setup-storage` does nothing | Run over SSH — no foreground window | Run it in the Termux app on the phone |
| Folder missing in file manager | MediaStore index stale | `termux-media-scan -r <path>`, or reboot |
| Photo shows a broken-image icon | Gallery can't read Termux's sandbox | Copy to `~/storage/shared/`, then media-scan |
| NAS "wrong credentials" | Password under 12 chars, silently rejected | Set from CLI, verify with `users ls` |
| `filebrowser: Error: timeout` | Server holds the database lock | `pkill filebrowser` first |
| `users ls` shows wrong users | Wrong working directory → new empty DB | `cd ~/fb`; check the `Using database:` line |
| Web UI unreachable from laptop | Bound to `127.0.0.1` | `config set --address 0.0.0.0` |
| `command not found` for apt or pkg | Wrong shell — Termux vs Debian | Check the prompt; `proot-distro login debian` to enter, `exit` to leave |
| `error: externally-managed-environment` | Debian 12+ PEP 668 | Use a venv, or `--break-system-packages` |
| `No module named 'mcp.server.fastmcp'` | mcp 2.0 removed that path | Pin `mcp<2.0`, or port to `MCPServer` |
| pip stuck "Building wheel for pydantic-core" | Compiling Rust on ARM | Not stuck — wait 30–45 min, or use B1 |
| `Target triple not supported by rustup` | pip building a Rust extension | `pkg install rust binutils` |
| Hardware tools error in Debian | Termux:API unreachable through proot | Expected — run those natively (B2) |
| MCP server won't connect | Wrong transport | `--transport http`, not `stdio` |
| Everything breaks after a few days | LAN IP changed | DHCP reservation, or Tailscale |

---

## Security notes

**Nothing here is public, by design.** No tunnel, no port forwarding, no DNS record. Access is your own wifi or Tailscale. That one decision removes most of the attack surface — scanners can't find what isn't reachable.

**The MCP server has no authentication.** Anyone on your wifi can call every tool. Acceptable on a home network with a deliberately narrow toolset, but guests on your wifi have the same access you do. Don't add shell or delete tools without adding auth first.

**File Browser is end-of-life.** Archived 2026-09-01 with known unfixed advisories. LAN-only containment is what makes this tolerable rather than reckless. Migrate when convenient.

**Keys, not passwords.** Disable `PasswordAuthentication` once SSH keys work.

**Scope the NAS root.** Point File Browser and `NAS_ROOT` at a dedicated folder, never `~/storage/shared` or `~/`. Otherwise the web UI and MCP tools reach your photos, messages and Termux home — including your SSH keys.

### Battery health

A phone kept at 100% charge 24/7 will develop a swollen battery within a year or two — a genuine fire risk, not theoretical. Check the `health` field in `battery()` periodically. Options: charge-limiting (needs root), physically removing the battery if the model allows USB power, or treating the phone as consumable and checking monthly. **Do not leave a swollen phone plugged in.**

---

## Known limitations

- **No Docker.** The daemon needs root plus cgroup and overlayfs support that stock Android kernels compile out. Not a workaround situation — even rooted you'd be recompiling a kernel. Use native binaries (most Go tools are static and just work) or proot-distro.
- **No video or camera streaming** through Termux:API. Stills only. For a live feed, run an RTSP app like IP Webcam alongside Termux and pull frames from its local HTTP endpoint.
- **Termux:API is unreachable from inside proot.** Hardware tools need a native Termux process.
- **USB storage is unreachable** without root.
- **Ports below 1024 are blocked** for unprivileged Android apps.
- **Old phone RAM** (3–4GB shared with Android) rules out heavy services. SQLite over Postgres; embedding models over generative ones.
- **The camera may return empty frames with the screen fully off** on some devices.
- **uv is unreliable in Termux.**

---

## Roadmap

- [ ] **Motion-triggered snapshots** — a background loop writing timestamped captures, turning `recent_snapshots` into a real door log rather than a live peek
- [ ] **Semantic search over the NAS** — `sqlite-vec` plus a small embedding model (`all-MiniLM-L6-v2`, ~80MB, milliseconds on CPU). Embeddings on the phone, reasoning in the agent: the phone does retrieval, not generation
- [ ] **Scheduled agent work** — `watch_page(url, condition)` and `remind_me`, so an agent can set something up now that fires at 3am. Agents structurally lack this; an always-on box doesn't
- [ ] **Power-outage alerts** over cellular — the phone has a battery and a SIM, so it can report the mains going down
- [ ] **Replace File Browser** with Copyparty
- [ ] **Merge the two servers** — a thin Termux-native shim the proot server calls for hardware, so one endpoint covers everything
- [ ] **Port to MCP SDK v2** once the client ecosystem catches up

---

## Why this is interesting

Not because an **Android phone** is a good server — a used mini PC is faster, cooler, and takes real disks. The phone wins where its weirdness is the point: it has a battery, so it survives a power cut and can tell you about it. It has a cell radio, so it works where wifi doesn't. It has a camera, a speaker, and a screen. And it cost nothing, because it was already in the drawer.

A **NAS** makes the storage useful. An **MCP** server makes it reachable by an agent that can also see and speak. That combination gives an agent a body in a room — a different thing from a tool that calls an API.

---

## Contributing

Issues and PRs welcome at [Akshat-Gandhi/Drawer](https://github.com/Akshat-Gandhi/Drawer). If you get this running on a phone model or Android version not covered here, a note in the issues is genuinely useful — the failure modes vary a lot by manufacturer.

---

## Licence

MIT.