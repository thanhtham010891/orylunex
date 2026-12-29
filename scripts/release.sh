#!/bin/sh
# Builds the files of a release into a new folder (default: dist/): the wheel with the web UI inside, the versions of
# the libraries it was tested with, install.sh, steps-first.txt and the checksums. It publishes nothing.
# Needs what a clone needs: uv, and Node.js with pnpm. Used by .github/workflows/release.yml. To install what it built:
#   ORYLUNEX_INSTALL_FROM="file://$PWD/dist" ./install.sh
set -eu
out="${1:-dist}"
case "$out" in
    /*) ;;
    *) out="$PWD/$out" ;;
esac
cd "$(dirname "$0")/.."

version=$(sed -n 's/^version = "\(.*\)"$/\1/p' apps/server/pyproject.toml)
if ! grep -qx "VERSION=\"$version\"" install.sh; then
    echo "Error: apps/server/pyproject.toml says version $version, and install.sh another" >&2
    exit 1
fi
if [ -e "$out" ]; then
    echo "Error: $out is there already" >&2
    exit 1
fi

# The wheel takes every file of the package's folder, whether git knows it or not.
stray=$(git status --porcelain --ignored -- apps/server/src | grep -E '^(\?\?|!!)' | grep -vE '__pycache__/$|/static/$') || true
if [ -n "$stray" ]; then
    printf 'Error: these files are not in git, and would be in the wheel:\n%s\n' "$stray" >&2
    exit 1
fi

# Not the packages of the website: nothing of it belongs in a release.
pnpm install --frozen-lockfile --filter orylunex-workspace --filter ./apps/web
pnpm -C apps/web run build
# Offline, uv downloads no Python either.
uv python find >/dev/null 2>&1 || uv python install
# Offline: with the uv_build inside uv, and not with one that PyPI has that day.
uv build --offline --package orylunex --wheel --out-dir "$out"
# A uv outside the range of build-system in pyproject.toml takes another uv_build, if its cache has one.
if ! unzip -p "$out/orylunex-$version-py3-none-any.whl" "orylunex-$version.dist-info/WHEEL" |
    grep -qx "Generator: uv $(uv self version --short)"; then
    echo "Error: the wheel was not built by the uv_build inside uv: see build-system in apps/server/pyproject.toml" >&2
    exit 1
fi
uv export --quiet --frozen --package orylunex --no-dev --extra mcp --no-emit-project --no-hashes --no-annotate \
    --no-header --output-file "$out/constraints.txt"
# People have no compiler: every library must have a wheel for each kind of machine install.sh serves.
for platform in aarch64-apple-darwin x86_64-apple-darwin aarch64-unknown-linux-gnu x86_64-unknown-linux-gnu \
    aarch64-unknown-linux-musl x86_64-unknown-linux-musl; do
    for python in 3.12 3.13 3.14; do
        uv pip compile --quiet --no-header --only-binary :all: --python-platform "$platform" \
            --python-version "$python" "$out/constraints.txt" >/dev/null
    done
done
cp install.sh "$out/install.sh"
cp scripts/steps-first.txt "$out/steps-first.txt"
cd "$out"
rm -f .gitignore # uv's own
shasum -a 256 constraints.txt install.sh "orylunex-$version-py3-none-any.whl" steps-first.txt >SHA256SUMS
cat SHA256SUMS
