# Hardware validation

## Online updates — spare-card trial, not yet performed

After an approved `.3` and an actual newer release exist, retain the original
card and run this on a spare `.1` or `.2` card. Do not use a local test-signed
bundle or replace the production trust key.

- [ ] Record the Pi/DAC, Music Assistant version, starting release, paired
  identity, volume and mute. Play at a safe level.
- [ ] Upload the approved `.3` in **Updates and recovery**. Install it, check
  that music continues, then explicitly reboot and confirm `.3` is running.
- [ ] In **Sendspin**, check, download and verify the newer published bundle.
  Confirm its release, install it, cancel the pending change, and confirm the
  current release and playback are unchanged.
- [ ] Install again. Reboot only from the explicit control; verify pairing,
  initial gain/mute and audible DAC playback. Use the fixed recovery page
  to roll back, reboot, and repeat those checks.

Record release tags, public asset checksums and observed results here. A
network-isolated browser with simulated boots cannot verify public delivery,
booting from the SD card, or DAC output.

## Web updates and guided pairing — physical checks pending

The new `cpp-cli-web-updates.1` profile has isolated exact-runtime/browser
verification for signed upload, explicit reboot selection, rollback, independent
recovery and encrypted numeric-code pairing. Simulated boot boundaries do not
prove SD-card power-loss recovery or a physical Pi reboot.

- [ ] Flash the new image on a spare card, verify initial disabled state and the
  Updates link. Retain the earlier cards/images for recovery.
- [ ] Record the installed Music Assistant NIGHTLY version; complete the guide
  with audible DAC playback, checking no restart on Show pairing code.
- [ ] Upload a future distinct compatible signed release, install, reboot and
  roll back. Confirm settings, device identity, trust, volume and mute survive.
- [ ] Verify the fixed recovery URL after a failed replaceable settings page.

Arthur's report that NIGHTLY pairing appears to work is useful feedback, not a
complete physical update/rollback or DAC acceptance receipt.

## C++ CLI candidate — spare-card checks pending

**2026-10-13 observation:** Arthur booted the C++ image and reported a running
player, startup readiness and successful mDNS discovery of Music Assistant
2.10.6. The encrypted handshake then fails because the server omits
`psk_category`. Playback, equalization and physical gain/mute checks remain
unverified. See [MA compatibility](MA-COMPATIBILITY.md).

First C++ image: `build/releases/cpp.1/image/`.
Compressed SHA-256: `dd292e719dcdd26d578104de9fffe46b8c5f955767141447282a80c275985568`.
CLI reports `0.3.0-pcp.1+05f99441`; the web build stamp is
`cpp-cli-v0.3.0-pcp.1`. Host evidence is in
[`BUILD-RECORD-11.1.0-CPP.1.md`](BUILD-RECORD-11.1.0-CPP.1.md).
The image has now booted on Arthur's Pi; the server compatibility blocker
prevents completing the physical audio checks.

- [ ] Verify the adjacent `SHA256SUMS` and flash a spare card; retain `.dropdown.4` for rollback.
- [ ] Record Pi/DAC, Music Assistant version and network. Confirm the server supports this encrypted SDK; host interop used strict aiosendspin 10.0.0, and 9.1.1 lacks a required handshake field.
- [ ] Boot with Sendspin disabled; verify Squeezelite enabled/running blocks Start.
- [ ] Configure pCP's IQaudio output/equalizer, including the documented disable/reboot/enable/reboot recovery if needed. Save the actual enumerated PCM identifier.
- [ ] Confirm audible EQ changes on the EQ PCM and deliberate bypass on the physical DAC.
- [ ] Confirm fresh startup is silent at 0%, then set a safe low volume. Verify restart, reboot and recovery preserve acknowledged gain/mute before first audio.
- [ ] Token-pair from the protected web action. Save/reboot retain identity and trust; reset removes trust while retaining identity, and re-pairing succeeds.
- [ ] With an empty server field, verify LAN mDNS discovery, server/network recovery and explicit-stop watchdog suppression.
- [ ] Verify native buffer (10–2000 ms), hardware latency compensation (0–5000 ms, larger delivers earlier), effective delay display and multiroom synchronization.
- [ ] Inspect bounded diagnostics and confirm no token appears in ordinary page loads or logs.

The private state is `sendspin/cpp-state/`; historical Go identity/delay values
are not migrated. Do not mark these physical checks passed from host PCM capture.

## Encrypted candidate — hardware checks pending

`v0.1.1-pcp-encrypted.1` has independent encrypted-protocol and virtual ALSA
evidence. It has not yet been flashed or tested on the physical Pi. On a spare
card, record the image hash, Pi/DAC, Music Assistant version and results for:

- boot, network setup and Squeezelite exclusion;
- encrypted connection shown in Music Assistant with legacy clients disabled;
- token pairing from the pCP page, then playback with **Require pairing** enabled;
- audible playback through the physical DAC and the existing equalizer path;
- unchanged device identity and pairing after Save and reboot;
- reconnect after a network/server interruption, and multiroom synchronization;
- unpair/reset and pairing again without regenerating device identity.

