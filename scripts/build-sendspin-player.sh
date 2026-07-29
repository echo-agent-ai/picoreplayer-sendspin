#!/bin/sh
set -eu

BUILDER_IMAGE='golang@sha256:b8bae5bd9ba9b1f89b635c91c24cc75cea335a16fb5076310f38566fc674b1ec'
GO_URL='https://go.dev/dl/go1.25.12.linux-arm64.tar.gz'
GO_SHA256='8b5884aef89600aef5b0b051fb971f11f49bb996521e911f30f02a66884f7bd2'
OPUS0_URL='https://deb.debian.org/debian/pool/main/o/opus/libopus0_1.3.1-3_arm64.deb'
OPUS0_SHA256='a7efb06da15cc7f1ffff62bfdd77ba43f2a2065b8b59185ad1d14031c5a9e354'
OPUSDEV_URL='https://deb.debian.org/debian/pool/main/o/opus/libopus-dev_1.3.1-3_arm64.deb'
OPUSDEV_SHA256='2d55c5f4a0e965f6bd71ed1bb6951ec477b996f65b3830930fe04f2b2fbe6dd7'
LIB_REPOSITORY='https://github.com/Sendspin/sendspin-go.git'
LIB_REVISION='830294f67f2a19607a7cdab0e11a3a3f71bd2749'
LIB_PATCH='patches/sendspin-go-v1.8.2-pcp-equalizer-dropdown-fixes.patch'
LIB_PATCH_SHA256='9438737be20fc439206c0402fb55415519548713e532121d0b210e340d5dace6'
CLI_REPOSITORY='https://github.com/Sendspin/sendspin-go-cli.git'
CLI_REVISION='5a382d305513f29b5093b73522bbc3b4650a1cb2'
CLI_PATCH='patches/sendspin-go-cli-v0.1.1-equalizer-dropdown.patch'
CLI_PATCH_SHA256='cdd9f4ccc02b15374d43c407acc78f51f1afcb142b1ce522547fa616731b2c67'
OUTPUT_NAME='sendspin-player-linux-arm64'

print_inputs() {
    cat <<EOF
{
  "builder_image": "$BUILDER_IMAGE",
  "go": {"url": "$GO_URL", "sha256": "$GO_SHA256"},
  "native_inputs": [
    {"name": "libopus0_1.3.1-3_arm64.deb", "url": "$OPUS0_URL", "sha256": "$OPUS0_SHA256"},
    {"name": "libopus-dev_1.3.1-3_arm64.deb", "url": "$OPUSDEV_URL", "sha256": "$OPUSDEV_SHA256"}
  ],
  "sources": [
    {"name": "sendspin-go", "repository": "$LIB_REPOSITORY", "revision": "$LIB_REVISION", "patch": "$LIB_PATCH", "patch_sha256": "$LIB_PATCH_SHA256"},
    {"name": "sendspin-go-cli", "repository": "$CLI_REPOSITORY", "revision": "$CLI_REVISION", "patch": "$CLI_PATCH", "patch_sha256": "$CLI_PATCH_SHA256"}
  ],
  "environment": {
    "CGO_ENABLED": "1", "GOOS": "linux", "GOARCH": "arm64", "GOARM64": "v8.0",
    "CC": "gcc", "CGO_CFLAGS": "-O2 -g -I/work/sysroot/usr/include/opus",
    "CGO_LDFLAGS": "-L/work/sysroot/usr/lib/aarch64-linux-gnu",
    "tags": "nolibopusfile", "trimpath": true, "buildvcs": false, "SOURCE_DATE_EPOCH": "0"
  }
}
EOF
}

validate_version() {
    case "$1" in
        v[0-9A-Za-z._-]*)
            case "$1" in
                *[!0-9A-Za-z._-]*)
                    echo "usage: $0 <v-version> <absolute-output-directory>" >&2
                    exit 2
                    ;;
            esac
            ;;
        *)
            echo "usage: $0 <v-version> <absolute-output-directory>" >&2
            exit 2
            ;;
    esac
}

if [ "${1:-}" = "--print-inputs" ]; then
    print_inputs
    exit 0
fi

