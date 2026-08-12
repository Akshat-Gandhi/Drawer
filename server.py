#!/usr/bin/env python3
"""
Phone MCP server — exposes Termux:API hardware and NAS file tools.

Run:  python server.py
Add:  claude mcp add --transport http phone http://<phone-ip>:9000/mcp

NOTE: there is no authentication. Anyone on your LAN can call these tools.
Keep this off the public internet.
"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from dotenv import load_dotenv
from mcp.server import MCPServer

# ---------------------------------------------------------------- config

load_dotenv()

PORT = int(os.environ.get("PORT", 9000))
HOST = os.environ.get("HOST", "0.0.0.0")
NAS_ROOT = Path(os.path.expanduser(os.environ.get(
    "NAS_ROOT", "/data/data/com.termux/files/home/storage/shared/fileserver"
))).resolve()
SNAP_DIR = NAS_ROOT / "snapshots"
FILEBROWSER_URL = os.environ.get("FILEBROWSER_URL", "http://192.168.29.131:8080")

SNAP_DIR.mkdir(parents=True, exist_ok=True)

mcp = MCPServer("phone")


# ---------------------------------------------------------------- helpers

def run(cmd: list[str], timeout: int = 30) -> str:
    """Run a command, return stdout, raise a readable error on failure."""
    try:
        out = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        raise RuntimeError(
            f"{cmd[0]} not found. Is termux-api installed and the "
            f"Termux:API app present?"
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{cmd[0]} timed out after {timeout}s")
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or f"{cmd[0]} failed")
    return out.stdout.strip()


def safe_path(subpath: str) -> Path:
    """Resolve subpath inside NAS_ROOT, refusing anything that escapes it."""
    target = (NAS_ROOT / subpath.lstrip("/")).resolve()
    if target != NAS_ROOT and NAS_ROOT not in target.parents:
        raise ValueError("Path is outside the NAS root")
    return target


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}PB"


# ---------------------------------------------------------------- door / camera

@mcp.tool()
def check_door(camera: str = "back") -> str:
    """Take a photo right now and return a viewable link.

    Use this to see who is at the door or what is happening near the phone.
    camera: "back" or "front".
    """
    cam_id = "0" if camera == "back" else "1"
    name = f"door_{time.strftime('%Y%m%d_%H%M%S')}.jpg"
    path = SNAP_DIR / name

    run(["termux-camera-photo", "-c", cam_id, str(path)], timeout=45)

    if not path.exists() or path.stat().st_size < 1000:
        raise RuntimeError("Capture failed — camera may be in use or screen off")

    # Shrink so the link loads fast; keep the original if ffmpeg is missing.
    if shutil.which("ffmpeg"):
        small = path.with_name(path.stem + "_s.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(path), "-vf", "scale=800:-1",
             "-q:v", "6", str(small)],
            capture_output=True, timeout=60,
        )
        if small.exists() and small.stat().st_size > 1000:
            path.unlink(missing_ok=True)
            path = small

    rel = path.relative_to(NAS_ROOT)
    return (
        f"Photo taken: {path.name} ({human(path.stat().st_size)})\n"
        f"View: {FILEBROWSER_URL}/files/{rel}"
    )


@mcp.tool()
def recent_snapshots(limit: int = 10) -> str:
    """List the most recent photos taken by check_door, newest first."""
    shots = sorted(
        SNAP_DIR.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True
    )[:limit]
    if not shots:
        return "No snapshots yet."
    return "\n".join(
        f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(p.stat().st_mtime))}  "
        f"{p.name}  ({human(p.stat().st_size)})"
        for p in shots
    )


# ---------------------------------------------------------------- speaker / alerts

@mcp.tool()
def speak(text: str, pitch: float = 1.0, rate: float = 1.0) -> str:
    """Say something out loud through the phone's speaker.

    Useful for announcing things to whoever is near the phone.
    """
    if not text.strip():
        raise ValueError("Nothing to say")
    run(["termux-tts-speak", "-p", str(pitch), "-r", str(rate), text], timeout=60)
    return f"Spoke: {text}"


@mcp.tool()
def notify(title: str, message: str = "") -> str:
    """Push a notification to the phone's notification tray."""
    run(["termux-notification", "-t", title, "-c", message])
    return f"Notified: {title}"


@mcp.tool()
def find_phone(seconds: int = 5) -> str:
    """Vibrate the phone and beep so you can locate it in the house."""
    run(["termux-vibrate", "-d", str(seconds * 1000), "-f"])
    run(["termux-tts-speak", "I am over here"], timeout=30)
    return f"Vibrating for {seconds}s"


