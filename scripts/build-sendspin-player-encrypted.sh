#!/bin/sh
set -eu

BUILDER_IMAGE='golang@sha256:ea341baa9bd5ba6784f6d7161ace70544349a6242d54d34a0fbfd2c4d51c9d58'
GO_VERSION='go1.25.12'
OPUS0_URL='https://deb.debian.org/debian/pool/main/o/opus/libopus0_1.3.1-3_arm64.deb'
OPUS0_SHA256='a7efb06da15cc7f1ffff62bfdd77ba43f2a2065b8b59185ad1d14031c5a9e354'
OPUSDEV_URL='https://deb.debian.org/debian/pool/main/o/opus/libopus-dev_1.3.1-3_arm64.deb'
OPUSDEV_SHA256='2d55c5f4a0e965f6bd71ed1bb6951ec477b996f65b3830930fe04f2b2fbe6dd7'
LIB_REVISION='b5e0ae56d9a3944ae930a16ddf3ee54d7e198593'
CLI_REVISION='5a382d305513f29b5093b73522bbc3b4650a1cb2'
LIB_PATCH='patches/sendspin-go-spec-v2-pcp-encrypted.1.patch'
LIB_PATCH_SHA256='bde041808f418da42eb820a41673049967725ff95beec56fb463dc4f3d518b0d'
CLI_PATCH='patches/sendspin-go-cli-v0.1.1-pcp-encrypted.1.patch'
CLI_PATCH_SHA256='c6d767e49dcab79c6ddf01925a2638c466c4d9e3ff25119182955e2183005b14'
OUTPUT_NAME='sendspin-player-linux-arm64'

if [ "${1:-}" = --print-inputs ]; then
    cat <<EOF
{
  "builder_image": "$BUILDER_IMAGE",
  "go": {"version": "$GO_VERSION", "source": "digest-pinned builder image"},
  "native_inputs": [
    {"url": "$OPUS0_URL", "sha256": "$OPUS0_SHA256"},
    {"url": "$OPUSDEV_URL", "sha256": "$OPUSDEV_SHA256"}
  ],
  "sources": [
    {"repository": "https://github.com/Sendspin/sendspin-go.git", "revision": "$LIB_REVISION", "patch": "$LIB_PATCH", "patch_sha256": "$LIB_PATCH_SHA256"},
    {"repository": "https://github.com/Sendspin/sendspin-go-cli.git", "revision": "$CLI_REVISION", "patch": "$CLI_PATCH", "patch_sha256": "$CLI_PATCH_SHA256"}
  ],
  "environment": {"GOOS": "linux", "GOARCH": "arm64", "GOARM64": "v8.0", "CGO_ENABLED": "1", "CC": "gcc", "tags": "nolibopusfile", "trimpath": true, "buildvcs": false, "SOURCE_DATE_EPOCH": "0"}
}
EOF
    exit 0
fi

validate_version() {
    case "$1" in
        v[0-9]*) ;;
        *) echo 'expected a v-prefixed version' >&2; exit 2 ;;
    esac
    case "$1" in *[!0-9A-Za-z._-]*) echo 'invalid version' >&2; exit 2 ;; esac
}

