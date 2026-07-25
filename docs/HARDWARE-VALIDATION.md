# Hardware validation

Initial Raspberry Pi 4B boot and networking results were recorded on 2026-07-25. Audio validation is blocked by a faulty HAT.

## Test identity

- Image build manifest: `piCorePlayer11.1.0-sendspin-v0.1.1-arm64.manifest.json` (original build)
- Output SHA-256: `c934674ffb0777cad28bfafbb32f7ad36b035b746aecc68d321d4849f513279d`
- piCorePlayer version: 11.1.0 64-bit
- Sendspin version: v0.1.1
- Raspberry Pi model: Raspberry Pi 4 Model B
- DAC/HAT/USB device: attached HAT appears faulty; exact audio validation pending replacement
- Music Assistant version:
- Network type: Wifi
- Date/tester: 2026-07-25 / Arthur

## Installation and rollback

- [ ] Official pCP image retained for rollback.
- [ ] Generated image hash matches `SHA256SUMS`.
- [x] Image flashes and boots.
- [x] pCP web UI is reachable over Wifi.
- [ ] Existing pCP audio-card configuration works.
- [ ] pCP detects and configures the replacement HAT on Raspberry Pi 4B.

## Web configuration

- [ ] Sendspin tab appears in navigation. The original artifact loaded `sendspin.cgi`, but its duplicate `pcp-functions` payload lost Tiny Core's parallel TCZ-link race; direct `/cgi-bin/sendspin.cgi` access worked. Source fixed; corrected image needs hardware confirmation.
- [x] Sendspin settings page renders through its direct CGI URL without a shell/CGI error.
- [ ] Existing pCP navigation and pages still work.
- [ ] Invalid numeric, enum, and multiline inputs are rejected.
- [ ] Saving preserves the generated `client_id`.
- [ ] Enable/disable survives reboot.
- [ ] Start, stop, restart, status, log, and audio-device listing work.
- [ ] Squeezelite conflict is clearly reported and does not start both daemons.

## Audio and protocol

- [ ] Default ALSA output selects the pCP-configured device.
- [ ] Explicit audio-device selection works.
- [ ] The IQaudio XLR Board's balanced left/right outputs are clean, correctly mapped, and free of obvious hum or channel inversion.
- [ ] mDNS discovers Music Assistant.
- [ ] Manual server address works.
- [ ] PCM playback works.
- [ ] FLAC playback works.
- [ ] Opus playback works if supported by the server.
- [ ] Volume control behaves as expected.
- [ ] Track changes do not leak or wedge the audio device.
- [ ] Pause/resume after 10 minutes works.
- [ ] Reconnect after Music Assistant restart works.
- [ ] Reconnect after network loss works.

## Synchronization and stability

- [ ] Sync with one known-good Sendspin player is audibly acceptable.
- [ ] Static delay adjustment moves alignment in the expected direction.
- [ ] Four-hour continuous playback has no crash or persistent underflow.
- [ ] Overnight idle followed by playback recovers.
- [ ] CPU and memory usage recorded during PCM/FLAC/Opus playback.
- [ ] Device temperature remains acceptable.

## Reboot and update behavior

- [ ] Player identity is stable over five reboots.
- [ ] Disabled Sendspin stays stopped after reboot.
- [ ] Enabled Sendspin starts after pCP audio/network setup.
- [ ] pCP backup/restore behavior for Sendspin state is understood and documented.
- [ ] A stock pCP in-situ update is either blocked/documented or tested with a recovery path.

## Notes and evidence

The XLR Board is the DAC Pro's balanced-output daughter board, not a separate ALSA device. Select and validate the IQaudio DAC Pro in pCP/ALSA, then test the physical XLR outputs separately.

Record commands, logs, timing measurements, failures, and fixes here. Do not mark a box from assumption or QEMU-only evidence.

### 2026-07-25 initial boot

- The generated image booted on a Raspberry Pi 4B.
- Wifi connected and the pCP web interface was reachable.
- Both Sendspin extensions appeared to load and the settings CGI worked by direct URL.
- The Sendspin navigation tab was absent. Inspection of pCP 11.1.0's exact Tiny Core 16 `tce-bootload` showed that extension payloads are linked concurrently, making duplicate-path replacement of stock `pcp-functions` nondeterministic. The corrected extension stages the patched file at a unique path and activates it from `tce.installed` after payload linking.
- Pressing **Start** while the page's **Enable Sendspin after boot** checkbox remained unsaved correctly returned `Sendspin is disabled in the web interface`; enablement requires checking the box and pressing **Save** first.
- Audio testing stopped because the attached HAT appears faulty; this is not currently attributed to the image.
