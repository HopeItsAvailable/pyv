#!/usr/bin/env bash
set -euo pipefail

# pyv installer for macOS, Linux/WSL2, and Windows Git Bash.

INSTALL_DIR="${PYV_INSTALL_DIR:-$HOME/.local/bin}"
TARGET_BIN="$INSTALL_DIR/pyv"
REPO_RAW_URL="${PYV_RAW_URL:-https://raw.githubusercontent.com/HopeItsAvailable/pyv/main/bin/pyv}"
WITH_OFFLINE_PACK=0

STARTER_PACK=(
  numpy
  pandas
  scipy
  matplotlib
  scikit-learn
  sortedcontainers
  pytest
  requests
)

usage() {
  cat <<'EOF'
Usage: ./install.sh [--with-offline-pack]

Install the pyv CLI to ~/.local/bin/pyv and ensure uv is available.

Options:
  --with-offline-pack   Pre-populate ~/.cache/uv with starter-pack wheels
                        (numpy, pandas, scipy, matplotlib, scikit-learn,
                        sortedcontainers, pytest, requests) using a temporary
                        directory that is deleted afterward.
  -h, --help            Show this help message.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-offline-pack)
      WITH_OFFLINE_PACK=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: Unknown option '$1'." >&2
      usage >&2
      exit 2
      ;;
  esac
done

find_uv() {
  if command -v uv >/dev/null 2>&1; then
    command -v uv
    return 0
  fi
  for candidate in \
    "$HOME/.local/bin/uv" \
    "$HOME/.local/bin/uv.exe" \
    "$HOME/.cargo/bin/uv" \
    "$HOME/.cargo/bin/uv.exe"; do
    if [[ -f "$candidate" ]]; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

install_pyv() {
  mkdir -p "$INSTALL_DIR"

  local script_dir=""
  if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
    script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  fi

  if [[ -n "$script_dir" && -f "$script_dir/bin/pyv" ]]; then
    cp "$script_dir/bin/pyv" "$TARGET_BIN"
  else
    if command -v curl >/dev/null 2>&1; then
      curl -fsSL "$REPO_RAW_URL" -o "$TARGET_BIN"
    elif command -v wget >/dev/null 2>&1; then
      wget -qO "$TARGET_BIN" "$REPO_RAW_URL"
    else
      echo "Error: Neither local bin/pyv nor curl/wget was found." >&2
      exit 1
    fi
  fi

  chmod +x "$TARGET_BIN"
  echo "Installed pyv to $TARGET_BIN"
}

ensure_uv() {
  local uv_bin=""
  if uv_bin="$(find_uv)"; then
    echo "Found uv: $uv_bin"
    return 0
  fi

  echo "uv not found. Installing uv via the official Astral installer..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  else
    echo "Error: curl is required to install uv automatically." >&2
    echo "Install uv manually with:" >&2
    echo "  macOS/Linux/WSL2: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    echo "  Windows PowerShell: powershell -ExecutionPolicy ByPass -c \"irm https://astral.sh/uv/install.ps1 | iex\"" >&2
    exit 1
  fi

  if uv_bin="$(find_uv)"; then
    echo "Installed uv: $uv_bin"
    return 0
  fi

  echo "Warning: uv was installed, but could not be located yet. Ensure ~/.local/bin is on your PATH." >&2
  return 1
}

TMP_OFFLINE_DIR=""

cleanup_offline_dir() {
  if [[ -n "$TMP_OFFLINE_DIR" && -d "$TMP_OFFLINE_DIR" ]]; then
    rm -rf "$TMP_OFFLINE_DIR"
  fi
}

prepopulate_offline_pack() {
  local uv_bin=""
  if ! uv_bin="$(find_uv)"; then
    echo "Error: uv is required to pre-populate the offline wheel cache." >&2
    exit 1
  fi

  TMP_OFFLINE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/pyv-offline-pack.XXXXXX")"
  trap cleanup_offline_dir EXIT

  echo "Pre-populating uv wheel cache with starter pack: ${STARTER_PACK[*]}"
  "$uv_bin" venv "$TMP_OFFLINE_DIR/.venv"

  local venv_python=""
  if [[ -f "$TMP_OFFLINE_DIR/.venv/bin/python" ]]; then
    venv_python="$TMP_OFFLINE_DIR/.venv/bin/python"
  elif [[ -f "$TMP_OFFLINE_DIR/.venv/Scripts/python.exe" ]]; then
    venv_python="$TMP_OFFLINE_DIR/.venv/Scripts/python.exe"
  elif [[ -f "$TMP_OFFLINE_DIR/.venv/Scripts/python" ]]; then
    venv_python="$TMP_OFFLINE_DIR/.venv/Scripts/python"
  else
    echo "Error: Could not locate Python inside temporary venv." >&2
    exit 1
  fi

  "$uv_bin" pip install --python "$venv_python" "${STARTER_PACK[@]}"

  cleanup_offline_dir
  TMP_OFFLINE_DIR=""
  trap - EXIT
  echo "Starter pack wheels cached in uv cache."
}

check_path() {
  case ":$PATH:" in
    *":$INSTALL_DIR:"*)
      ;;
    *)
      echo ""
      echo "Note: $INSTALL_DIR is not on your PATH."
      echo "Add this line to your shell profile (~/.bashrc, ~/.zshrc, or ~/.profile):"
      echo "  export PATH=\"$INSTALL_DIR:\$PATH\""
      ;;
  esac
}

install_pyv
ensure_uv || true

if [[ "$WITH_OFFLINE_PACK" -eq 1 ]]; then
  prepopulate_offline_pack
fi

check_path
echo "Done! Run 'pyv --help' to get started."
