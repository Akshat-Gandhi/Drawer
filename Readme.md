# Drawer

**Turn an old Android phone into a private NAS and an MCP server.**

No root. No custom ROM. No cloud subscription. Nothing exposed to the public internet.

Every developer has a drawer with two or three dead phones in it. Each one is a quad-core ARM machine with 3–6GB of RAM, 128GB of storage, a camera, a speaker, a microphone, GPS, a cellular radio, and a built-in UPS. This project turns one of them into infrastructure you actually use.

There are two halves, and you can stop after the first:

- **Part A — the NAS.** File storage on the phone with a web UI, per-user folders, reachable from your laptop and phone.
- **Part B — the MCP server.** Fifteen tools that let Claude Code (or any MCP client) read those files, take a photo, speak out loud, and report on the phone itself.

```
┌──────────────┐    LAN / Tailscale     ┌───────────────────────────┐
│  Claude Code │ ─────────────────────▶ │  Drawer (Android phone)   │
│  / MCP client│      HTTP :9000        │                           │
└──────────────┘                        │  ├── MCP server  :9000    │
                                        │  ├── File Browser :8080   │
┌──────────────┐                        │  ├── OpenSSH      :8022   │
│  Any browser │ ─────────────────────▶ │  └── Termux:API bridge    │
│  on your LAN │      HTTP :8080        │      camera · speaker     │
└──────────────┘                        │      battery · sensors    │
                                        └───────────────────────────┘
```

**Everything here stays private.** Access is over your own wifi, or over Tailscale when you're away. There is no public URL, no port forwarding, and nothing for an internet scanner to find.

---

## Table of contents

