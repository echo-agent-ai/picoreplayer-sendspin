# Hardware validation

No real-device results have been recorded yet.

## Test identity

- Image build manifest:
- Output SHA-256:
- piCorePlayer version:
- Sendspin version:
- Raspberry Pi model: Raspberry Pi 5 (target; result pending)
- DAC/HAT/USB device: IQaudio DAC Pro with IQaudio XLR Board (target; result pending)
- Music Assistant version:
- Network type:
- Date/tester:

## Installation and rollback

- [ ] Official pCP image retained for rollback.
- [ ] Generated image hash matches `SHA256SUMS`.
- [ ] Image flashes and boots without filesystem repair.
- [ ] pCP web UI is reachable.
- [ ] Existing pCP audio-card configuration works.
- [ ] pCP detects and configures the HAT as IQaudio DAC Pro on Raspberry Pi 5.

## Web configuration

- [ ] Sendspin tab renders without shell/CGI errors.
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
