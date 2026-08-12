#!/data/data/com.termux/files/usr/bin/bash
#
# drawer-start.sh — bring up the NAS and the MCP server.
#
# Safe to run repeatedly: it checks what's already running instead of
# starting a second instance. A second File Browser would fail on the
# database lock ("Error: timeout") and a second MCP server would fail
# on the port.
#
# Usage:
#   ./drawer-start.sh            start anything not already running
#   ./drawer-start.sh status     show what's running, start nothing
#   ./drawer-start.sh stop       stop everything
#   ./drawer-start.sh restart    stop, then start
#
# Also works as a Termux:Boot script — symlink or copy it to
# ~/.termux/boot/ and it runs on reboot.

set -u

# ---------------------------------------------------------------- config

NAS_ROOT="$HOME/storage/shared/fileserver"
FB_DIR="$HOME/fb"
FB_LOG="$FB_DIR/fb.log"

DISTRO="debian"
MCP_DIR="/root/mcpenv/Drawer"
MCP_PYTHON="$MCP_DIR/venv/bin/python"
MCP_SCRIPT="$MCP_DIR/server.py"
MCP_LOG="$HOME/mcp.log"

MCP_PORT=9000
FB_PORT=8080

# ---------------------------------------------------------------- helpers

green() { printf '\033[32m%s\033[0m\n' "$*"; }
red()   { printf '\033[31m%s\033[0m\n' "$*"; }
dim()   { printf '\033[2m%s\033[0m\n' "$*"; }

fb_pid()  { pgrep -f "filebrowser -r" | head -1; }
mcp_pid() { pgrep -f "$MCP_SCRIPT" | head -1; }

lan_ip() {
    ifconfig 2>/dev/null | grep -A1 '^wlan0' | grep -o 'inet [0-9.]*' \
        | awk '{print $2}' | head -1
}

# ---------------------------------------------------------------- actions

start_wakelock() {
    termux-wake-lock 2>/dev/null \
        && green "✓ wake lock held" \
        || red   "✗ wake lock failed — install termux-api, or Android will kill this"
}

start_sshd() {
    if pgrep -x sshd >/dev/null; then
        dim "· sshd already running"
    else
        sshd && green "✓ sshd started on :8022"
    fi
}

start_fb() {
    local pid
    pid=$(fb_pid)
    if [ -n "$pid" ]; then
        dim "· File Browser already running (pid $pid)"
        return
    fi

    if [ ! -d "$NAS_ROOT" ]; then
        red "✗ NAS root missing: $NAS_ROOT"
        red "  run termux-setup-storage on the phone, then mkdir -p that path"
        return 1
    fi

    mkdir -p "$FB_DIR"
    # cd matters: File Browser uses ./filebrowser.db from the working
    # directory, and starting elsewhere silently creates an empty database
    # with a fresh random admin password.
    ( cd "$FB_DIR" && nohup filebrowser -r "$NAS_ROOT" >> "$FB_LOG" 2>&1 & )

    sleep 2
    if [ -n "$(fb_pid)" ]; then
        green "✓ File Browser started on :$FB_PORT"
    else
        red "✗ File Browser failed — tail -20 $FB_LOG"
        return 1
    fi
}

start_mcp() {
    local pid
    pid=$(mcp_pid)
    if [ -n "$pid" ]; then
        dim "· MCP server already running (pid $pid)"
        return
    fi

    nohup proot-distro login "$DISTRO" -- "$MCP_PYTHON" "$MCP_SCRIPT" \
        >> "$MCP_LOG" 2>&1 &

    sleep 4
    if [ -n "$(mcp_pid)" ]; then
        green "✓ MCP server started on :$MCP_PORT"
    else
        red "✗ MCP server failed — tail -20 $MCP_LOG"
        red "  check the path exists: proot-distro login $DISTRO -- ls $MCP_DIR"
        return 1
    fi
}

do_status() {
    local ip fb mcp
    ip=$(lan_ip)
    fb=$(fb_pid)
    mcp=$(mcp_pid)

    echo
    pgrep -x sshd >/dev/null && green "✓ sshd        :8022" || red "✗ sshd        not running"
    [ -n "$fb" ]  && green "✓ File Browser :$FB_PORT  (pid $fb)"  || red "✗ File Browser not running"
    [ -n "$mcp" ] && green "✓ MCP server   :$MCP_PORT  (pid $mcp)" || red "✗ MCP server   not running"

    if [ -n "$ip" ]; then
        echo
        dim "NAS   http://$ip:$FB_PORT"
        dim "MCP   http://$ip:$MCP_PORT/mcp"
        dim "SSH   ssh $(whoami)@$ip -p 8022"
    else
        echo
        red "no wlan0 address — is wifi on?"
    fi
    echo
}

do_stop() {
    pkill -f "filebrowser -r"   && green "✓ File Browser stopped" || dim "· File Browser wasn't running"
    pkill -f "$MCP_SCRIPT"      && green "✓ MCP server stopped"   || dim "· MCP server wasn't running"
    # proot leaves a supervising process behind when its child is killed
    pkill -f "proot-distro login $DISTRO" 2>/dev/null
    termux-wake-unlock 2>/dev/null && dim "· wake lock released"
}

do_start() {
    start_wakelock
    start_sshd
    start_fb
    start_mcp
    do_status
}

# ---------------------------------------------------------------- main

case "${1:-start}" in
    start)   do_start ;;
    stop)    do_stop ;;
    restart) do_stop; sleep 2; do_start ;;
    status)  do_status ;;
    *)
        echo "usage: $0 {start|stop|restart|status}"
        exit 1
        ;;
esac