# Build record: piCorePlayer 11.1.0 + Sendspin equalizer dropdown.5

**Build date:** 2026-07-28
**Status:** **STRUCTURALLY VERIFIED — HARDWARE TEST REQUIRED**
**Canonical local release:** `build/releases/equalizer-dropdown.5/`

This is a flashable ARM64 trial image for a spare microSD card. It is not a declaration that Raspberry Pi hardware validation has passed. Keep the known-good `.dropdown.4` card and release set unchanged for rollback.

## Purpose and scope

`.dropdown.5` keeps the hardware-proven `.dropdown.4` Sendspin patches and adds an appliance-side readiness gate for piCorePlayer's native ALSA equalizer lifecycle.

The image:

- advertises `pcm.equal` only when the persisted pCP state and all runtime dependencies are ready;
- removes only the exact Sendspin-managed ALSA hint when equalization is disabled or no longer ready;
- fails closed when enabled state is missing, invalid, incomplete, or ambiguous;
- propagates readiness errors before starting `sendspin-player`;
- keeps CGI device enumeration read-only;
- explains the proven pCP disable/reboot/enable/reboot/configure/reboot sequence in the web UI;
- keeps the physical DAC as an explicit equalizer bypass;
- does **not** bundle or download `alsaequal.tcz`, `caps.tcz`, or any other equalizer package.

piCorePlayer remains the sole owner of package acquisition and persisted equalizer settings.

## Canonical flash artifact

```text
build/releases/equalizer-dropdown.5/image/piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-arm64.img.xz
```

| Artifact | SHA-256 | Bytes |
|---|---|---:|
| compressed ARM64 image | `c2663ff53362acc1dbf702202c8e5eb09f70952f302e100356d69633176bfb8c` | `104849812` |
| uncompressed ARM64 image | `9fa2d6c2835ee5d8aad20dc75fcc46bebb906461d9021d1cd3671a3349b45ac9` | `226492416` |
| host manifest | `af45e21593d53a94687996d8f5afb8fda1e7bd1187715a1b760ee9872746e641` | `6802` |
| rebuild-source bundle | `48e1c746b057e37c1a3993a7b735fb1c6134a574fb30fd9797dc50ed6a2a3cc3` | `60722` |
| host `SHA256SUMS` | `1165d66cc0e02af89f18f3aa566f508c4aad4f994c9472ba3e7cc0a8dfd38566` | `439` |
| clean-room manifest | `5c73b76c1b48e80f3f9ccd2206cba2338bd0334777f1ec9251f47fde3ec35ea4` | `6632` |

## Player and extension identities

| Component | SHA-256 | Bytes |
|---|---|---:|
| ARM64 `sendspin-player` | `f1594d8138d8bc3b8f91fdec6838f64833a0f56b9903a925495a976342cb0649` | `12116288` |
| normalized player archive | `5d7f2ed4c499287dc6354229413af441f74638568b1a125d3ca8cd224e4abc9d` | `6538012` |
| `pcp-sendspin.tcz` | `5d754ae45ba67de6e2d849ef254743bd851863b1126b46060cc6f8d6a4eb0b3a` | `6737920` |
| `pcp-sendspin-www.tcz` | `c559eb436f0883b2a4f8ee383c4197a3573d4c4161adea3d2d661f4fb27e7946` | `24576` |
| `pcp-sendspin.tcz.dep` | `ee96181fe79526c6e29466efc71c35d717b1c54c88a49471f494363ea8813511` | `30` |
| generated `player.yaml` | `57d3edbb6acea9e08917c02c351cb897e318bd7cedc40782b53418c123d9a4b4` | `196` |

The shipped binary contains exactly one `v0.1.1-pcp-equalizer-dropdown.5` identity and no `.dropdown.4` identity. `go version -m` reports Go `1.25.12`, `GOARCH=arm64`, `CGO_ENABLED=1`, `-trimpath`, and the `nolibopusfile` build tag.

## Pinned inputs

| Input | Identity |
|---|---|
| official pCP image | `piCorePlayer11.1.0-64Bit.img.xz` |
| official pCP SHA-256 | `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9` |
| Sendspin CLI commit | `7b815bfa43ed2e5b3119ce49ab0129928ca46b7f` |
| Sendspin library commit | `0c37c6b00c777b718d6da03594dfac4822123760` |
| pinned Go ARM64 archive | `20257aefc43f8512744634e19698ec79844d172336e9c590bf5ad580ca9254e1` |
| pinned Debian ARM64 `libopus0` | `956a692b1620620fb9366d3cd46fb3baf5609a28b5da42d3689d281b136cbe48` |
| player builder image | `golang@sha256:b8bae5bd9ba9b1f89b635c91c24cc75cea335a16fb5076310f38566fc674b1ec` |
| clean-room image builder | `python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c` |
| clean-room SquashFS package | `31fe4b1315aedb076b54662662da00d52c7c6fa85d64d93f657a3cd5680f916c` |
| player-builder script | `aad701599708b2c80fad30867f00fa0da04c2b2abd69036cbf40a645ecb90714` |

## Source provenance

The build was produced from an intentionally dirty integration working tree:

- Git revision: `82750c5a16b541b4e7c885be3736c8563b454443`
- Git dirty: `true`
- Git-status SHA-256: `67150ee7f03ce46a6736be9015e7945a51a5b4440f59897e31662f8ce5e9a176`
- runtime overlay tree: `dec0ababa201a6c6d4925efb878be3bb70d8a038c4a2a2b0283e691992743e22`
- web overlay tree: `679c40f588629ec93e60019c3723fa2087cc5282efb68090d2f1d75b5f008745`
- project-controlled rebuild source: `48e1c746b057e37c1a3993a7b735fb1c6134a574fb30fd9797dc50ed6a2a3cc3`

