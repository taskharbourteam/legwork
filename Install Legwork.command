#!/bin/bash
# Install Legwork.command
#
# Double-click this file (right-click > Open the first time, because it is not signed by Apple).
# It checks your Mac, sets up what is missing, tells you what it is doing, and puts Legwork in Applications.
#
# What it does, in order:
#   1. Checks you are on a Mac with enough memory and disk space, and picks an AI model that fits.
#   2. Installs "uv" (the tool that runs the app) if you do not have it, from astral.sh.
#   3. Checks for Ollama (the program that runs the AI on your Mac). If it is missing it opens the download page.
#   4. Downloads the AI model through Ollama (several GB, this is the slow part).
#   5. Installs the app's Python packages into this folder (a hidden .venv folder).
#   6. Puts a Legwork icon in Applications (or ~/Applications) and opens the app.
#
# Nothing here needs an administrator password. A log is saved to ~/Legwork/install.log.
# Set LEGWORK_DRY_RUN=1 to see what it would do without changing anything.

set -u

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
# Earlier test versions kept data in ~/Groundwork/data; keep using it if it is there and the new folder is not.
DATA_DIR="${LEGWORK_DATA:-$HOME/Legwork/data}"
if [ -z "${LEGWORK_DATA:-}" ] && [ ! -d "$HOME/Legwork/data" ] && [ -d "$HOME/Groundwork/data" ]; then DATA_DIR="$HOME/Groundwork/data"; fi
LOG_DIR="$HOME/Legwork"
LOG="$LOG_DIR/install.log"
DRY="${LEGWORK_DRY_RUN:-0}"
OLLAMA_URL="http://127.0.0.1:11434"

# ---- model choice (the same thresholds as the setup check inside the app) ------------------------------------
# Download sizes are approximate; Ollama shows the exact size when it starts the download.
choose_model() {  # $1 = memory in whole GB; prints "model|approx download GB"
  local ram="$1"
  if   [ "$ram" -ge 16 ]; then echo "gpt-oss:20b|14"
  elif [ "$ram" -ge 12 ]; then echo "gemma3:12b|8"
  elif [ "$ram" -ge 8  ]; then echo "llama3.1:8b|5"
  else echo "none|0"
  fi
}

# ---- small helpers -------------------------------------------------------------------------------------------
say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
pause_close() { printf '\nPress Return to close this window. '; read -r _ || true; }
fail() {
  printf '\nSomething stopped the install:\n  %s\n' "$1"
  printf '\nNothing is broken. Fix the point above and double-click the installer again, it will pick up where it stopped.\n'
  printf 'The log is at %s if you want to send it to someone for help.\n' "$LOG"
  pause_close
  exit 1
}
run() {  # run a command, or only print it in dry-run mode
  if [ "$DRY" = "1" ]; then printf '[dry run] %s\n' "$*"; return 0; fi
  "$@"
}
ollama_up() { curl -s -m 2 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; }
find_ollama() {
  local p
  p="$(command -v ollama 2>/dev/null)" && [ -n "$p" ] && { echo "$p"; return 0; }
  for p in /Applications/Ollama.app/Contents/Resources/ollama "$HOME/Applications/Ollama.app/Contents/Resources/ollama" /usr/local/bin/ollama /opt/homebrew/bin/ollama; do
    [ -x "$p" ] && { echo "$p"; return 0; }
  done
  return 1
}
find_uv() {
  local p
  p="$(command -v uv 2>/dev/null)" && [ -n "$p" ] && { echo "$p"; return 0; }
  for p in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv; do
    [ -x "$p" ] && { echo "$p"; return 0; }
  done
  return 1
}

