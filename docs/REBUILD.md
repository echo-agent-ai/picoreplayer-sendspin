# Rebuild procedure

This document is the shortest complete path from a fresh checkout to a structurally verified image. It is intentionally explicit so a future maintainer does not need the original reverse-engineering session.

## 1. Prepare the host

Install Python 3.11+, `e2fsprogs`, and `squashfs-tools`. No Python packages outside the standard library are required.

```sh
sudo apt-get install python3 e2fsprogs squashfs-tools
git clone <this-repository-url>
cd picoreplayer-sendspin
```

Confirm the required tools:

```sh
command -v python3 debugfs e2fsck mksquashfs unsquashfs
```

## 2. Run the tests before building

```sh
./scripts/test.sh
```

Do not build around a failing patch test. A failed navigation or startup-anchor test is evidence that the upstream contract changed.

## 3. Inspect the pinned release profile

`pcp_sendspin/build.py` contains immutable `ReleaseProfile` entries. The current profile pins:

- the official pCP 11.1.0 64-bit image URL and compressed SHA-256;
- the stock web extension name expected inside that image;
- the official Sendspin v0.1.1 ARM64 tarball URL and SHA-256;
- the exact binary member expected in the tarball.

Never replace an old profile in place for a new release. Add a new profile and keep the old one buildable until the new profile passes hardware validation.

## 4. Build from clean inputs

For a networked build:

```sh
rm -rf build/work build/out
./scripts/build.sh
```

Downloads are cached under `build/cache/`; every cached artifact is re-hashed before use. To prove the URLs still reproduce the profile, delete the cache first.

For an offline build:

```sh
rm -rf build/work build/out
./scripts/build.sh \
  --image /media/releases/piCorePlayer11.1.0-64Bit.img.xz \
  --sendspin /media/releases/sendspin-player-linux-arm64.tar.gz
```

Use `--keep-uncompressed` only when an `.img` is needed locally. The default retains the flashable `.img.xz`, manifest, and checksums.

## 5. What the builder does

1. verifies both upstream SHA-256 values;
2. decompresses a private copy of the official image;
3. parses the DOS/MBR table in Python and requires exactly one Linux partition;
4. copies that partition to a normal file—without mounting it;
5. extracts `onboot.lst`, `mydata.tgz`, and the stock web TCZ with `debugfs`;
6. validates the Sendspin payload as an AArch64 ELF;
7. builds `pcp-sendspin.tcz` from `overlay/runtime` plus that binary;
8. extracts the stock web extension, patches its exact `pcp-functions`, and builds `pcp-sendspin-www.tcz` from `overlay/www`;
9. rewrites only `usr/local/etc/init.d/pcp_startup.sh` inside `mydata.tgz`, preserving tar metadata;
10. adds the custom extensions to `onboot.lst` after the stock web extension;
11. generates a disabled default `player.yaml` through the same validated config writer used by the web UI;
12. injects all generated files with `debugfs` and normalizes generated timestamps;
13. runs read-only `e2fsck -fn`;
14. splices the fixed-size partition back into the copied image;
15. extracts the final partition again and verifies every injected file by SHA-256;
16. verifies the startup marker inside the final `mydata.tgz`;
17. writes the compressed image, JSON manifest, and `SHA256SUMS`.

Any failed invariant aborts the build and leaves the official input untouched.

## 6. Verify the output

```sh
cd build/out
sha256sum -c SHA256SUMS
python3 -m json.tool piCorePlayer11.1.0-sendspin-v0.1.1-arm64.manifest.json >/dev/null
```

The manifest records input hashes, the uncompressed official-image hash, partition geometry, generated extension hashes, output hashes, and the explicit `hardware_validation: required` state.

For a reproducibility check, build twice from the same checkout and inputs into separate output directories, then compare the compressed image SHA-256 values. If they differ, inspect SquashFS and ext4 timestamps before accepting the release.

## 7. Flash and validate

Verify the image checksum, flash the `.img.xz` with a trusted imaging tool, and complete `docs/HARDWARE-VALIDATION.md`. Do not mark playback, discovery, synchronization, or reboot behavior as passing based on host-side structural checks.

## 8. Recover

If the custom image does not boot or audio fails:

1. capture serial/console output and `/var/log/sendspin-player.log` when available;
2. disable Sendspin in the web page or remove `tce/sendspin/enabled` from another Linux host;
3. re-enable Squeezelite if needed;
4. flash the retained official pCP image to the spare card;
5. preserve the failing image, manifest, and exact hardware identity for diagnosis.
