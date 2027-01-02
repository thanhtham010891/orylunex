#!/bin/sh
# Builds apps/web/src/features/speech/wasm/: tinyasr (https://github.com/dkaraush/tinyasr, Apache-2.0), which turns speech
# into text, for the browser. Needs Docker and git. The same commit and the same compiler give the same files, so they
# change only when one of these two does.
set -eu
COMMIT=82df8aaa266baacd80f54f80459028dd24e55b31
RUST=rust:1.94.1-slim-bookworm@sha256:cf9dd0ec73e75f827fe59123fff9dc65af1a1c8363c3c31ee8d7f8ad0b6a5fb2

out="$(cd "$(dirname "$0")/../../../apps/web/src/features/speech/wasm" && pwd)"
source="$(mktemp -d)"
trap 'rm -rf "$source"' EXIT

# Only its code: the repository holds the models of all languages too.
cd "$source"
git init -q .
git remote add origin https://github.com/dkaraush/tinyasr
git sparse-checkout set --no-cone /Cargo.toml /src/ /web/wasm/
git fetch -q --depth 1 --filter=blob:none origin "$COMMIT"
git checkout -q FETCH_HEAD

# Two builds with the same results. The second is faster, where the browser has the instructions it uses.
docker run --rm -v "$source":/src:ro -v "$out":/out -w /src/web/wasm "$RUST" sh -euc '
  rustup -q target add wasm32-unknown-unknown
  build() {
    RUSTFLAGS="-C target-feature=$2 --remap-path-prefix=/tmp/src=tinyasr" CARGO_TARGET_DIR="/tmp/$1" \
      cargo build -q --release --target wasm32-unknown-unknown
    cp "/tmp/$1/wasm32-unknown-unknown/release/tinyasr_web.wasm" "/out/$1.wasm"
    chmod 644 "/out/$1.wasm"
  }
  cp -r /src /tmp/src
  cd /tmp/src/web/wasm
  build tinyasr +simd128
  build tinyasr-relaxed +simd128,+relaxed-simd
'
ls -l "$out"