if [ "${1:-}" != "--inside-container" ]; then
    VERSION=${1:-}
    OUTPUT_DIR=${2:-}
    validate_version "$VERSION"
    case "$OUTPUT_DIR" in
        /*) ;;
        *) echo "output directory must be absolute" >&2; exit 2 ;;
    esac
    SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
    PROJECT_DIR=$(dirname "$SCRIPT_DIR")
    mkdir -p "$OUTPUT_DIR"
    ARCHIVE_NAME="$OUTPUT_NAME-$VERSION.tar.gz"
    if [ -e "$OUTPUT_DIR/$OUTPUT_NAME" ] || [ -e "$OUTPUT_DIR/$ARCHIVE_NAME" ]; then
        echo "refusing to overwrite player output in $OUTPUT_DIR" >&2
        exit 2
    fi
    exec docker run --rm --platform linux/arm64 \
        -e SENDSPIN_BUILD_VERSION="$VERSION" \
        -e SENDSPIN_BUILD_UID="$(id -u)" \
        -e SENDSPIN_BUILD_GID="$(id -g)" \
        -v "$PROJECT_DIR:/project:ro" \
        -v "$OUTPUT_DIR:/out" \
        "$BUILDER_IMAGE" \
        sh /project/scripts/build-sendspin-player.sh --inside-container
fi

VERSION=${SENDSPIN_BUILD_VERSION:-}
validate_version "$VERSION"
PROJECT=/project
WORK=/work
OUTPUT="/out/$OUTPUT_NAME"
ARCHIVE="/out/$OUTPUT_NAME-$VERSION.tar.gz"

rm -rf "$WORK"
mkdir -p "$WORK/downloads" "$WORK/sysroot" "$WORK/src"
curl -fsSL "$GO_URL" -o "$WORK/downloads/go.tar.gz"
curl -fsSL "$OPUS0_URL" -o "$WORK/downloads/libopus0.deb"
curl -fsSL "$OPUSDEV_URL" -o "$WORK/downloads/libopus-dev.deb"
printf '%s  %s\n' \
    "$GO_SHA256" "$WORK/downloads/go.tar.gz" \
    "$OPUS0_SHA256" "$WORK/downloads/libopus0.deb" \
    "$OPUSDEV_SHA256" "$WORK/downloads/libopus-dev.deb" \
    "$LIB_PATCH_SHA256" "$PROJECT/$LIB_PATCH" \
    "$CLI_PATCH_SHA256" "$PROJECT/$CLI_PATCH" | sha256sum -c -
tar -C "$WORK" -xzf "$WORK/downloads/go.tar.gz"
dpkg-deb -x "$WORK/downloads/libopus0.deb" "$WORK/sysroot"
dpkg-deb -x "$WORK/downloads/libopus-dev.deb" "$WORK/sysroot"
git clone -q "$LIB_REPOSITORY" "$WORK/src/sendspin-go"
git clone -q "$CLI_REPOSITORY" "$WORK/src/sendspin-go-cli"
git -C "$WORK/src/sendspin-go" checkout -q --detach "$LIB_REVISION"
git -C "$WORK/src/sendspin-go-cli" checkout -q --detach "$CLI_REVISION"
git -C "$WORK/src/sendspin-go" apply --check "$PROJECT/$LIB_PATCH"
git -C "$WORK/src/sendspin-go" apply "$PROJECT/$LIB_PATCH"
git -C "$WORK/src/sendspin-go-cli" apply --check "$PROJECT/$CLI_PATCH"
git -C "$WORK/src/sendspin-go-cli" apply "$PROJECT/$CLI_PATCH"
printf 'go 1.24.7\n\nuse (\n\t./sendspin-go\n\t./sendspin-go-cli\n)\n' > "$WORK/src/go.work"
cat > "$WORK/pkg-config-opus" <<'EOF'
#!/bin/sh
case " $* " in
    *" --cflags "*) printf '%s\n' '-I/work/sysroot/usr/include/opus' ;;
    *" --libs "*) printf '%s\n' '-L/work/sysroot/usr/lib/aarch64-linux-gnu -lopus' ;;
    *" --modversion "*) printf '%s\n' '1.3.1' ;;
    *) exit 0 ;;
esac
EOF
chmod 755 "$WORK/pkg-config-opus"
export PATH="$WORK/go/bin:$PATH"
export GOTOOLCHAIN=local
export GOWORK="$WORK/src/go.work"
export GOCACHE="$WORK/gocache"
export GOMODCACHE="$WORK/gomodcache"
export CGO_ENABLED=1 GOOS=linux GOARCH=arm64 GOARM64=v8.0
export CC=gcc
export PKG_CONFIG="$WORK/pkg-config-opus"
export CGO_CFLAGS="-O2 -g -I$WORK/sysroot/usr/include/opus"
export CGO_LDFLAGS="-L$WORK/sysroot/usr/lib/aarch64-linux-gnu"
export SOURCE_DATE_EPOCH=0
cd "$WORK/src/sendspin-go-cli"
go build -tags nolibopusfile -trimpath -buildvcs=false \
    -ldflags "-X github.com/Sendspin/sendspin-go-cli/internal/version.Version=$VERSION" \
    -o "$OUTPUT" .
chmod 755 "$OUTPUT"
tar --format=ustar --sort=name --owner=0 --group=0 --numeric-owner \
    --mode=0755 --mtime=@0 -C /out -cf - "$OUTPUT_NAME" | gzip -n -9 > "$ARCHIVE"
chown "${SENDSPIN_BUILD_UID:-0}:${SENDSPIN_BUILD_GID:-0}" "$OUTPUT" "$ARCHIVE"
sha256sum "$OUTPUT" "$ARCHIVE"