The rebuild-source bundle is the portable source of truth. It is strictly extracted, binds the clean-room wrapper and source-bundle validator to the caller's reviewed copies, and rejects absolute paths, traversal, symlinks, hardlinks, special files, extra roots, duplicate members, and unapproved files.

## Validation evidence

### Tests and shell compatibility

- canonical repository suite: **109/109 passed**;
- equalizer readiness/helper suite: **15/15 passed**;
- service suite: **18/18 passed**;
- CGI suite: **16/16 passed**;
- the signal-shutdown service test passed in the full suite and in repeated isolated runs;
- all executable shell, init, installer, and CGI scripts parse under host `/bin/sh` and the exact extracted pCP BusyBox `ash`;
- exact pCP BusyBox SHA-256: `9ed2b096a694c0f3e760bf5b7c8e598affefd10469036e20fbda8924ef24ab52`;
- required BusyBox applets are present;
- `git diff --check` passed.

### Real pCP 11.1.0 lifecycle fixture

The readiness helper was exercised against `pcp.cfg` and `asound.conf` extracted from the actual pCP 11.1.0 image, plus the native pCP 16.x AArch64 equalizer packages:

- disabled state preserved stock `asound.conf` byte-for-byte;
- ready state added exactly one managed hint and was idempotent;
- missing CAPS returned nonzero, removed the stale managed hint, preserved unrelated ALSA bytes, and retained mode `0640`;
- ambiguous duplicate `ALSAeq` state returned nonzero without changing unrelated ALSA content.

Native package evidence:

- pCP's CGI invokes `pcp-load -w alsaequal.tcz`;
- `alsaequal.tcz` contains both expected modules under `/usr/local/lib/alsa-lib/`;
- `alsaequal.tcz.dep.pcp` names `libasound.tcz` and `caps.tcz`;
- `caps.tcz` contains `/usr/local/lib/ladspa/caps.so`;
- package MD5 sidecars verified (`alsaequal`: `c3187294489e4aa382f1c459968485a2`; CAPS: `913f1305dd81c18e722178036f28064b`).

No equalizer package appears in the image's `onboot.lst` or optional-extension inventory introduced by this build.

### Independent image inspection

The compressed image was decompressed and inspected without mounting:

- MBR: FAT partition at sector `8192`, Linux partition at sector `270336`;
- Linux partition length: `172032` sectors;
- `e2fsck -fn`: clean;
- embedded TCZ MD5 sidecars: pass;
- SquashFS metadata: root/root with expected executable modes;
- runtime player, helper, config tool, run wrapper, init script, CGI, and installer match frozen inputs byte-for-byte;
- generated navigation and default config reproduce byte-for-byte;
- persistent startup hook appears exactly once;
- boot/FAT and non-Linux image regions are byte-identical to the hardware-proven `.dropdown.4` image;
- only the Linux partition changed;
- `onboot.lst` contains exactly `pcp.tcz`, `pcp-11.1.0-www.tcz`, `pcp-sendspin.tcz`, and `pcp-sendspin-www.tcz`.

## Reproducibility

### Player A/B

Two isolated player builds produced byte-identical binaries and archives:

- binary: `f1594d8138d8bc3b8f91fdec6838f64833a0f56b9903a925495a976342cb0649`;
- archive: `5d7f2ed4c499287dc6354229413af441f74638568b1a125d3ca8cd224e4abc9d`.

### Host image A/B

Two independent host publications were byte-identical for all canonical files:

- compressed image;
- manifest;
- rebuild-source bundle;
- `SHA256SUMS`.

### Clean-room image

The digest-pinned ARM64 clean-room build ran with construction networking disabled and produced:

- byte-identical compressed image: **PASS**;
- byte-identical rebuild-source bundle: **PASS**;
- identical uncompressed image SHA-256: **PASS**;
- equivalent manifest semantics: **PASS**.

Manifest differences are restricted to expected host/tool provenance: tool binary hashes and versions, generic mounted input filenames, and absent Git metadata inside the source-only environment. No input hash, profile, partition, extension, runtime overlay, output, or source hash differs.

## Review limitation

No independent subagent reviewer was spawned because subagents require Arthur's explicit approval. The exact `.dropdown.4 → .dropdown.5` executable-closure diff was reviewed in-process and is limited to:

1. `pcp-sendspin-alsa-hint` readiness/stale-hint logic;
2. read-only CGI guidance;
3. the pinned `.dropdown.5` release profile/default;
4. the clean-room wrapper's `.dropdown.5` profile selection.

This limitation is acceptable for a clearly labelled spare-card hardware trial, not for silently declaring production release readiness.

## Hardware test boundary

Use a spare microSD card. Do not overwrite the known-good card.

Confirmed recovery/setup sequence:

1. Disable ALSA Equalizer in pCP.
2. Reboot.
3. Enable ALSA Equalizer and let pCP download its native extension.
4. Reboot.
5. Select the underlying DAC in pCP and the equalizer endpoint in Sendspin.
6. Reboot again.
7. Confirm playback and audible equalization.
8. Confirm selecting the physical DAC in Sendspin bypasses EQ only when deliberately chosen.

Hardware validation must still confirm boot, networking, device enumeration, playback, restart behavior, equalizer recovery, and bypass semantics on the Raspberry Pi before this candidate can be promoted beyond trial status.
