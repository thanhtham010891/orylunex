#!/bin/sh
# Installs Orylunex, or upgrades it when run again. Each release carries this script, for the version it installs:
#
#   curl -LsSf https://github.com/thanhtham010891/orylunex/releases/latest/download/install.sh | sh
#
# It runs `uv tool install`, which puts Orylunex in an environment of its own and the command `orylunex` in
# ~/.local/bin, and downloads Python when none fits. Without uv, it asks before installing it. It never uses sudo, and
# never touches your data in ~/.orylunex.
#
# To remove Orylunex: orylunex service uninstall, if it runs in the background, then uv tool uninstall orylunex
set -eu

VERSION="0.2.3"
RELEASES="https://github.com/thanhtham010891/orylunex/releases"
UV_INSTALL="curl -LsSf https://astral.sh/uv/install.sh | sh"

fail() {
    printf 'Error: %s\n' "$1" >&2
    exit 1
}

# Prints where uv is. A uv just installed is not on the PATH of this shell yet.
find_uv() {
    command -v uv && return
    for folder in "${UV_INSTALL_DIR:-}" "${XDG_BIN_HOME:-}" "${XDG_DATA_HOME:+$XDG_DATA_HOME/../bin}" "$HOME/.local/bin"; do
        if [ -n "$folder" ] && [ -x "$folder/uv" ]; then
            printf '%s\n' "$folder/uv"
            return
        fi
    done
    return 1
}

# Piped into sh, standard input is this script: the question goes to the terminal itself.
install_uv() {
    command -v curl >/dev/null || fail "Orylunex is installed with uv, which is not here: https://docs.astral.sh/uv/"
    if ! (: </dev/tty) 2>/dev/null; then
        fail "Orylunex is installed with uv, which is not here. Install it, then run this again:
  $UV_INSTALL"
    fi
    {
        printf 'Orylunex is installed with uv (https://docs.astral.sh/uv/), which is not here.\n'
        printf 'Install uv now, with its own script from astral.sh? [y/N] '
    } >/dev/tty
    read -r answer </dev/tty || answer=""
    case "$answer" in
        [yY] | [yY][eE][sS]) ;;
        *) fail "nothing was installed. To install uv yourself: $UV_INSTALL" ;;
    esac
    script=$(curl -LsSf https://astral.sh/uv/install.sh) || fail "the script of uv could not be downloaded"
    printf '%s\n' "$script" | sh || fail "uv could not be installed"
}

# Everything is in functions, so that a download cut short runs nothing.
main() {
    case "$(uname -s)" in
        Darwin | Linux) ;;
        *) fail "Orylunex runs on macOS and Linux. On Windows, run this inside WSL." ;;
    esac

    [ -n "${HOME:-}" ] || fail "HOME is not set: it says where to install"

    if ! uv=$(find_uv); then
        install_uv
        uv=$(find_uv) || fail "uv was installed, but is not found: open a new terminal and run this again"
    fi

    # Another place to install from, such as file:///folder: to try a build before its release.
    from="${ORYLUNEX_INSTALL_FROM:-$RELEASES/download/v$VERSION}"
    printf 'Installing Orylunex %s\n' "$VERSION"
    # The constraints are the versions of the libraries this release was tested with; so are these versions of Python.
    # --reinstall: run again, it also repairs what is there.
    "$uv" tool install --quiet --reinstall --python '>=3.12,<3.15' --constraints "$from/constraints.txt" \
        "orylunex[mcp] @ $from/orylunex-$VERSION-py3-none-any.whl" ||
        fail "Orylunex could not be installed: the reason is above.
  If uv does not know an option, it is too old: uv self update, or upgrade it with what installed it.
  If an orylunex is there already that uv did not install, move it away first."

    bin=$("$uv" tool dir --bin)
    printf '\nOrylunex %s is installed. If it was running, stop it and start it again.\n' "$VERSION"
    printf 'If it runs in the background: orylunex service restart\n\n'
    case ":$PATH:" in
        *":$bin:"*) ;;
        *)
            printf 'Your terminal does not find it yet. Run this, then open a new terminal:\n'
            printf '  %s tool update-shell\n' "$uv"
            printf 'Or type its full path: %s/orylunex\n\n' "$bin"
            ;;
    esac
    printf 'Start it:                                    orylunex serve\n'
    printf 'The first time, in another terminal:         orylunex account setup\n'
    printf 'Then open:                                   http://127.0.0.1:8764\n'
    printf 'To run it in the background instead:         orylunex service install\n'
    printf 'The same, with the MCP server for orbit:     orylunex service install --mcp\n'
}

main "$@"
