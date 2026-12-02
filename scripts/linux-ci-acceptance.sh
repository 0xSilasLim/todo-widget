#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p artifacts/linux-ci

# A separate runtime and virtual sink never touch the desktop user's audio.
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR="$(mktemp -d -t todo-widget-ci-XXXXXX)"
chmod 700 "$XDG_RUNTIME_DIR"
mkdir -p "$XDG_RUNTIME_DIR/pulse"
dbus-update-activation-environment DISPLAY XAUTHORITY XDG_RUNTIME_DIR
export PULSE_SERVER="unix:$XDG_RUNTIME_DIR/pulse/native"
pulseaudio -n --daemonize=no --exit-idle-time=-1 --use-pid-file=no \
  --load="module-native-protocol-unix socket=$XDG_RUNTIME_DIR/pulse/native" \
  --load="module-null-sink sink_name=widget_test rate=44100 channels=1" \
  > artifacts/linux-ci/pulse.log 2>&1 &
pulse_pid=$!
openbox > artifacts/linux-ci/openbox.log 2>&1 &
wm_pid=$!
trap 'kill "$pulse_pid" "$wm_pid" 2>/dev/null || true' EXIT
export NO_PROXY="${NO_PROXY:-},127.0.0.1,localhost"
export WEBKIT_DISABLE_DMABUF_RENDERER=1
# The virtual desktop has no user proxy/network settings service. Keep GIO
# from probing host desktop modules; this app has no remote content or API.
export GIO_USE_PROXY_RESOLVER=dummy
export GIO_USE_NETWORK_MONITOR=base
python3 scripts/linux-acceptance.py