- [Requirements](#requirements)
- [Setup — Termux](#setup--termux)
- [Setup — SSH access](#setup--ssh-access)
- [Setup — Storage](#setup--storage)
- **[Part A — Build the NAS](#part-a--build-the-nas)**
- **[Part B — Build the MCP server](#part-b--build-the-mcp-server)**
- [Private remote access with Tailscale](#private-remote-access-with-tailscale)
- [Making it survive reboots](#making-it-survive-reboots)
- [Tool reference](#tool-reference)
- [Troubleshooting](#troubleshooting)
- [Security notes](#security-notes)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)

---

## Requirements

- An **Android phone**, Android 7+ (arm64). Anything from ~2017 onward works.
- A laptop to drive it from. This guide uses WSL on Windows; macOS and Linux are identical minus the WSL notes.
- Both on the same wifi to start.
- A charger the phone can stay on — but read [battery health](#battery-health) before leaving it plugged in forever.

---

## Setup — Termux

### Do not install from the Play Store

Three separately-signed builds of Termux exist — Play Store, F-Droid, and GitHub — and **Android will not let apps from different signing sources talk to each other.** The Play Store build cannot load the addon apps, which means no camera, no speaker, no sensors, and no boot persistence. If you install the wrong one you'll hit this and be confused:

```
Termux:API is not yet available on Google Play
```

Install all three APKs from **GitHub**:

| App | Repo | Why |
|---|---|---|
| Termux | `github.com/termux/termux-app` | The terminal itself |
| Termux:API | `github.com/termux/termux-api` | Camera, TTS, sensors, notifications |
| Termux:Boot | `github.com/termux/termux-boot` | Restarts services after a reboot |

Take the `arm64-v8a` APK from the **Assets** dropdown of the latest release. Filenames look like `termux-app_v0.118.x+github-debug_arm64-v8a.apk` — "debug" is just how the project signs GitHub builds.

Play Protect will flag them. Tap **More details → Install anyway**, or temporarily disable scanning in Play Store → Profile → Play Protect → gear → off, then **turn it back on**.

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

Then **Settings → Apps → Termux → Battery → Unrestricted**, and the same for Termux:API. On Xiaomi, Samsung, Oppo and OnePlus there's usually a second, more aggressive "auto-launch" or "battery saver" menu — whitelist Termux there too.

Verify the API bridge:

```bash
termux-battery-status
```

JSON means it works. Nothing means the Termux:API **app** is missing — `pkg install termux-api` only installs the command-line half.

---

## Setup — SSH access

### On the phone

```bash
whoami          # e.g. u0_a709 — note it, you cannot change it
passwd          # temporary; you'll disable passwords shortly
sshd            # prints nothing on success
pgrep sshd      # should print a PID
ifconfig        # find your 192.168.x.x under wlan0
```

Two things that trip people up:

- **The port is 8022, not 22.** Android blocks ports below 1024 for unprivileged apps.
- **There is no root, no `sudo`, no `useradd`.** Termux is an ordinary Android app and `u0_aXXX` is the sandbox UID the OS assigned it. That single user is the only account that will ever exist.

`ifconfig` warns `cannot open /proc/net/dev (Permission denied)` — harmless, that only blocks traffic *statistics*. Note that in this limited mode `ifconfig wlan0` returns nothing; plain `ifconfig` works.

### From your laptop

```bash
ssh u0_a709@192.168.1.42 -p 8022
```

### Switch to keys

```bash
ssh-keygen -t ed25519                       # on your laptop
ssh-copy-id -p 8022 u0_a709@192.168.1.42
```

Your private key never leaves your laptop — authentication works by proving you can decrypt a challenge encrypted with your public key. Confirm key auth works **before** disabling passwords, or you'll be fixing it on the phone's touchscreen:

```bash
echo "PasswordAuthentication no" >> $PREFIX/etc/ssh/sshd_config
pkill sshd && sshd
```

### Make it one word

`~/.ssh/config` on your laptop:

```
Host phone
    HostName 192.168.1.42
    User u0_a709
    Port 8022
    ServerAliveInterval 60
    LocalForward 8080 localhost:8080
```

```bash
chmod 600 ~/.ssh/config
```

`ServerAliveInterval` stops Android silently dropping idle sessions. `LocalForward` tunnels the NAS web UI to `localhost:8080` on your laptop.

Now: `ssh phone`.

> **Set a DHCP reservation** for the phone's MAC in your router, or the IP drifts and this config goes stale every few days.

---

## Setup — Storage

Termux's home (`/data/data/com.termux/files/home`) is a private sandbox invisible to every other app, including your file manager and gallery. To reach the phone's real storage:

```bash
termux-setup-storage
```

**Run this in the Termux app on the phone, not over SSH.** The Android permission dialog needs a foreground window; over SSH the request is dropped silently and the command returns instantly having done nothing.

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

Files and folders created from a shell are **invisible to Android's file manager and gallery** until the media index catches up. The directory exists — the index doesn't know:

```bash
termux-media-scan -r ~/storage/shared/fileserver
```

Cosmetic only. The NAS and SSH read the filesystem directly and don't care.

### USB storage

Android auto-mounts USB drives under `/mnt/media_rw/...`, which **unrooted Termux cannot read.** There's no clean workaround. USB-OTG also occupies the charging port, so you'd need a powered OTG hub with pass-through charging or the phone dies. If external storage is central to your plan, budget for rooting. Otherwise internal storage (64–256GB on most old phones) is plenty.

---

# Part A — Build the NAS

The goal: private file storage on the **Android phone**, with a web UI, reachable from any device on your wifi.

> ⚠️ **File Browser is archived as of 2026-09-01** — no further releases, no security fixes, known unfixed advisories. It's used here because it installs in one command and proves the stack works. Since this deployment is LAN-only and never publicly exposed, the risk is contained — but plan to migrate to [Copyparty](https://github.com/9001/copyparty) (single Python file, very Termux-friendly) or [Filestash](https://github.com/mickael-kerjean/filestash).

### Install

The Docker image is just a static Go binary in a wrapper, and the official installer detects Termux and installs to `$PREFIX/bin`:

```bash
curl -fsSL https://raw.githubusercontent.com/filebrowser/get/master/get.sh | bash
```

No Docker needed — see [why Docker doesn't run](#known-limitations).

### Configure

```bash
mkdir -p ~/fb && cd ~/fb
filebrowser config init
filebrowser config set --address 0.0.0.0 --port 8080
filebrowser users add admin 'atleast12characters' --perm.admin
filebrowser users ls
```

### Run

```bash
filebrowser -r ~/storage/shared/fileserver
```

Open `http://<phone-ip>:8080` from any device on your wifi.

The `-r` flag sets the served root. Point it at a dedicated folder rather than `~/storage/shared` — File Browser cannot navigate above its root, so this is a real boundary that keeps your photos, WhatsApp media and app data out of the web UI.

### Four things that will confuse you

**`--address 0.0.0.0` is mandatory.** The default is `127.0.0.1` and you'll get connection refused from every other device.

**Passwords must be 12+ characters.** Shorter ones are rejected — and the web UI often still says "user updated". Set passwords from the CLI where the error is visible, then verify with `users ls`.

**The database is per-directory.** File Browser uses `./filebrowser.db` relative to your working directory. Run a command from the wrong folder and it silently creates a *new empty database* with a fresh auto-generated admin. If `users ls` shows unexpected results, read the `Using database:` line in the output. Always `cd ~/fb` first.

**Only one process can hold the database.** `Error: timeout` from any CLI command means the server is running:

```bash
pkill filebrowser
filebrowser users update 2 --password 'newpassword123'
nohup filebrowser -r ~/storage/shared/fileserver > ~/fb/fb.log 2>&1 &
```

### Per-user folders

Each user has a **scope** — a path relative to the server root they cannot navigate above:

```bash
mkdir -p ~/storage/shared/fileserver/rahul
filebrowser users add rahul 'theirpassword12' --scope /rahul
```

That user sees only their folder; admin sees everything. Don't add `--perm.admin` to a scoped user — admins bypass scope entirely. This is an application-level boundary, not a filesystem one; anyone with SSH sees everything regardless.

### Background it

```bash
nohup filebrowser -r ~/storage/shared/fileserver > ~/fb/fb.log 2>&1 &
pgrep -a filebrowser
```

Or `tmux` if you'd rather keep a real terminal:

```bash
pkg install tmux -y
tmux new -s fb
# Ctrl+B then D to detach; tmux attach -t fb to return
```

**Part A is done.** You have a working NAS. Stop here if that's all you wanted.

---

# Part B — Build the MCP server

The goal: let Claude Code read the NAS and use the phone's hardware.

MCP (Model Context Protocol) lets an AI agent call typed, named tools. Hosting one on an **Android phone** gives an agent access to things no cloud server has: a camera, a speaker, a battery, and a room to be in.

### Install

```bash
pkg install ffmpeg -y            # optional, shrinks door photos
mkdir -p ~/mcp && cd ~/mcp
# copy server.py, requirements.txt and .env.example here
pip install -r requirements.txt
cp .env.example .env
```

Configuration lives in `.env`, not in the script:

```bash
PORT=9000
HOST=0.0.0.0
NAS_ROOT=/data/data/com.termux/files/home/storage/shared/fileserver
FILEBROWSER_URL=http://192.168.1.42:8080   # your phone's IP
```

`NAS_ROOT` should match the `-r` flag you gave File Browser — that's what makes the MCP file tools and the NAS web UI two views of the same storage. On Termux the tilde in `~/storage/...` won't reliably expand for a service run outside an interactive shell, so the example uses the absolute path; on the Debian/proot path, set it explicitly too — `expanduser("~")` there resolves to the container's `/root`, not Termux's home.

### Run

```bash
python server.py
```

### Connect Claude Code

```bash
claude mcp add --transport http phone http://192.168.1.42:9000/mcp
claude mcp list
```

Use `--transport http` for anything remote; `stdio` only works for processes on the same machine, and getting this wrong is the usual reason a setup silently fails to connect.

Then just ask:

```
> what's in the fileserver folder?
> find every pdf on the NAS
> read notes/shopping.md
> who's at the door?
> say "dinner is ready" out loud
> what's the phone's battery and storage?
```

### If pip fights you

Some Python packages have Rust or C extensions with no Android wheels. `watchfiles` (a `fastmcp` dependency) is the usual culprit:

```
Target triple not supported by rustup: aarch64-unknown-linux-android
```

Install Termux's own Rust, which does support Android:

```bash
pkg install rust binutils build-essential python-dev -y
```

Or stick with the official `mcp` SDK above, which has lighter dependencies. For scientific packages always check `pkg search` before pip — `pkg install python-numpy` works where `pip install numpy` compiles for twenty minutes and fails.

**On uv:** it doesn't reliably work in Termux. The official installer refuses `aarch64-linux-android` outright, and the Termux package has known interpreter-detection problems. If you want to try it, `pkg install uv` then set `UV_PYTHON_DOWNLOADS=never` and `UV_PYTHON=$PREFIX/bin/python3` — uv's managed interpreters are glibc builds that can't run on Android's bionic libc. Otherwise just use pip; you're installing one package on a machine where the bottleneck is ARM CPU, not resolver speed.

---

## Private remote access with Tailscale

To reach the NAS and MCP server when you're not home — without exposing anything publicly.

Install the **Tailscale app from the Play Store** on the phone (not the Termux package), and Tailscale for Windows on your laptop — not inside WSL; the Windows app shares its connection with WSL automatically. Sign in to the same account on both.

Each device gets a permanent `100.x.x.x` address:

```bash
ssh u0_a709@100.x.x.x -p 8022
claude mcp add --transport http phone http://100.x.x.x:9000/mcp
```

NAS web UI at `http://100.x.x.x:8080`.

Why this and not a public tunnel:

- Works behind CGNAT, which most Indian ISPs use — port forwarding often isn't even possible
- No open ports, nothing for internet scanners to find
- End-to-end encrypted, traffic usually goes device-to-device
- The address is **stable**, so your SSH config and MCP registration stop going stale when your LAN IP drifts

Mark Tailscale battery-unrestricted too, and expect faster drain when running a VPN plus servers on cellular.

---

## Making it survive reboots

### Termux:Boot

Install and **open the app once** so Android registers it, then:

```bash
mkdir -p ~/.termux/boot
cat > ~/.termux/boot/start.sh <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
sshd
cd ~/fb && nohup filebrowser -r ~/storage/shared/fileserver > ~/fb/fb.log 2>&1 &
cd ~/mcp && nohup python server.py > ~/mcp/mcp.log 2>&1 &
EOF
chmod +x ~/.termux/boot/start.sh
```

Reboot and verify with `pgrep -a sshd filebrowser python`.

### termux-services (auto-restart)

`nohup` survives an SSH disconnect but not a crash:

```bash
pkg install termux-services -y
# log out and back in
sv-enable filebrowser
```

Closest Termux gets to `restart: unless-stopped`.

---

## Tool reference

`server.py` exposes fifteen tools.

### NAS / files

| Tool | Does |
|---|---|
| `list_files(subpath)` | Directory listing with sizes and timestamps |
| `search_files(pattern)` | Recursive glob search — `*.pdf`, `invoice*` |
| `read_text_file(subpath)` | Read notes, configs, logs, CSV |
| `save_note(name, content)` | Write a markdown note into `notes/` |
| `storage_info()` | Free and used space on the NAS volume |

### Hardware

| Tool | Does |
|---|---|
| `check_door(camera)` | Takes a photo now, returns a viewable link |
| `recent_snapshots(limit)` | Lists recent captures, newest first |
| `speak(text, pitch, rate)` | Says something out loud through the speaker |
| `notify(title, message)` | Pushes to the Android notification tray |
| `find_phone(seconds)` | Vibrates and announces itself |
| `torch(on)` | Flashlight |

### Status

| Tool | Does |
|---|---|
| `battery()` | Percentage, charging state, temperature, health |
| `phone_status()` | One-shot overview of everything |
| `wifi_info()` | SSID, IP, signal strength, link speed |
| `clipboard(text)` | Read or set the phone's clipboard |

### Design decisions

**Photos return links, not base64.** A 3MB image encoded into an MCP response would blow out the context window. `check_door` saves to `snapshots/`, optionally downscales with ffmpeg, and returns a File Browser URL — which is why Part A is worth doing before Part B.

**Every file path goes through `safe_path()`,** which resolves the target and rejects anything outside `NAS_ROOT`. Without it, `../../.ssh/id_ed25519` would be readable by anyone on your wifi.

**There is deliberately no `run_command` or `delete_file` tool.** On an unauthenticated LAN service those amount to a remote shell.

**`check_door` answers "right now", not "what happened".** Termux:API opens the camera, captures, and releases — no video, no stream, 2–5 seconds per call. For a real door log you want a background motion loop writing timestamped files that `recent_snapshots` reads. See [Roadmap](#roadmap).

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Termux:API is not yet available on Google Play` | Play Store build installed | Reinstall all three APKs from GitHub |
| `termux-battery-status` returns nothing | Termux:API **app** missing | Install the APK; `pkg install termux-api` is only half |
| Termux dies when screen sleeps | Android battery optimisation | `termux-wake-lock` + set app to Unrestricted |
| `ssh: connection refused` | `sshd` not running | `sshd`, verify with `pgrep sshd` |
| SSH hangs with no response | Wrong IP, or guest wifi isolation | Check `ifconfig`, use the main network |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | Termux reinstalled, new host key | `ssh-keygen -R "[ip]:8022"` |
| `termux-setup-storage` does nothing | Run over SSH — no foreground window | Run it in the Termux app on the phone |
| Folder missing in file manager | MediaStore index stale | `termux-media-scan -r <path>`, or reboot |
| Photo shows a broken-image icon | Gallery can't read Termux's sandbox | Copy to `~/storage/shared/`, then media-scan |
| NAS "wrong credentials" | Password under 12 chars, silently rejected | Set from CLI, verify with `users ls` |
| `filebrowser: Error: timeout` | Server holds the database lock | `pkill filebrowser` first |
| `users ls` shows the wrong users | Wrong working directory → new empty DB | `cd ~/fb` first; check the `Using database:` line |
| Web UI unreachable from laptop | Bound to `127.0.0.1` | `config set --address 0.0.0.0` |
| MCP server won't connect | Wrong transport | Use `--transport http`, not `stdio` |
| `Target triple not supported by rustup` | pip building a Rust extension | `pkg install rust binutils` |
| Everything breaks after a few days | LAN IP changed | DHCP reservation, or use Tailscale |

---

## Security notes

This puts a general-purpose computer with a camera and a microphone on your network. Some of it deserves thought.

**Nothing here is public, by design.** No tunnel, no port forwarding, no DNS record. Access is your own wifi or Tailscale. That single decision removes most of the attack surface — internet scanners can't find what isn't reachable.

**The MCP server has no authentication.** Anyone on your wifi can call every tool. That's acceptable on a home network with a deliberately narrow toolset, but guests on your wifi have the same access you do. Don't add shell or delete tools without adding auth first.

**File Browser is end-of-life.** Archived 2026-09-01 with known unfixed advisories. LAN-only containment is what makes this tolerable rather than reckless — it would be a bad idea to expose it publicly. Migrate when convenient.

**Keys, not passwords.** Disable `PasswordAuthentication` once SSH keys work.

**Scope the NAS root.** Point File Browser and `NAS_ROOT` at a dedicated folder, never at `~/storage/shared` or `~/`. Otherwise the web UI and the MCP tools can reach your photos, messages and Termux home.

### Battery health

A phone kept at 100% charge 24/7 will develop a swollen battery within a year or two — a genuine fire risk, not a theoretical one. Check the `health` field in `battery()` periodically. Options: charge-limiting (needs root), physically removing the battery if the model allows USB power, or treating the phone as consumable and checking monthly. **Do not leave a swollen phone plugged in.**

---

## Known limitations

- **No Docker.** The daemon needs root, plus cgroup and overlayfs support that stock Android kernels compile out. Not a workaround situation — even rooted, you'd be recompiling a kernel. Use native binaries (most Go tools are static and just work) or `proot-distro` for a real Debian userland at a ~30% syscall-interception cost.
- **No video or camera streaming** through Termux:API. Stills only. For a live feed, run an RTSP app like IP Webcam alongside Termux and pull frames from its local HTTP endpoint.
- **USB storage is unreachable** without root.
- **Ports below 1024 are blocked** for unprivileged Android apps.
- **Old phone RAM** (3–4GB shared with Android) rules out heavy services. SQLite over Postgres; embedding models over generative ones.
- **The camera may return empty frames with the screen fully off** on some devices. Test before relying on it unattended.
- **uv is unreliable in Termux.** See [above](#if-pip-fights-you).

---

## Roadmap

- [ ] **Motion-triggered snapshots** — a background loop writing timestamped captures, turning `recent_snapshots` into a real door log rather than a live peek
- [ ] **Semantic search over the NAS** — `sqlite-vec` plus a small embedding model (`all-MiniLM-L6-v2`, ~80MB, milliseconds on CPU). Embeddings on the phone, reasoning in the agent: the phone should do retrieval, not generation
- [ ] **Scheduled agent work** — `watch_page(url, condition)` and `remind_me`, so an agent can set something up now that fires at 3am. Agents structurally lack this; an always-on box doesn't
- [ ] **Power-outage alerts** over cellular — the phone has a battery and a SIM, so it can report the mains going down
- [ ] **Replace File Browser** with Copyparty
- [ ] **Auto-import** photos from `~/storage/dcim` into the NAS on a schedule

---

## Why this is interesting

Not because an **Android phone** is a good server — a used mini PC is faster, cooler, and takes real disks. The phone wins where its weirdness is the point: it has a battery, so it survives a power cut and can tell you about it. It has a cell radio, so it works where wifi doesn't. It has a camera, a speaker, and a screen. And it cost nothing, because it was already in the drawer.

A **NAS** makes the storage useful. An **MCP** server makes it reachable by an agent that can also see and speak. That combination gives an agent a body in a room, which is a different thing from a tool that calls an API.

---

## Licence

MIT. Do what you like.