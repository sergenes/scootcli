#!/usr/bin/env bash
# scoot installer: downloads the single-file zipapp from the latest GitHub release and puts it on PATH.
#
#   curl -fsSL https://raw.githubusercontent.com/sergenes/scootcli/main/install.sh | bash
#
# Options (environment variables):
#   SCOOT_VERSION=v0.2.0       install a specific release instead of the latest
#   SCOOT_INSTALL_DIR=~/bin    where to put the `scoot` command (default: ~/.local/bin)
#   SCOOT_DOWNLOAD_URL=https://mirror.example/scoot   a directory holding scoot.pyz and scoot.pyz.sha256,
#                              used instead of the GitHub release (a mirror inside a closed network)
#   bash install.sh --uninstall   remove the command (config and sessions stay)
#
# Needs: curl and Python 3.9 or newer. Nothing else: scoot has no dependencies.
# Prefer `pipx install scootcli` if you already use pipx; this script is for machines without it.
set -euo pipefail

REPO="sergenes/scootcli"
INSTALL_DIR="${SCOOT_INSTALL_DIR:-$HOME/.local/bin}"
VERSION="${SCOOT_VERSION:-latest}"

say()  { printf '%s\n' "$*"; }
fail() { printf 'scoot install: %s\n' "$*" >&2; exit 1; }

# ── uninstall ──────────────────────────────────────────────────────────────────
if [ "${1:-}" = "--uninstall" ]; then
    if [ -f "$INSTALL_DIR/scoot" ]; then
        rm -f "$INSTALL_DIR/scoot" && say "✔ removed $INSTALL_DIR/scoot"
    else
        say "nothing to remove at $INSTALL_DIR/scoot"
    fi
    say "  config and sessions were left in place: ~/.config/scoot and ~/.local/state/scoot"
    say "  (installed with pipx instead? use: pipx uninstall scootcli)"
    exit 0
fi

# ── Python 3.9+ ────────────────────────────────────────────────────────────────
PY=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 \
       && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
        PY="$candidate"; break
    fi
done
[ -n "$PY" ] || fail "Python 3.9 or newer is required (python3 not found or too old). Install it from https://www.python.org/downloads/ or your package manager, then rerun."
command -v curl >/dev/null 2>&1 || fail "curl is required."

# ── download ───────────────────────────────────────────────────────────────────
if [ -n "${SCOOT_DOWNLOAD_URL:-}" ]; then
    URL="${SCOOT_DOWNLOAD_URL%/}/scoot.pyz"
elif [ "$VERSION" = "latest" ]; then
    URL="https://github.com/$REPO/releases/latest/download/scoot.pyz"
else
    URL="https://github.com/$REPO/releases/download/$VERSION/scoot.pyz"
fi
TMP="$(mktemp -t scoot.XXXXXX)"
SUM="$(mktemp -t scoot-sum.XXXXXX)"
trap 'rm -f "$TMP" "$SUM"' EXIT
say "→ downloading scoot ($VERSION) from $URL"
curl -fsSL --retry 3 -o "$TMP" "$URL" || fail "download failed (is the release '$VERSION' published?)"

# ── verify before installing ───────────────────────────────────────────────────
# The release publishes the SHA-256 of scoot.pyz next to it. A mismatch means a damaged or altered
# download and stops the install. Releases before 0.18.1 have no checksum file: only an HTTP 404 for
# it is accepted, any other failure stops here too.
CODE="$(curl -sSL --retry 3 -o "$SUM" -w '%{http_code}' "$URL.sha256" 2>/dev/null)" || CODE="000"
case "$CODE" in
    200)
        WANT="$(awk 'NR == 1 { print tolower($1) }' "$SUM")"
        printf '%s' "$WANT" | grep -Eq '^[0-9a-f]{64}$' \
            || fail "the checksum file at $URL.sha256 is not a SHA-256 checksum; refusing to install"
        GOT="$("$PY" -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$TMP")"
        [ "$GOT" = "$WANT" ] \
            || fail "checksum mismatch: expected $WANT, the download has $GOT; refusing to install it"
        say "✔ checksum ok (sha256 $GOT)"
        ;;
    404)
        say "  no checksum is published for this release, so the download was not verified against one"
        ;;
    *)
        fail "could not fetch the checksum $URL.sha256 (HTTP $CODE); refusing to install an unverified download"
        ;;
esac
VER="$("$PY" "$TMP" --version 2>/dev/null)" || fail "the downloaded file did not run with $PY; refusing to install it"

# ── install ────────────────────────────────────────────────────────────────────
mkdir -p "$INSTALL_DIR"
install -m 0755 "$TMP" "$INSTALL_DIR/scoot"
say "✔ installed $VER → $INSTALL_DIR/scoot"

case ":$PATH:" in
    *":$INSTALL_DIR:"*) ;;
    *)
        case "$(basename "${SHELL:-sh}")" in
            zsh)  RC="$HOME/.zshrc" ;;
            fish) RC="$HOME/.config/fish/config.fish" ;;
            *)    RC="$HOME/.bashrc" ;;
        esac
        say ""
        say "  $INSTALL_DIR is not on your PATH yet. Add it for new shells:"
        if [ "$(basename "${SHELL:-sh}")" = "fish" ]; then
            say "    fish_add_path $INSTALL_DIR"
        else
            say "    echo 'export PATH=\"$INSTALL_DIR:\$PATH\"' >> $RC && source $RC"
        fi
        if [ "$INSTALL_DIR" = "$HOME/.local/bin" ] && [ "$(uname -s)" = "Linux" ]; then
            say "  (on Debian, Ubuntu, and Pop!_OS a new login shell picks ~/.local/bin up by itself now that it exists)"
        fi
        ;;
esac

say ""
say "  next: scoot auth set openai   (or: ollama pull llama3.2 && scoot --model ollama/llama3.2)"
say "        scoot                   opens the REPL in the current directory"