write_launcher() {  # $1 = path of the Legwork.app to create
  local app="$1"
  rm -rf "$app" 2>/dev/null
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources" || return 1
  printf '%s\n' "$APP_DIR" > "$app/Contents/Resources/app_dir"

  cat > "$app/Contents/Info.plist" <<'PLIST_EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Legwork</string>
  <key>CFBundleDisplayName</key><string>Legwork</string>
  <key>CFBundleIdentifier</key><string>app.legwork.launcher</string>
  <key>CFBundleExecutable</key><string>Legwork</string>
  <key>CFBundleIconFile</key><string>Legwork</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>0.1.0</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>LSUIElement</key><true/>
</dict>
</plist>
PLIST_EOF

  cat > "$app/Contents/MacOS/Legwork" <<'LAUNCHER_EOF'
#!/bin/bash
# Starts Legwork: wakes Ollama if needed, starts the app in the background, opens it in the browser.
RES="$(cd "$(dirname "$0")/../Resources" && pwd)"
APP_DIR="$(cat "$RES/app_dir" 2>/dev/null)"
DATA="${LEGWORK_DATA:-$HOME/Legwork/data}"
if [ -z "${LEGWORK_DATA:-}" ] && [ ! -d "$HOME/Legwork/data" ] && [ -d "$HOME/Groundwork/data" ]; then DATA="$HOME/Groundwork/data"; fi
mkdir -p "$DATA"
LOG="$DATA/server.log"

alert() { osascript -e "display dialog \"$1\" buttons {\"OK\"} with title \"Legwork\"" >/dev/null 2>&1; }

if [ -z "$APP_DIR" ] || [ ! -x "$APP_DIR/.venv/bin/python" ]; then
  alert "Legwork cannot find its files. If you moved or deleted the Legwork folder, double-click Install Legwork.command again."
  exit 1
fi

if ! curl -s -m 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  open -g -a Ollama >/dev/null 2>&1
  for _ in $(seq 1 30); do
    sleep 1
    curl -s -m 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
  done
fi

cd "$APP_DIR" || exit 1
# If Legwork is already running this just brings the page back; otherwise it starts the server and opens the page.
nohup "$APP_DIR/.venv/bin/python" -m legwork >> "$LOG" 2>&1 < /dev/null &
disown 2>/dev/null
exit 0
LAUNCHER_EOF
  chmod +x "$app/Contents/MacOS/Legwork"

  if command -v iconutil >/dev/null 2>&1 && [ -d "$APP_DIR/assets/icon/Legwork.iconset" ]; then
    iconutil -c icns "$APP_DIR/assets/icon/Legwork.iconset" -o "$app/Contents/Resources/Legwork.icns" 2>/dev/null || true
  fi
  return 0
}