@mcp.tool()
def torch(on: bool = True) -> str:
    """Turn the phone's flashlight on or off."""
    run(["termux-torch", "on" if on else "off"])
    return f"Torch {'on' if on else 'off'}"


# ---------------------------------------------------------------- status

@mcp.tool()
def battery() -> str:
    """Get battery percentage, charging state, temperature and health."""
    data = json.loads(run(["termux-battery-status"]))
    return (
        f"{data['percentage']}%  {data['status'].lower()}  "
        f"{data['temperature']:.1f}°C  health={data['health'].lower()}"
    )


@mcp.tool()
def storage_info() -> str:
    """Report free and used space on the NAS volume."""
    total, used, free = shutil.disk_usage(NAS_ROOT)
    pct = used / total * 100
    return (
        f"NAS root: {NAS_ROOT}\n"
        f"Used {human(used)} of {human(total)} ({pct:.0f}%) — {human(free)} free"
    )


@mcp.tool()
def phone_status() -> str:
    """One-shot overview: battery, storage, uptime and wifi."""
    parts = []
    for label, fn in (("Battery", battery), ("Storage", storage_info)):
        try:
            parts.append(f"{label}: {fn()}")
        except Exception as exc:
            parts.append(f"{label}: unavailable ({exc})")
    try:
        parts.append("Uptime: " + run(["uptime", "-p"]))
    except Exception:
        pass
    return "\n".join(parts)


# ---------------------------------------------------------------- NAS files

@mcp.tool()
def list_files(subpath: str = "") -> str:
    """List files and folders in the NAS, relative to the server root."""
    target = safe_path(subpath)
    if not target.exists():
        raise ValueError(f"No such path: {subpath}")
    if target.is_file():
        return f"{target.name}  {human(target.stat().st_size)}"

    rows = []
    for p in sorted(target.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
        mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))
        if p.is_dir():
            rows.append(f"{mtime}  <dir>   {p.name}/")
        else:
            rows.append(f"{mtime}  {human(p.stat().st_size):>7}  {p.name}")
    return "\n".join(rows) or "(empty)"


@mcp.tool()
def search_files(pattern: str, subpath: str = "") -> str:
    """Find files anywhere under the NAS whose name matches a glob pattern.

    Example patterns: "*.pdf", "invoice*", "*2026*"
    """
    root = safe_path(subpath)
    hits = sorted(root.rglob(pattern))[:100]
    if not hits:
        return f"No matches for {pattern!r}"
    return "\n".join(
        f"{h.relative_to(NAS_ROOT)}  ({human(h.stat().st_size)})"
        for h in hits if h.is_file()
    )


@mcp.tool()
def read_text_file(subpath: str, max_chars: int = 8000) -> str:
    """Read a text file from the NAS (notes, configs, logs, csv)."""
    target = safe_path(subpath)
    if not target.is_file():
        raise ValueError(f"Not a file: {subpath}")
    if target.stat().st_size > 5_000_000:
        raise ValueError("File too large to read inline")
    text = target.read_text(errors="replace")
    if len(text) > max_chars:
        return text[:max_chars] + f"\n\n[truncated, {len(text)} chars total]"
    return text


@mcp.tool()
def save_note(name: str, content: str) -> str:
    """Save a text note into the NAS notes folder."""
    if "/" in name or "\\" in name:
        raise ValueError("Name cannot contain path separators")
    notes = NAS_ROOT / "notes"
    notes.mkdir(exist_ok=True)
    path = notes / (name if name.endswith(".md") else f"{name}.md")
    path.write_text(content)
    return f"Saved {path.relative_to(NAS_ROOT)} ({len(content)} chars)"


# ---------------------------------------------------------------- misc

@mcp.tool()
def clipboard(text: str = "") -> str:
    """Read the phone's clipboard, or set it when text is provided."""
    if text:
        run(["termux-clipboard-set", text])
        return "Clipboard set"
    return run(["termux-clipboard-get"]) or "(clipboard empty)"


@mcp.tool()
def wifi_info() -> str:
    """Show which wifi network the phone is on and its signal strength."""
    data = json.loads(run(["termux-wifi-connectioninfo"]))
    return (
        f"SSID: {data.get('ssid')}  "
        f"IP: {data.get('ip')}  "
        f"RSSI: {data.get('rssi')} dBm  "
        f"link: {data.get('link_speed_mbps')} Mbps"
    )


if __name__ == "__main__":
    print(f"NAS root: {NAS_ROOT}")
    print(f"Serving MCP on http://{HOST}:{PORT}/mcp")
    mcp.run(transport="streamable-http", host=HOST, port=PORT)