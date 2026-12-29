#!/bin/sh
# Tools: rustup with the aarch64-unknown-linux-gnu target, aarch64-linux-gnu-gcc,
# qemu-aarch64 and libclang. arm64-libs.sh fetches the static ARM64 libraries on
# Ubuntu. Set N1_ARM64_LIBS to its output directory, or the older variables below.
set -eu

service=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
deps="${N1_WSL_DEPS:-$service/../../mjpeg-wsl-deps}/root/usr/lib/llvm-21/lib"
if [ -z "${LIBCLANG_PATH:-}" ] && [ -d "$deps" ]; then export LIBCLANG_PATH="$deps"; fi
export CARGO_TARGET_DIR="${N1_CODEC_TARGET_DIR:-/var/tmp/n1-standalone-webrtc-target}"
manifest="$service/engine/Cargo.toml"
python3 -IB "$service/prepare.py"
yuv="${N1_WSL_DEPS:-$service/../../mjpeg-wsl-deps}/root/usr/lib/x86_64-linux-gnu/libyuv.so.0.0.1922"
if [ -z "${N1_CODEC_LIBYUV:-}" ] && [ -f "$yuv" ]; then export N1_CODEC_LIBYUV="$yuv"; fi
cargo test --locked --offline --features webrtc-output --manifest-path "$manifest"
if [ "${N1_CODEC_TEST_WEBRTC:-0}" = 1 ]; then
    cargo test --locked --offline --features webrtc-output --manifest-path "$manifest" -- --ignored
fi
cargo build --locked --offline --features webrtc-output --manifest-path "$manifest"

export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_LINKER=aarch64-linux-gnu-gcc
# Cargo treats target flags as whitespace-separated. Map local source and
# registry paths out of panic messages. The build paths must not contain spaces.
export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_RUSTFLAGS="-C target-feature=+crt-static --remap-path-prefix=$HOME=/cargo --remap-path-prefix=$service=/src/n1-codec --remap-path-prefix=$CARGO_TARGET_DIR=/build"
clang_include="$deps/clang/21/include"
if [ ! -d "$clang_include" ]; then clang_include="$(clang -print-resource-dir)/include"; fi
export BINDGEN_EXTRA_CLANG_ARGS_aarch64_unknown_linux_gnu="--target=aarch64-linux-gnu -isystem /usr/aarch64-linux-gnu/include -isystem $clang_include"
bookworm="${N1_ARM64_ROOT:-/var/tmp/n1-mjpeg-bookworm-build}"
if [ -n "${N1_ARM64_LIBS:-}" ]; then
    export N1_BOOKWORM_OPENSSL_DIR="$N1_ARM64_LIBS/openssl" N1_YUV_LIBDIR="$N1_ARM64_LIBS/yuv"
    export N1_JPEG_LIBDIR="$N1_ARM64_LIBS/jpeg"
    N1_CPP_LIBDIR=$(dirname "$(aarch64-linux-gnu-gcc -print-file-name=libstdc++.a)")
    export N1_CPP_LIBDIR
fi
ssl="$bookworm/tmp/n1-cargo-target/aarch64-unknown-linux-gnu/release/build/openssl-sys-58d99aac99fc7ef5/out/openssl-build/install"
export AARCH64_UNKNOWN_LINUX_GNU_OPENSSL_DIR="${N1_BOOKWORM_OPENSSL_DIR:-$ssl}"
export AARCH64_UNKNOWN_LINUX_GNU_OPENSSL_NO_VENDOR=1
export AARCH64_UNKNOWN_LINUX_GNU_OPENSSL_STATIC=1
export N1_YUV_LIBDIR="${N1_YUV_LIBDIR:-$bookworm/usr/aarch64-linux-gnu/lib}"
export N1_JPEG_LIBDIR="${N1_JPEG_LIBDIR:-$bookworm/usr/lib/aarch64-linux-gnu}"
export N1_CPP_LIBDIR="${N1_CPP_LIBDIR:-$bookworm/usr/lib/gcc-cross/aarch64-linux-gnu/12}"
export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_RUNNER=qemu-aarch64
cargo test --locked --offline --release --target aarch64-unknown-linux-gnu --features static-yuv,webrtc-output --manifest-path "$manifest"
cargo build --locked --offline --release --target aarch64-unknown-linux-gnu --features static-yuv,webrtc-output --manifest-path "$manifest"
aarch64-linux-gnu-strip --strip-unneeded -o "$service/n1-codec-engine-arm64" \
    "$CARGO_TARGET_DIR/aarch64-unknown-linux-gnu/release/n1-codec-engine"
file "$service/n1-codec-engine-arm64"