# ---- main ----------------------------------------------------------------------------------------------------
main() {
  mkdir -p "$LOG_DIR"
  exec > >(tee -a "$LOG") 2>&1

  clear 2>/dev/null
  say "Legwork installer"
  say "This folder: $APP_DIR"
  [ "$DRY" = "1" ] && say "(dry run: nothing will be changed)"

  step "1 of 6. Checking this Mac"
  [ "$(uname -s)" = "Darwin" ] || fail "Legwork's installer is for macOS. This computer reports $(uname -s). The app is only tested on a Mac."
  [ -f "$APP_DIR/pyproject.toml" ] || fail "This installer must stay inside the unzipped Legwork folder, next to pyproject.toml. Unzip the download again and open the installer from there."
  local os_ver mem_bytes ram free_gb pick model dl_gb need_gb
  os_ver="$(sw_vers -productVersion 2>/dev/null || echo unknown)"
  mem_bytes="$(sysctl -n hw.memsize 2>/dev/null || echo 0)"
  ram=$(( mem_bytes / 1073741824 ))
  free_gb="$(df -k "$HOME" | awk 'NR==2 {print int($4/1048576)}')"
  say "macOS $os_ver, $(uname -m), ${ram} GB memory, ${free_gb} GB free disk space."

  pick="$(choose_model "$ram")"
  model="${LEGWORK_MODEL:-${pick%%|*}}"
  dl_gb="${pick##*|}"
  if [ "${pick%%|*}" = "none" ] && [ -z "${LEGWORK_MODEL:-}" ]; then
    fail "This Mac has ${ram} GB of memory. Legwork needs at least 8 GB to run a local AI model."
  fi
  [ -n "${LEGWORK_MODEL:-}" ] && dl_gb=10
  need_gb=$(( dl_gb + 3 ))
  [ "$free_gb" -ge "$need_gb" ] || fail "About ${need_gb} GB of free disk space is needed (the AI model is roughly ${dl_gb} GB). You have ${free_gb} GB. Free up some space first."
  say "Model that fits this Mac: $model (download roughly ${dl_gb} GB)."

  say ""
  say "Here is what happens next:"
  say "  - install uv (if missing) from astral.sh"
  say "  - check for Ollama, and open its download page if it is missing"
  say "  - download the $model model through Ollama (the slow part)"
  say "  - install Legwork's packages into $APP_DIR/.venv"
  say "  - add a Legwork icon to Applications and open the app"
  say "Your career data is never touched by the installer. It lives in $DATA_DIR."
  if [ "$DRY" != "1" ]; then
    printf '\nPress Return to continue, or close this window to stop. '
    read -r _ || true
  fi

  # Files from a download carry a quarantine flag that can trigger extra Mac warnings.
  run xattr -dr com.apple.quarantine "$APP_DIR" 2>/dev/null

  step "2 of 6. The uv tool"
  local uv_bin
  if uv_bin="$(find_uv)"; then
    say "uv is already installed ($uv_bin)."
  else
    say "Installing uv from https://astral.sh/uv/install.sh ..."
    if [ "$DRY" = "1" ]; then
      say "[dry run] curl -LsSf https://astral.sh/uv/install.sh | sh"
      uv_bin="uv"
    else
      curl -LsSf https://astral.sh/uv/install.sh | sh || fail "Installing uv did not work. Check your internet connection. Instructions: https://docs.astral.sh/uv/getting-started/installation/"
      uv_bin="$(find_uv)" || fail "uv was installed but could not be found. Close this window and run the installer again."
    fi
  fi

  step "3 of 6. Ollama (runs the AI on your Mac)"
  local ollama_bin
  if ollama_bin="$(find_ollama)"; then
    say "Ollama is installed ($ollama_bin)."
  elif [ "$DRY" = "1" ]; then
    say "[dry run] would open https://ollama.com/download and wait for Ollama to be installed"
    ollama_bin="ollama"
  else
    say "Ollama is not installed. Opening its download page."
    say "Download it, drag Ollama to Applications, and open it once. This installer will wait."
    open "https://ollama.com/download" 2>/dev/null
    local waited=0
    until ollama_bin="$(find_ollama)"; do
      sleep 5; waited=$(( waited + 5 ))
      if [ "$waited" -ge 1200 ]; then fail "Ollama was not found after 20 minutes. Install it from https://ollama.com/download and run this installer again."; fi
      [ $(( waited % 30 )) -eq 0 ] && say "  still waiting for Ollama to be installed..."
    done
    say "Found Ollama."
  fi

  if [ "$DRY" != "1" ] && ! ollama_up; then
    say "Starting Ollama..."
    open -g -a Ollama 2>/dev/null
    local i=0
    until ollama_up; do
      i=$(( i + 1 )); sleep 2
      if [ "$i" -ge 45 ]; then fail "Ollama did not start. Open the Ollama app yourself, wait until its icon shows in the menu bar, then run this installer again."; fi
    done
  fi
  [ "$DRY" != "1" ] && say "Ollama is running."

  step "4 of 6. The AI model ($model)"
  if [ "$DRY" != "1" ] && curl -s -m 5 "$OLLAMA_URL/api/tags" | grep -q "\"name\":\"$model\""; then
    say "$model is already downloaded."
  else
    say "Downloading $model. This can take a while; progress is shown below."
    run "$ollama_bin" pull "$model" || fail "The model download did not finish. Check your internet connection and free disk space, then run the installer again; the download resumes."
  fi

  step "5 of 6. Legwork's packages"
  say "Installing into $APP_DIR/.venv (this also fetches Python 3.12 if needed)..."
  local fresh=0
  [ -f "$DATA_DIR/legwork.db" ] || [ -f "$DATA_DIR/groundwork.db" ] || fresh=1
  ( cd "$APP_DIR" && run "$uv_bin" sync --frozen --no-dev ) || fail "Installing Legwork's packages did not work. Check your internet connection and run the installer again."
  if [ "$fresh" = "1" ] && [ "$model" != "gpt-oss:20b" ]; then
    say "Setting $model as the default model for this Mac..."
    ( cd "$APP_DIR" && LEGWORK_DATA="$DATA_DIR" MODEL="$model" run "$APP_DIR/.venv/bin/python" -c "
import os
from legwork.store import Store
from legwork.models import Settings
m = os.environ['MODEL']
Store().save_settings(Settings(writer_model=m, parser_model=m))
" ) || say "Could not set the default model. You can choose it later in Legwork's Settings."
  fi

  step "6 of 6. Adding Legwork to Applications"
  local target
  if [ -w /Applications ]; then target="/Applications/Legwork.app"; else target="$HOME/Applications/Legwork.app"; mkdir -p "$HOME/Applications"; fi
  if [ "$DRY" = "1" ]; then
    say "[dry run] would create $target"
  else
    write_launcher "$target" || fail "Could not create $target."
    say "Created $target"
  fi

  say ""
  say "Done. Legwork is installed."
  say "Open it any time from Applications. It starts Ollama if needed and opens in your browser."
  say "Your first steps: Settings should show green checks, then import your resume on the Evidence page."
  if [ "$DRY" != "1" ]; then
    open "$target" 2>/dev/null
  fi
  pause_close
}

if [ "${LEGWORK_INSTALL_SOURCE_ONLY:-0}" != "1" ]; then
  main "$@"
fi