if [ "${1:-}" != --inside-container ]; then
    VERSION=${1:-}
    OUTPUT_DIR=${2:-}
    validate_version "$VERSION"
    case "$OUTPUT_DIR" in /*) ;; *) echo 'output directory must be absolute' >&2; exit 2 ;; esac
    SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
    PROJECT_DIR=$(dirname "$SCRIPT_DIR")
    mkdir -p "$OUTPUT_DIR"
    if [ -e "$OUTPUT_DIR/$OUTPUT_NAME" ] || [ -e "$OUTPUT_DIR/$OUTPUT_NAME-$VERSION.tar.gz" ]; then
        echo 'refusing to overwrite existing player artifacts' >&2
        exit 2
    fi
    exec docker run --rm --platform linux/arm64 \
        -e SENDSPIN_BUILD_VERSION="$VERSION" \
        -e SENDSPIN_BUILD_UID="$(id -u)" -e SENDSPIN_BUILD_GID="$(id -g)" \
        -v "$PROJECT_DIR:/project:ro" -v "$OUTPUT_DIR:/out" \
        "$BUILDER_IMAGE" sh /project/scripts/build-sendspin-player-encrypted.sh --inside-container
fi

VERSION=${SENDSPIN_BUILD_VERSION:-}
validate_version "$VERSION"
[ "$(go env GOVERSION)" = "$GO_VERSION" ] || { echo 'unexpected Go toolchain' >&2; exit 1; }
mkdir -p /work/downloads /work/sysroot /work/src
curl -fsSL "$OPUS0_URL" -o /work/downloads/libopus0.deb
curl -fsSL "$OPUSDEV_URL" -o /work/downloads/libopus-dev.deb
printf '%s  %s\n' \
    "$OPUS0_SHA256" /work/downloads/libopus0.deb \
    "$OPUSDEV_SHA256" /work/downloads/libopus-dev.deb \
    "$LIB_PATCH_SHA256" "/project/$LIB_PATCH" \
    "$CLI_PATCH_SHA256" "/project/$CLI_PATCH" | sha256sum -c -
dpkg-deb -x /work/downloads/libopus0.deb /work/sysroot
dpkg-deb -x /work/downloads/libopus-dev.deb /work/sysroot
git clone -q https://github.com/Sendspin/sendspin-go.git /work/src/sendspin-go
git clone -q https://github.com/Sendspin/sendspin-go-cli.git /work/src/sendspin-go-cli
git -C /work/src/sendspin-go checkout -q --detach "$LIB_REVISION"
git -C /work/src/sendspin-go-cli checkout -q --detach "$CLI_REVISION"
git -C /work/src/sendspin-go apply --check "/project/$LIB_PATCH"
git -C /work/src/sendspin-go apply "/project/$LIB_PATCH"
git -C /work/src/sendspin-go-cli apply --check "/project/$CLI_PATCH"
git -C /work/src/sendspin-go-cli apply "/project/$CLI_PATCH"
printf 'go 1.25.12\n\nuse (\n\t./sendspin-go\n\t./sendspin-go-cli\n)\n' > /work/src/go.work
cat > /work/pkg-config-opus <<'EOF'
#!/bin/sh
case " $* " in
    *" --cflags "*) printf '%s\n' '-I/work/sysroot/usr/include/opus' ;;
    *" --libs "*) printf '%s\n' '-L/work/sysroot/usr/lib/aarch64-linux-gnu -lopus' ;;
    *" --modversion "*) printf '%s\n' '1.3.1' ;;
    *) exit 0 ;;
esac
EOF
chmod 755 /work/pkg-config-opus
export GOTOOLCHAIN=local GOWORK=/work/src/go.work
export GOCACHE=/work/gocache GOMODCACHE=/work/gomodcache
export CGO_ENABLED=1 GOOS=linux GOARCH=arm64 GOARM64=v8.0 CC=gcc
export PKG_CONFIG=/work/pkg-config-opus
export CGO_CFLAGS='-O2 -g -I/work/sysroot/usr/include/opus'
export CGO_LDFLAGS='-L/work/sysroot/usr/lib/aarch64-linux-gnu'
export SOURCE_DATE_EPOCH=0
cd /work/src/sendspin-go-cli
go build -mod=readonly -tags nolibopusfile -trimpath -buildvcs=false \
    -ldflags "-s -w -X github.com/Sendspin/sendspin-go-cli/internal/version.Version=$VERSION -X github.com/Sendspin/sendspin-go-cli/internal/version.Product=piCorePlayer-Sendspin -X github.com/Sendspin/sendspin-go-cli/internal/version.Manufacturer=piCorePlayer" \
    -o "/out/$OUTPUT_NAME" .
chmod 755 "/out/$OUTPUT_NAME"
tar --format=ustar --sort=name --owner=0 --group=0 --numeric-owner \
    --mode=0755 --mtime=@0 -C /out -cf - "$OUTPUT_NAME" | gzip -n -9 > "/out/$OUTPUT_NAME-$VERSION.tar.gz"
chown "${SENDSPIN_BUILD_UID:-0}:${SENDSPIN_BUILD_GID:-0}" "/out/$OUTPUT_NAME" "/out/$OUTPUT_NAME-$VERSION.tar.gz"
sha256sum "/out/$OUTPUT_NAME" "/out/$OUTPUT_NAME-$VERSION.tar.gz"
