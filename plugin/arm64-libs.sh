#!/bin/sh
# Download static ARM64 libyuv, libjpeg-turbo and OpenSSL from the signed Ubuntu
# archive into a NEW directory for build-engine.sh. Installs nothing.
set -eu
test "$#" -eq 1 || { echo "usage: sh arm64-libs.sh /new/directory" >&2; exit 2; }
suite="${N1_UBUNTU_SUITE:-$(. /etc/os-release && echo "$VERSION_CODENAME")}"
mkdir -- "$1"
out=$(CDPATH= cd -- "$1" && pwd)
apt="$out/apt"
mkdir -p "$apt/lists/partial" "$apt/cache/archives/partial" "$apt/debs" "$apt/root" "$out/openssl/lib" "$out/yuv" "$out/jpeg"
key=/usr/share/keyrings/ubuntu-archive-keyring.gpg
for pocket in "$suite" "$suite-updates" "$suite-security"; do
    echo "deb [arch=arm64 signed-by=$key] http://ports.ubuntu.com/ubuntu-ports $pocket main universe"
done >"$apt/sources.list"
run() {
    apt-get -o Dir::Etc::sourcelist="$apt/sources.list" -o Dir::Etc::sourceparts=- \
        -o Dir::State::lists="$apt/lists" -o Dir::Cache="$apt/cache" \
        -o APT::Architecture=arm64 -o APT::Architectures=arm64 -o APT::Sandbox::User="$(id -un)" "$@"
}
run -q update
(cd "$apt/debs" && run -q download libyuv-dev libjpeg-turbo8-dev libssl-dev)
for deb in "$apt"/debs/*.deb; do
    dpkg-deb -x "$deb" "$apt/root"
done
lib="$apt/root/usr/lib/aarch64-linux-gnu"
cp "$lib/libyuv.a" "$out/yuv/"
cp "$lib/libjpeg.a" "$out/jpeg/"
cp "$lib/libssl.a" "$lib/libcrypto.a" "$out/openssl/lib/"
cp -R "$apt/root/usr/include" "$out/openssl/include"
cp "$out/openssl/include/aarch64-linux-gnu/openssl/"*.h "$out/openssl/include/openssl/"
(cd "$apt/debs" && sha256sum ./*.deb) >"$out/PACKAGES.sha256"
rm -r -- "$apt"
cat "$out/PACKAGES.sha256"
