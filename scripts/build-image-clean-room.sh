#!/bin/sh
set -eu

BUILDER_IMAGE="python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c"
SQUASHFS_DEB_URL="https://deb.debian.org/debian/pool/main/s/squashfs-tools/squashfs-tools_4.5.1-1_arm64.deb"
SQUASHFS_DEB_SHA256="31fe4b1315aedb076b54662662da00d52c7c6fa85d64d93f657a3cd5680f916c"
PROFILE="pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1"
CONTAINER_RUNTIME="${PCP_IMAGE_CONTAINER_RUNTIME:-docker}"
PROJECT_ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
SQUASHFS_DEB="${PCP_SQUASHFS_DEB:-$PROJECT_ROOT/build/cache/image-toolchain/squashfs-tools_4.5.1-1_arm64.deb}"

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

print_inputs() {
    printf '{\n'
    printf '  "builder_image": "%s",\n' "$BUILDER_IMAGE"
    printf '  "squashfs_deb_url": "%s",\n' "$SQUASHFS_DEB_URL"
    printf '  "squashfs_deb_sha256": "%s",\n' "$SQUASHFS_DEB_SHA256"
    printf '  "profile": "%s"\n' "$PROFILE"
    printf '}\n'
}

if [ "${1:-}" = "--print-inputs" ]; then
    [ "$#" -eq 1 ] || fail "--print-inputs does not accept other arguments"
    print_inputs
    exit 0
fi

[ "$#" -eq 5 ] || fail "usage: $0 SOURCE_BUNDLE SOURCE_SHA256 IMAGE_ARCHIVE SENDSPIN_ARCHIVE OUTPUT_DIR"
SOURCE_BUNDLE=$1
EXPECTED_SOURCE_SHA256=$2
IMAGE_ARCHIVE=$3
SENDSPIN_ARCHIVE=$4
OUTPUT_DIR=$5

case "$EXPECTED_SOURCE_SHA256" in
    *[!0-9a-f]*) fail "source bundle SHA-256 must be 64 lowercase hexadecimal characters" ;;
esac
[ "${#EXPECTED_SOURCE_SHA256}" -eq 64 ] || fail "source bundle SHA-256 must be 64 lowercase hexadecimal characters"
for input in "$SOURCE_BUNDLE" "$IMAGE_ARCHIVE" "$SENDSPIN_ARCHIVE"; do
    case "$input" in
        /*) ;;
        *) fail "input paths must be absolute: $input" ;;
    esac
    [ -f "$input" ] || fail "input file not found: $input"
done
case "$OUTPUT_DIR" in
    /*) ;;
    *) fail "output directory must be absolute: $OUTPUT_DIR" ;;
esac

ACTUAL_SOURCE_SHA256=$(sha256sum "$SOURCE_BUNDLE" | cut -d ' ' -f 1)
[ "$ACTUAL_SOURCE_SHA256" = "$EXPECTED_SOURCE_SHA256" ] || fail "source bundle SHA-256 mismatch: expected $EXPECTED_SOURCE_SHA256, got $ACTUAL_SOURCE_SHA256"

command -v "$CONTAINER_RUNTIME" >/dev/null 2>&1 || fail "container runtime not found: $CONTAINER_RUNTIME"
command -v curl >/dev/null 2>&1 || fail "curl is required to acquire the pinned squashfs-tools archive"
command -v python3 >/dev/null 2>&1 || fail "python3 is required to validate the rebuild-source bundle"

VALIDATION_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/pcp-sendspin-source.XXXXXX")
cleanup_validation() {
    rm -rf "$VALIDATION_ROOT"
}
trap cleanup_validation EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
PRIVATE_BUNDLE="$VALIDATION_ROOT/source.tar.gz"
VALIDATED_SOURCE="$VALIDATION_ROOT/extracted"
cp "$SOURCE_BUNDLE" "$PRIVATE_BUNDLE"
PRIVATE_SOURCE_SHA256=$(sha256sum "$PRIVATE_BUNDLE" | cut -d ' ' -f 1)
[ "$PRIVATE_SOURCE_SHA256" = "$EXPECTED_SOURCE_SHA256" ] || fail "private source bundle SHA-256 mismatch: expected $EXPECTED_SOURCE_SHA256, got $PRIVATE_SOURCE_SHA256"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PROJECT_ROOT" python3 -c '
from pathlib import Path
import sys
from pcp_sendspin.source_bundle import extract_rebuild_source_bundle

extract_rebuild_source_bundle(
    Path(sys.argv[1]),
    Path(sys.argv[2]),
    bound_files={
        "pcp_sendspin/source_bundle.py": Path(sys.argv[3]),
        "scripts/build-image-clean-room.sh": Path(sys.argv[4]),
    },
)
' "$PRIVATE_BUNDLE" "$VALIDATED_SOURCE" \
  "$PROJECT_ROOT/pcp_sendspin/source_bundle.py" "$PROJECT_ROOT/scripts/build-image-clean-room.sh"

mkdir -p "$(dirname "$SQUASHFS_DEB")"
if [ ! -f "$SQUASHFS_DEB" ] || [ "$(sha256sum "$SQUASHFS_DEB" | cut -d ' ' -f 1)" != "$SQUASHFS_DEB_SHA256" ]; then
    temporary="$SQUASHFS_DEB.part"
    rm -f "$temporary"
    curl -fL --retry 3 -o "$temporary" "$SQUASHFS_DEB_URL"
    actual=$(sha256sum "$temporary" | cut -d ' ' -f 1)
    [ "$actual" = "$SQUASHFS_DEB_SHA256" ] || {
        rm -f "$temporary"
        fail "squashfs-tools archive SHA-256 mismatch: expected $SQUASHFS_DEB_SHA256, got $actual"
    }
    mv "$temporary" "$SQUASHFS_DEB"
fi

mkdir -p "$OUTPUT_DIR"
OUTPUT_PARENT=$(CDPATH= cd -- "$(dirname "$OUTPUT_DIR")" && pwd)
OUTPUT_NAME=$(basename "$OUTPUT_DIR")

"$CONTAINER_RUNTIME" run --rm --network none \
    --user "$(id -u):$(id -g)" \
    --env HOME=/tmp \
    --tmpfs /scratch:rw,exec,mode=1777 \
    --volume "$VALIDATED_SOURCE:/source:ro" \
    --volume "$IMAGE_ARCHIVE:/inputs/image.img.xz:ro" \
    --volume "$SENDSPIN_ARCHIVE:/inputs/sendspin.tar.gz:ro" \
    --volume "$SQUASHFS_DEB:/inputs/squashfs-tools.deb:ro" \
    --volume "$OUTPUT_PARENT:/publication:rw" \
    "$BUILDER_IMAGE" \
    sh -eu -c '
        mkdir -p /scratch/toolroot
        dpkg-deb -x /inputs/squashfs-tools.deb /scratch/toolroot
        export PATH="/scratch/toolroot/usr/bin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
        export PYTHONDONTWRITEBYTECODE=1
        cd /source/picoreplayer-sendspin
        ./scripts/build.sh \
            --profile "$1" \
            --image /inputs/image.img.xz \
            --sendspin /inputs/sendspin.tar.gz \
            --output-dir "/publication/$2"
    ' sh "$PROFILE" "$OUTPUT_NAME"
