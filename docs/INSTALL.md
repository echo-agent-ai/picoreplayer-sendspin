# Installation guide

## Before changing the player

1. In the existing piCorePlayer web UI, click **Main Page → Backup**. This writes the current RAM-backed settings to `mydata.tgz` on that SD card; it is not a disaster-recovery copy.
2. Shut the Pi down cleanly and make a full image of the current SD card, or keep that card untouched and use a second card. This is the reliable rollback.
3. Record the current pCP version, player name, network settings, and audio-card selection. The target for this build is exactly **piCorePlayer 11.1.0 64-bit**.

## Recommended first test: a second SD card

1. On the build host, verify the artifact:

   ```sh
   cd /home/arthur/projects/picoreplayer-sendspin/build/out
   sha256sum -c SHA256SUMS
   ```

2. In Raspberry Pi Imager, choose **Use custom** and select:

   ```text
   piCorePlayer11.1.0-sendspin-v0.1.1-arm64.img.xz
   ```

3. Flash a spare microSD card. Do not overwrite the known-good card.
4. Boot the Raspberry Pi 4B and open the pCP web UI.
5. Configure the audio card as **IQaudio DAC Pro** (the exact pCP label may include DAC+/Pro). The IQaudio XLR Board is not a separate ALSA device.
6. Disable Squeezelite, then reboot once to confirm the normal pCP configuration is stable.
7. Open **Sendspin**, list audio devices, and select the IQaudio device explicitly if the empty/default choice does not use it.
8. Start with the default FLAC, 150 ms buffer, and 48 kHz/16-bit limit. Leave the server empty for mDNS, or enter the Music Assistant host if discovery fails.
9. Enable Sendspin and save. Check status and `/var/log/sendspin-player.log` before testing playback.
10. Work through `HARDWARE-VALIDATION.md`, beginning with left/right XLR output, playback, reboot, and reconnect tests.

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
