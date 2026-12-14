# Sendspin C++ 1.0.1 for piCorePlayer 11.1.0 ARM64

Built locally on 2026-12-13 with profile `pcp-11.1.0-sendspin-cpp-cli-web-updates.2`.
The [October build](BUILD-RECORD-11.1.0-WEB-UPDATES.1.md) reported
`sendspin-cli 0.3.0-pcp.1+05f99441`. The player extracted from the new image reports:

```text
sendspin-cli 1.0.1-pcp.1+ee76f35f
sendspin-cpp v0.10.0
```

## Files and installation

Local directory in the original checkout: `build/releases/cpp-web-updates.2/`.
In `image/`, run `sha256sum -c SHA256SUMS` to verify the four files with prefix
`piCorePlayer11.1.0-sendspin-cpp-cli-v1.0.1-pcp.1-web-updates.2-arm64`.

- `.pcpsu` (1,389,261 bytes): upload through **Sendspin → Updates and recovery**
  on `cpp-web-updates.1`, verify, install and reboot when ready.
  SHA-256 `4fd6e52ad56335f2daff06678ffa0f8c0781a066d39668381a602eb5da375bb4`.
- `.img.xz` (105,546,068 bytes): flash a new card for a fresh installation.
  SHA-256 `25fc3da60f6c92dc4c1213bfa6db6eee5f24cd7371621cf5d3124680d2c4be19`.
- `.manifest.json`: SHA-256 `86d7bc83e3ca98e7b4584d2aecde517d84997bed823f1a08decb1ea933817842`.
- `.rebuild-source.tar.gz`: SHA-256 `c7cb7809023bf603ac42b67cf554b4eebc7f294fb7a49d3878b5a30407133c1b`.

## Build inputs

- Official piCorePlayer 11.1.0 64-bit image SHA-256:
  `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9`.
- [CLI v1.0.1](https://github.com/Sendspin/sendspin-cpp-cli/releases/tag/v1.0.1):
  `ee76f35f851a468e9eae01f22354a38a98d85129`. SDK v0.10.0:
  `a10289a838a0c3e777efdd73b8ad19506b8f2bc9`.
- The appliance patches and dependency hashes are in the rebuild source.
  `player/player-build.json` records the ARM64 build. Player archive SHA-256:
  `f92aeb5c2db4c585c7494b4ed2cecb17c729c598ffeae66355c361b8de111daf`.
  Binary SHA-256: `6cb953dd2102a64851a2b056ebf3bb6ca8ad5df3090ef3c51b4b3341a777b00f`.
- Factory generation: `4588ed3329afb40019fc9b9271473da283e03bf7643f42b5e6830dfad43ef7bf`.
  The signed compatibility record retains October's on-disk state identifier
  `cpp-sdk-1d9ef34a97e5422ce634b162910e60001d213ced` and bootstrap ABI 1.

## Verification

- `verification/host-tests.log` and `verification/runtime-tests.log`: 234 host
  checks passed. All seven skipped runtime checks passed separately on ARM64.
  The local-control regression blocks atomic state replacement, checks that
  `player-vol` and `player-mute` fail without changing the applied gain, then
  restores writes and verifies the saved volume and mute after restart.
- `verification/image.json`: all four hashes matched. The inspector verified
  Ed25519 with the installed public key, equal image and bundle payloads,
  unchanged partition layout and non-Linux bytes, a clean filesystem, startup,
  generated web integration, 18 runtime packages and 14 shell scripts. Sendspin
  starts disabled. The image contains no device keys or private signing key.
- `verification/upgrade.json`: Chromium exercised October's updater with both
  signed releases, including install, cancellation, activation, rollback and
  recovery. The loopback appliance used aiosendspin 10.0.0, simulated boot
  transitions and checked the paired state across `.1 → .2 → .1`.
- `verification/assembled-interop.json`: the extracted new player paired over
  an encrypted connection. At 48 kHz/16-bit the ALSA capture was silent on first
  use and after restarting muted. At volume 23 the peak was 452, including
  after restart. Reset removed trust and preserved identity.

No live device was updated. Physical Pi boot, DAC output and interoperability
with the installed Music Assistant instance remain untested for this build.
