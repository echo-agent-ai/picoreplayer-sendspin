# Build record: piCorePlayer 11.1.0 + Sendspin v0.1.1

Host-side record refreshed at **2026-07-25T21:04:55Z** after fixing the navigation race found during the first Raspberry Pi 4B boot. Structural verification is complete; corrected-image hardware validation remains pending in `HARDWARE-VALIDATION.md`.

## Compatibility tuple

| Input | SHA-256 |
|---|---|
| `piCorePlayer11.1.0-64Bit.img.xz` | `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9` |
| uncompressed official image | `80348d1d2da954d2bf12075bd2797668f5bec3cef74ed851d7a7b14c777187ad` |
| `sendspin-player-linux-arm64.tar.gz` | `46f4cc74c01ba98597d27efeb7dbe820c400e27232c5728144e24b3fa08dbbaa` |

## Generated artifact

Local artifact:

```text
build/out/piCorePlayer11.1.0-sendspin-v0.1.1-arm64.img.xz
```

SHA-256:

```text
350147cbccddb8f92d565910b7bc861de11f0095cdef35d2db23224d97c6fd0d
```

The adjacent manifest and `SHA256SUMS` are part of the artifact set. `build/` is ignored by Git; copy all three files together before cleaning the tree.

Generated extension SHA-256 values:

| Extension | SHA-256 |
|---|---|
| `pcp-sendspin.tcz` | `5a961dd3f6e3e5b8265e8345dac0031a542ea302ad964a907f5b5171b9fc9689` |
| `pcp-sendspin-www.tcz` | `da64ccf9763c38d37d024578a127df028a4e287c229f94a4fe91be8364e83685` |

## Host toolchain

- architecture: `aarch64`;
- Python: `3.11.15`;
- e2fsprogs/debugfs: `1.47.0`;
- squashfs-tools: `4.6.1`.

## Automated evidence

- 50 host tests passed.
- All runtime/CGI shell files and the patched startup script passed `sh -n`.
- The generated YAML was parsed by the real Sendspin v0.1.1 binary through a deliberate loopback connection failure; device-list mode was not used because upstream exits before loading configuration in that mode.
- CGI mutations require bounded form-encoded POST requests and a boot-scoped 192-bit token.
- The service launches as `tc:staff`, validates PID executable identity, performs bounded TERM/KILL shutdown, and rotates oversized logs.
- The final compressed image and manifest passed `sha256sum -c SHA256SUMS`.
- `xz -t` accepted the compressed image.
- The independently re-extracted ext filesystem passed all five `e2fsck -fn` passes.
- The independently extracted image contained:
  - `pcp-sendspin.tcz` and `pcp-sendspin-www.tcz` after the stock web extension in `onboot.lst`;
  - a disabled default `player.yaml`;
  - no `sendspin/enabled` marker;
  - exactly one marked startup block before LMS auto-start;
  - one Sendspin navigation style, active-page case, and link;
  - no duplicate `/var/www/cgi-bin/pcp-functions` payload in the custom TCZ;
  - an executable post-load hook and uniquely staged patched navigation file;
  - executable mode `0755` on the player, runtime helpers, service, CGI, and navigation hook.
- The navigation hook replaced a stock live `pcp-functions` symlink correctly when executed by the exact BusyBox 1.36.1 binary extracted from pCP 11.1.0.
- The generated player is an AArch64 ELF with interpreter `/lib/ld-linux-aarch64.so.1`.

## Reproducibility evidence

Two clean corrected builds from the same checkout and input files were written to separate output directories. Byte-for-byte `cmp` passed for both the `.img.xz` and `.manifest.json`. Both compressed images had the exact SHA-256 shown above.

The builder fixes SquashFS creation/file times and uses `E2FSPROGS_FAKE_TIME` plus explicit ext4 inode/superblock normalization. This is what makes generated image bytes stable across runs with this toolchain.

## Unverified

No Raspberry Pi has booted this image yet. No real DAC/HAT/USB output, Music Assistant discovery, playback, synchronization, reconnect, persistence, temperature, or long-duration behavior has been tested. Those remain release gates, not optional follow-up checks.
