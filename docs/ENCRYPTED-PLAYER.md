# Encrypted Sendspin player

The `v0.1.1-pcp-encrypted.1` profile builds on the `.dropdown.5-diagnostics.1` appliance, retaining its equalizer/device-selection, safe-volume and diagnostics fixes, plus the existing watchdog/setup improvements.

It is a locally patched player, not a new official Sendspin release. It combines CLI revision `5a382d305513f29b5093b73522bbc3b4650a1cb2` with the SDK's unreleased encrypted-protocol branch at `b5e0ae56d9a3944ae930a16ddf3ee54d7e198593`. Versioned cumulative patches and the digest-pinned Go builder are included in the rebuild-source bundle.

## Pair with Music Assistant

1. Boot the new image on a spare card. Configure the sound device in piCorePlayer and disable Squeezelite.
2. Open **Sendspin**, configure your player/server/device, enable Sendspin, and save.
3. In **Sendspin Pairing**, press **Pairing token**. This briefly restarts a running player and displays a token only in that POST response.
4. Open the new player's settings in Music Assistant, choose **Setup**, and paste that token into its pairing-token flow.
5. Confirm Music Assistant reports a paired, encrypted connection. Press **Require pairing** in piCorePlayer to disable encrypted unpaired access if desired.

The new public-key identity differs from the old UUID. Music Assistant may show a new player; reapply its room/group settings. Existing `player.yaml` and legacy identity are preserved for rollback. Creating a token or changing policy does not enable or start a previously stopped player.

**Reset pairings** removes stored trust and outstanding tokens but retains the device identity. **Allow unpaired** permits encrypted unpaired playback when the server also approves it. It never enables plaintext fallback. This release supports token pairing, not PIN pairing. The existing piCorePlayer settings page itself remains HTTP; exchange the token on your trusted local network.

## Persistence

Security state lives in `/etc/sysconfig/tcedir/sendspin/security/`:

- `identity.key`: per-device X25519 identity, generated at first use;
- `state.json`: pairing records, pending token and unpaired-access policy;
- `.lock`: serializes local state operations.

The directory is private and owned by `tc:staff`; credential files are mode `0600`. Configuration saves use isolated validation state and do not rewrite these credentials. Do not delete individual security files as a reset: use **Reset pairings**. Back up the directory privately along with your configuration; do not copy one device's identity onto multiple active players.

## Build and verify

```sh
./scripts/test.sh
./scripts/build.sh --output-dir build/releases/encrypted.1/image
```

The builder uses `scripts/build-sendspin-player-encrypted.sh` for the ARM64 player, checks all pinned hashes, and emits the image, manifest, deterministic rebuild-source bundle and `SHA256SUMS`. The historical diagnostics profile cannot be rebuilt using the new overlays; use its historical source bundle.

The independent interoperability fixture uses a project-local Python environment containing `aiosendspin[server]==9.1.1`. It binds only loopback, disables legacy/noncompliant clients and uses fresh temporary credentials. To test the full production ALSA path without a physical sound device:

```sh
export PCP_VERIFY_PLAYER="$PWD/build/encrypted-player/release-player-a/sendspin-player-linux-arm64"
build/encrypted-player/venv/bin/python scripts/verify-encrypted-player.py \
  --player "$PCP_VERIFY_PLAYER" \
  --probe scripts/secure-alsa-probe.py \
  --output build/encrypted-player/evidence/alsa-interop.json
```

The fixture verifies encrypted PCM before and after token pairing, trusted reconnect after process restart, remote unpair and identity-preserving reset. Its ALSA sink is an isolated file/null pipeline with a paced FIFO; it does not use a physical DAC.

## Hardware gate

Host interop and virtual ALSA evidence do not prove Pi boot, audible IQaudio equalization, reboot persistence, network rediscovery or multiroom synchronization. Complete the encrypted-candidate section of `HARDWARE-VALIDATION.md` on the target before replacing the hardware-proven `.dropdown.4` rollback card. No in-place update or live-device deployment is performed by the image builder.
