# Installation guide

## Before changing the player

1. In the existing piCorePlayer web UI, click **Main Page → Backup**. This writes the current RAM-backed settings to `mydata.tgz` on that SD card; it is not a disaster-recovery copy.
2. Shut the Pi down cleanly and make a full image of the current SD card, or keep that card untouched and use a second card. This is the reliable rollback.
3. Record the current pCP version, player name, network settings, and audio-card selection. The target for this build is exactly **piCorePlayer 11.1.0 64-bit**.

## Recommended first test: a second SD card

1. On the build host, verify the artifact:

   ```sh
   cd /path/to/picoreplayer-sendspin/build/releases/equalizer-dropdown.5-diagnostics.1/image
   sha256sum -c SHA256SUMS
   ```

2. In Raspberry Pi Imager, choose **Use custom** and select:

   ```text
   piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.img.xz
   ```

3. Confirm the compressed image SHA-256 is `9ab1b3ab4c554bee7d4b652da6bacb29fdb7803540d1aae66bc7772721a2fcaa`, then flash a **spare** microSD card. This is a structurally verified hardware-test candidate, not a production promotion; do not overwrite the known-good `.dropdown.4` card.
4. Boot the Raspberry Pi 4B and open the pCP web UI.
5. Configure the audio card as **IQaudio DAC Pro** (the exact pCP label may include DAC+/Pro). The IQaudio XLR Board is not a separate ALSA device.
6. Disable Squeezelite and leave Sendspin disabled while preparing ALSA.
7. Under **pCP Tweaks**, disable the ALSA equalizer, even if restoring settings makes it appear already configured, then reboot. On a fresh card this establishes a clean disabled state.
8. Under **pCP Tweaks**, enable the 10-band ALSA equalizer. piCorePlayer downloads its native `alsaequal.tcz` extension and dependencies; Sendspin must not download or vendor them. Reboot so those extensions load.
9. Return to the pCP equalizer settings, select the correct underlying IQaudio DAC device, save, and reboot again.
10. Open **Sendspin** and select the enumerated equalizer entry from the playback-device dropdown. Record and persist the exact identifier shown; do not assume it is `equal`. Selecting the physical IQaudio endpoint directly produces sound but bypasses EQ.
11. Start with the default FLAC, 150 ms buffer, and 48 kHz/16-bit limit. Leave the server empty for mDNS, or enter the Music Assistant host if discovery fails.
12. Enable Sendspin and save. Check status and `/var/log/sendspin-player.log` before testing playback.
13. Work through `HARDWARE-VALIDATION.md`, beginning with left/right XLR output, playback, reboot, and reconnect tests.

## Equalizer recovery

If the log reports that `libasound_module_pcm_equal.so` is missing, or the equalizer appears in the device list but playback reports `output not initialized`, do not add library-path symlinks and do not silently select the physical DAC. Use the complete native pCP lifecycle:

1. disable the ALSA equalizer;
2. reboot;
3. enable the ALSA equalizer and confirm pCP downloads its extension;
4. reboot;
5. configure the correct underlying DAC and exact Sendspin playback device;
6. reboot again.

The physical IQaudio endpoint is a deliberate temporary direct-output option, not an equalizer fallback. PulseAudio load errors are expected backend-fallback diagnostics on pCP; the actionable equalizer failure is the first ALSA plugin or PCM-open error.

## Sendspin log in pCP diagnostics

The post-`.5` `.dropdown.5-diagnostics.1` source profile adds **Sendspin player** to pCP's existing **Diagnostics → Logs** selector. It reads the canonical `/var/log/sendspin-player.log` through a fixed-path helper, shows at most the last 65,536 raw bytes, redacts common URL/query/header credentials, and HTML-escapes the result before placing it in pCP's text area. The Sendspin log is deliberately excluded from pCP's Pastebin upload action.

A missing, empty, or unreadable log is handled without a CGI failure. The selector does not accept arbitrary paths, and the diagnostics patch refuses to build if the expected pCP 11.1.0 `diag_logs.cgi` anchors have changed. This functionality is present in the locally published `.dropdown.5-diagnostics.1` candidate above and is intentionally absent from the immutable plain `.dropdown.5` predecessor.

## Preserving the current installation in place

An in-place installation is feasible and would preserve the existing pCP configuration, but this repository does **not yet ship a tested in-place installer**. Do not manually copy only the `.tcz` files: a complete installation must also update `onboot.lst`, create persistent Sendspin state, apply the guarded late-start patch, and run pCP's backup mechanism.

A safe installer should:

1. require exactly pCP 11.1.0 64-bit;
2. verify the unmodified startup/navigation anchors before writing;
3. create a rollback copy of every changed persistent file;
4. install both custom extensions and their checksums;
5. update `onboot.lst` once and in the correct order;
6. patch the live startup file without replacing unrelated saved configuration;
7. invoke `pcp_backup` and verify the resulting `mydata.tgz`;
8. leave Sendspin disabled until after reboot.

Use such an installer first on a clone of the current SD card. A stock pCP in-situ update can replace the patched startup or web files, so do not run one until a matching compatibility profile has been built and validated.
