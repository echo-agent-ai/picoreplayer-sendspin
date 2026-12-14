#!/bin/sh
set -eu

BUILDER_IMAGE="python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c"
SQUASHFS_DEB_URL="https://deb.debian.org/debian/pool/main/s/squashfs-tools/squashfs-tools_4.5.1-1_arm64.deb"
SQUASHFS_DEB_SHA256="31fe4b1315aedb076b54662662da00d52c7c6fa85d64d93f657a3cd5680f916c"
PROFILE="pcp-11.1.0-sendspin-cpp-cli-web-updates.3"
CONTAINER_RUNTIME="${PCP_IMAGE_CONTAINER_RUNTIME:-docker}"
PROJECT_ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
SQUASHFS_DEB="${PCP_SQUASHFS_DEB:-$PROJECT_ROOT/build/cache/image-toolchain/squashfs-tools_4.5.1-1_arm64.deb}"

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

if [ "${1:-}" = --print-inputs ]; then
    [ "$#" -eq 1 ] || fail "--print-inputs takes no other arguments"
    printf '{"builder_image":"%s","squashfs_deb_url":"%s","squashfs_deb_sha256":"%s","profile":"%s"}\n' \
        "$BUILDER_IMAGE" "$SQUASHFS_DEB_URL" "$SQUASHFS_DEB_SHA256" "$PROFILE"
    exit 0
fi

case $# in
    6) credential_mode=--signing-key; credential=$6 ;;  # legacy local rebuild
    7) credential_mode=$6; credential=$7
       case "$credential_mode" in --signing-key|--signature) ;; *) fail "expected --signing-key or --signature" ;; esac ;;
    *) fail "usage: $0 SOURCE_BUNDLE SOURCE_SHA256 IMAGE_ARCHIVE SENDSPIN_ARCHIVE OUTPUT_DIR [--signing-key|--signature] FILE" ;;
esac
SOURCE_BUNDLE=$1
EXPECTED_SOURCE_SHA256=$2
IMAGE_ARCHIVE=$3
SENDSPIN_ARCHIVE=$4
OUTPUT_DIR=$5
case "$EXPECTED_SOURCE_SHA256" in *[!0-9a-f]*) fail "invalid source SHA-256" ;; esac
[ "${#EXPECTED_SOURCE_SHA256}" -eq 64 ] || fail "invalid source SHA-256"
for input in "$SOURCE_BUNDLE" "$IMAGE_ARCHIVE" "$SENDSPIN_ARCHIVE" "$credential"; do
    case "$input" in /*) ;; *) fail "input paths must be absolute" ;; esac
    [ -f "$input" ] || fail "required input file not found"
done
case "$OUTPUT_DIR" in /*) ;; *) fail "output directory must be absolute" ;; esac
command -v "$CONTAINER_RUNTIME" >/dev/null 2>&1 || fail "container runtime not found"
mkdir -p "$PROJECT_ROOT/build"
VALIDATION_ROOT=$(mktemp -d "$PROJECT_ROOT/build/web-updates-rebuild.XXXXXX")
trap 'rm -rf "$VALIDATION_ROOT"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
cp "$SOURCE_BUNDLE" "$VALIDATION_ROOT/source.tar.gz"
actual=$(sha256sum "$VALIDATION_ROOT/source.tar.gz" | cut -d ' ' -f 1)
[ "$actual" = "$EXPECTED_SOURCE_SHA256" ] || fail "source bundle SHA-256 mismatch"
VALIDATED_SOURCE="$VALIDATION_ROOT/extracted"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PROJECT_ROOT" python3 -c '
from pathlib import Path
import sys
from pcp_sendspin.source_bundle import extract_rebuild_source_bundle
extract_rebuild_source_bundle(Path(sys.argv[1]), Path(sys.argv[2]), bound_files={
    "pcp_sendspin/source_bundle.py": Path(sys.argv[3]),
    "scripts/build-image-clean-room-web-updates.sh": Path(sys.argv[4]),
})
' "$VALIDATION_ROOT/source.tar.gz" "$VALIDATED_SOURCE" \
    "$PROJECT_ROOT/pcp_sendspin/source_bundle.py" "$PROJECT_ROOT/scripts/build-image-clean-room-web-updates.sh"

mkdir -p "$(dirname "$SQUASHFS_DEB")"
if [ ! -f "$SQUASHFS_DEB" ]; then
    curl -fL --max-time 180 -o "$SQUASHFS_DEB.part" "$SQUASHFS_DEB_URL"
    actual=$(sha256sum "$SQUASHFS_DEB.part" | cut -d ' ' -f 1)
    [ "$actual" = "$SQUASHFS_DEB_SHA256" ] || fail "squashfs-tools SHA-256 mismatch"
    mv "$SQUASHFS_DEB.part" "$SQUASHFS_DEB"
fi
[ "$(sha256sum "$SQUASHFS_DEB" | cut -d ' ' -f 1)" = "$SQUASHFS_DEB_SHA256" ] || fail "squashfs-tools SHA-256 mismatch"
CACHE="${PCP_CPP_RUNTIME_CACHE:-$PROJECT_ROOT/build/cache}"
PYTHONDONTWRITEBYTECODE=1 "$VALIDATED_SOURCE/picoreplayer-sendspin/scripts/build.sh" \
    --profile "$PROFILE" --download-runtime --cache-dir "$CACHE"
CACHE=$(CDPATH= cd -- "$CACHE" && pwd)
mkdir -p "$OUTPUT_DIR"
OUTPUT_PARENT=$(CDPATH= cd -- "$(dirname "$OUTPUT_DIR")" && pwd)
OUTPUT_NAME=$(basename "$OUTPUT_DIR")

"$CONTAINER_RUNTIME" run --rm --network none --pull never \
    --user "$(id -u):$(id -g)" --env HOME=/tmp --tmpfs /scratch:rw,exec,mode=1777 \
    --volume "$VALIDATED_SOURCE:/source:ro" --volume "$IMAGE_ARCHIVE:/inputs/image.img.xz:ro" \
    --volume "$SENDSPIN_ARCHIVE:/inputs/sendspin.tar.gz:ro" --volume "$SQUASHFS_DEB:/inputs/squashfs-tools.deb:ro" \
    --volume "$credential:/inputs/update-credential:ro" \
    --volume "$CACHE:/cache:ro" --volume "$OUTPUT_PARENT:/publication:rw" \
    "$BUILDER_IMAGE" sh -eu -c '
        mkdir -p /scratch/toolroot
        dpkg-deb -x /inputs/squashfs-tools.deb /scratch/toolroot
        export PATH="/scratch/toolroot/usr/bin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
        export PYTHONDONTWRITEBYTECODE=1
        cd /source/picoreplayer-sendspin
        ./scripts/build.sh --profile "$1" --image /inputs/image.img.xz \
            --sendspin /inputs/sendspin.tar.gz --cache-dir /cache --output-dir "/publication/$2" \
            "$3" /inputs/update-credential
    ' sh "$PROFILE" "$OUTPUT_NAME" "$credential_mode"