Keep the hardware-proven `.dropdown.4` card and release set for rollback.

Initial Raspberry Pi 4B boot and networking results were recorded on 2026-07-25. Replacement IQaudio DAC Pro/XLR hardware was subsequently validated on 2026-07-28: Sendspin playback and audible ALSA equalization both worked after completing pCP's full equalizer lifecycle. Arthur reported that the result worked better than Squeezelite.

## Latest successful hardware identity

- Image manifest: `piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.4-arm64.manifest.json`
- Compressed-image SHA-256: `16338ee68cea921a8e3af3874b91fc6d74baa8cf8f2de38e8e0962e59892c77e`
- piCorePlayer version: 11.1.0 64-bit
- Sendspin runtime version: `v0.1.1-pcp-equalizer-dropdown.4`
- Raspberry Pi model: Raspberry Pi 4 Model B
- DAC/HAT: IQaudio DAC Pro with IQaudio XLR Board
- Music Assistant version: not recorded
- Network type: Wi-Fi
- Date/tester: 2026-07-28 / Arthur
- Result: playback passed; a substantial EQ change was audible; the physical DAC and virtual equalizer required explicit device selection.

The earlier 2026-07-25 test stopped at audio because the attached HAT was faulty. That obsolete hardware blocker does not apply to the replacement DAC/XLR setup.

## Artwork hotfix candidate

Host-side verification is complete for this separate candidate; none of these hardware boxes are checked yet:

- Candidate manifest: `piCorePlayer11.1.0-sendspin-v0.1.1-pcp-artwork-fix.1-arm64.manifest.json`
- Candidate image SHA-256: `7f501d540404ca2fdee2b663676b1ffc98c62b38a64f614600583f55b19bce33`
- Expected runtime version: `v0.1.1-pcp-artwork-fix.1`
- [ ] Flash checksum matches the candidate `SHA256SUMS`.
- [ ] Startup banner reports `v0.1.1-pcp-artwork-fix.1`.
- [ ] `Received stream/start with no player info` does not appear.
- [ ] Metadata and playback continue well beyond ten distinct artwork/track transitions.
- [ ] No repeated `Burst sample N/8 timed out` sequence appears.
- [ ] No `Burst produced 0 valid samples; filter not updated` loop appears.
- [ ] Pause/resume, Music Assistant restart, network reconnect, and reboot still work.

Record the track-transition count, test duration, Music Assistant version, and relevant log excerpt below before marking this candidate hardware-validated.

## Volume-safety candidate

Host-side verification is complete for `v0.1.1-pcp-volume-safety-fix.1`. This candidate also retains the artwork-role mitigation. Treat the following as a physical-safety test: disconnect the power amplifier/speakers or turn the amplifier down before the first startup, and use a known low-level test track.

- Candidate manifest: `piCorePlayer11.1.0-sendspin-v0.1.1-pcp-volume-safety-fix.1-arm64.manifest.json`
- Candidate compressed-image SHA-256: `f359c7a1f886136d7aaea80e133c93c8387bbce3d9d7090342b344269f1daa39`
- Expected runtime version: `v0.1.1-pcp-volume-safety-fix.1`
- Persistent state: `/etc/sysconfig/tcedir/sendspin/player-state.json`
- [ ] Flash checksum matches the candidate `SHA256SUMS`.
- [ ] Runtime logs/hello report `v0.1.1-pcp-volume-safety-fix.1`.
- [ ] First startup with no state file reports **0%**, never 100%, before playback is allowed.
- [ ] Set Music Assistant to a deliberately low, non-zero value such as 23%; the state file records `"volume": 23` before Music Assistant shows the acknowledged change.
- [ ] An idle Sendspin service restart preserves 23% without even a transient 100% display or output interval.
- [ ] A Sendspin restart during playback stops/reconnects safely and restores 23% before any resumed audio.
- [ ] A full Raspberry Pi reboot restores 23% before playback.
- [ ] A forced player termination followed by a start restores the last acknowledged value.
- [ ] Muted state survives service restart and reboot; unmuting returns at the preserved volume.
- [ ] A missing, malformed, or out-of-range state file resets to 0% rather than 100%.
- [ ] A deliberately induced persistence failure rejects the volume/mute change and logs an error instead of applying an unrecorded state.
- [ ] ALSA/hardware mixer readings taken before and after restart do not jump independently of Music Assistant's software volume.
- [ ] Artwork/metadata and playback remain stable across substantially more than ten track transitions.

The first startup after upgrading from an older image intentionally starts at 0%, because the old player never persisted a trustworthy volume. Set the desired level once in Music Assistant; subsequent acknowledged changes are retained. Record Music Assistant's displayed volume, the JSON state file, the relevant player log, and—where possible—a measured output level for every restart/reboot case.

## Equalizer dropdown.4 hardware result

The `.dropdown.4` image passed the decisive real-hardware boundary on 2026-07-28. pCP's native equalizer enablement downloaded the required extension; permanent bundling of `alsaequal.tcz` or CAPS is therefore neither required nor desirable.

The successful recovery/setup sequence was:

1. disable pCP's ALSA equalizer;
2. reboot;
3. enable the ALSA equalizer and let pCP download its native extension;
4. reboot;
5. configure the correct underlying IQaudio DAC and select the exact enumerated equalizer in Sendspin;
6. reboot again.

Confirmed on the Raspberry Pi 4B with IQaudio DAC Pro/XLR Board:

- [x] The generated image boots and the pCP web UI is reachable.
- [x] Sendspin playback through the selected virtual equalizer initializes and plays.
- [x] A substantial EQ change is audible while playback continues.
- [x] The physical DAC endpoint and the virtual equalizer are distinct choices; using the physical endpoint is an explicit EQ bypass.
- [ ] Music Assistant version and exact enumerated equalizer identifier were not recorded and should be captured during the `.dropdown.5` run.
- [ ] The complete volume/mute, long-duration artwork, synchronization, and reconnect matrix remains to be recorded.

## Equalizer dropdown.5 readiness candidate

`.dropdown.5` retains the hardware-proven player and pCP-managed package lifecycle. Its appliance overlay adds fail-closed readiness gating, managed-hint cleanup, actionable setup errors, and the proven recovery sequence on the Sendspin page. Host/reproducibility evidence belongs in `BUILD-RECORD-11.1.0-EQUALIZER-DROPDOWN.5.md`; the following checks require the spare-card Raspberry Pi run:

- Candidate image: `build/releases/equalizer-dropdown.5/image/piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-arm64.img.xz`
- Compressed image SHA-256: `c2663ff53362acc1dbf702202c8e5eb09f70952f302e100356d69633176bfb8c`
- Candidate manifest: `piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-arm64.manifest.json`
- Expected runtime version: `v0.1.1-pcp-equalizer-dropdown.5`
- [ ] Verify the candidate with its adjacent `SHA256SUMS` before flashing.
- [ ] Flash a spare card and retain the known-good `.dropdown.4` card untouched.
- [ ] Confirm Music Assistant's device details/protocol `software_version` reports `v0.1.1-pcp-equalizer-dropdown.5`; this player CLI does not expose a `--version` flag.
- [ ] With pCP `ALSAeq=no`, confirm the Sendspin page does not advertise a stale equalizer entry and physical playback devices remain available.
- [ ] Follow the complete disable/reboot/enable/reboot/device-selection/reboot sequence above.
- [ ] Confirm pCP—not Sendspin—downloads and owns the equalizer extensions.
- [ ] Record the exact friendly equalizer label and machine identifier shown by Sendspin; do not assume the identifier is `equal`.
- [ ] Save that enumerated entry and confirm it remains selected after page reload and reboot.
- [ ] Confirm equalizer playback initializes without `output not initialized` or a missing-plugin error.
- [ ] Make a large controlled EQ adjustment and confirm the audible result changes without restarting playback.
- [ ] Select the physical IQaudio endpoint and confirm that it plays but bypasses EQ; then restore the equalizer endpoint.
- [ ] Disable the pCP equalizer and reboot again; confirm only Sendspin's managed hint disappears and unrelated ALSA configuration remains functional.
- [ ] Re-enable and complete the lifecycle once more; confirm the equalizer entry returns exactly once.
- [ ] Confirm volume/mute restoration, reconnect, synchronization, and longer artwork/metadata behavior remain stable.

## Post-.5 diagnostics.1 successor

`.dropdown.5-diagnostics.1` is published locally as a structurally verified hardware-test candidate under `build/releases/equalizer-dropdown.5-diagnostics.1/image/`, with compressed SHA-256 `9ab1b3ab4c554bee7d4b652da6bacb29fdb7803540d1aae66bc7772721a2fcaa`. It changes only the appliance/web extension and retains the exact `.dropdown.5` player archive, so Music Assistant is expected to continue reporting `v0.1.1-pcp-equalizer-dropdown.5`. Flash it only to a spare card and complete these checks:

- [ ] The image artifact and manifest names include `dropdown.5-diagnostics.1`, while the embedded player hash remains the recorded `.dropdown.5` hash.
- [ ] **Diagnostics → Logs** contains exactly one **Sendspin player** option while `/var/log/sendspin-player.log` is readable.
- [ ] Selecting **Sendspin player** shows recent player output and a truncation notice when the active log exceeds 65,536 bytes.
- [ ] Log text containing `<`, `>`, or `&` remains literal text and cannot break out of the diagnostics text area.
- [ ] Common basic-auth, token, password, API-key, secret, and bearer credentials are not present in rendered output.
- [ ] The Sendspin selection does not offer pCP's Pastebin upload action.
- [ ] A forged log selection such as `../../etc/passwd` displays no file contents.
- [ ] A missing or unreadable player log is handled without a CGI error.
- [ ] Existing pCP diagnostics logs, navigation, and Pastebin behavior for stock logs remain functional.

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
