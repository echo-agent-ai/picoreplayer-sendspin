# C++ player migration: capability findings

## Status

**2026-12-13:** [Web update 2](BUILD-RECORD-11.1.0-WEB-UPDATES.2.md)
builds the stable v1.0.1 CLI and v0.10.0 SDK. The findings below describe the
original October snapshot. The player still requires an encrypted rc1-capable server.
In v1.0.1, the P1 persistence check also covers the new local `player-vol` and
`player-mute` controls. They must save the proposed pair before applying it or
reporting success. Test with `test_local_gain_requires_persistence_before_application`
in the isolated ARM64 runtime.

**2026-10-13:** actual Pi logs confirm this image discovers Music Assistant
2.10.6 but cannot complete its encrypted handshake. That server uses aiosendspin
9.1.1; the host acceptance run used 10.0.0. Upstream MA development releases
contain the newer protocol. See [the compatibility investigation](MA-COMPATIBILITY.md)
before choosing a server version.

2026-10-08: the first C++ image is built and host-verified under
`build/releases/cpp.1/image/`. Approved P1–P4 patches and the native timing
decision are in use. The assembled encrypted/first-PCM workflow and independent
image integrity inspection passed; physical Pi/DAC validation remains pending.
See [the build record](BUILD-RECORD-11.1.0-CPP.1.md) for artifacts and receipts.
Historical Go artifacts, pins and the rollback set remain intact.

This is the capability/evidence record for
`superpowers/plans/2026-10-08-cpp-cli-image.md`, not a hardware-validation receipt.

### Arthur's approvals, 2026-10-08

- Approved the exact unreleased CLI/SDK pins and P1–P4 below. SDK changes are
  restricted to non-cryptographic volume acceptance and management APIs;
  encryption and handshake behavior remain upstream unchanged.
- Chose native C++ timing controls after reviewing the different range and
  direction: output buffer 10–2000 ms and hardware-latency compensation 0–5000 ms,
  with truthful labels and reliable effective-delay persistence. This includes
  the necessary small CLI management adjustment; no synchronization-algorithm
  change or Go-value migration is requested.
- Authorized downloads needed to proceed, including build-local dependencies
  and image runtime packages. Use ignored `build/` and existing compilers or
  isolated containers; ask for help if installation/access remains insufficient.
- Other restrictions remain: sequential work, focused tests, no full suites,
  commits, publication, flashing or live deployment.

## Inspected upstream identities

| Input | Immutable revision | Source archive SHA-256 |
|---|---|---|
| CLI latest release, v0.3.0 (2026-09-19) | `bc0551c6f0c29ee1a773c4ea730bb20b71992a8a` | `6610400042f4542f635f20e1144f46a04fe2b16282410f580527714aa9b346bb` |
| CLI encryption-capable candidate, unreleased (2026-10-07) | `05f99441f6a1255a1becf3cf4ab65eead11d63d8` | `01cf229e274c37801c8f123efdd23c5085897d8d27fa4646f7dd936cb4d1f41a` |
| SDK selected by that candidate's CMake | `1d9ef34a97e5422ce634b162910e60001d213ced` | `7eb2812b14dd0514feff02140da5d9fd79d2449dd514781dd9e20a2e5136adcf` |

Archives are from `https://codeload.github.com/Sendspin/REPOSITORY/tar.gz/COMMIT`,
cached in `build/cache/`, and extracted without modifications under
`build/cpp-player/upstream/`. URLs, sizes and hashes are recorded in
`build/cpp-player/evidence/upstream-inputs.json`. These are locally calculated
source hashes, not upstream-signed checksums. Both projects use Apache-2.0.

The release CLI selects SDK `v0.8.0`, resolved to
`9331ace6428979982c934384702d289958ca125e`; its CLI lacks the candidate's pairing
controls. The unreleased candidate is the proposed starting point, subject to
approval of the gaps below. Its project version still says `0.3.0`: provenance
must identify the commit and appliance patch version rather than imply an
unmodified release build.

## Initial findings and approved feature mapping

Source references below are relative to the exact candidate CLI or SDK above.
They describe the initial inspection. Every P1–P4 gap below was subsequently
approved and implemented; current evidence is recorded after this historical
analysis and in the implementation plan/build record.

| Required feature | Mapping / disposition |
|---|---|
| Native settings, setup checklist, protected POSTs | Appliance adapter: retain existing pCP CGI boundaries and escaping; switch persisted configuration to CLI `key = value` syntax. |
| Name/server/device | Upstream `name`, `server`, `output`; empty appliance device becomes `default`. Empty server should select `mdns:` discovery explicitly. Preserve exact ALSA names. |
| Device dropdown | Appliance adapter for `-l` output. `alsa_sink.cpp:249-292` emits two-space device names, six-space descriptions and capabilities. Parsing a real output fixture remains required. Listing exits before state initialization (`main.cpp:613-616`). |
| Equalizer | Retain pCP installation/readiness/helper ownership and explicit selected PCM. ALSA opens the named device (`alsa_sink.cpp:294-358`); a failed open does not choose another DAC. Physical equalization still needs Pi/DAC validation. |
| Codec preference and hard format caps | **Needs approval P2.** `supported_formats.cpp:259-283` only reorders preferred formats; `main.cpp:786-805` advertises the remaining formats too. There are no maximum-rate/depth config options in `cli.cpp:85-114`. |
| Buffer and signed delay controls | **Material decision D2.** Existing and C++ meanings/ranges differ; see below. |
| Safe initial/restored gain and mute | **Needs approval P1.** Saved valid values are restored before `client.start()`, and ALSA configures at the target gain, but absent/invalid volume defaults to 100 and persistence failures do not reject changes. |
| Boot/service/Squeezelite/process cleanup | Appliance adapter: retain existing service, late startup hook, account and identity-checked shutdown. C++ runs in the foreground with explicit config/state/socket paths. |
| Watchdog | Appliance adapter: retain existing policy through the same service interface; no demonstrated reason to change its timers. |
| Persistent identity/pairing | Upstream SDK persistence through CLI `--state-dir`; private `cpp-state/state` holds identity, pairing records and playback state. No generated state belongs in an image. |
| Require/allow unpaired | Upstream `allow-unpaired = false/true`, default false; appliance can atomically save it and preserve the existing running/stopped service state. |
| Token while running | Upstream `pair-token --control-socket PATH`. Pass explicit `--logfile` so startup does not print the token (`main.cpp:869-881`). Ordinary status must omit the dynamic pairing-code row; INFO pairing-code logging also needs suppression/redaction at the appliance boundary. |
| Token/status/reset while stopped; identity-preserving local reset | **Needs approval P3.** CLI controls all call an existing player socket (`main.cpp:619-628`); control table has no local reset (`control_common.cpp:186-220`). SDK exposes server-initiated unpair, but its public client API has no local reset-all operation. Do not edit credential blobs from shell. |
| Diagnostics | Appliance adapter: canonical bounded log, version/status/precheck/reachability/watchdog rows, redacted/escaped viewer and stock Pastebin exclusion. |
| Isolated configuration validation | **Proposed approval P4.** `-l` bypasses config. A normal startup creates a network listener; no CLI listen-address option exists in the inspected option table. A parser-only check avoids creating state, opening audio or binding a temporary listener on the Pi. |
| Image/provenance/rebuild closure | Existing no-root builder, distinct C++ profile/output. Final binary hashes, complete native dependency pins and production toolchain are not frozen yet. |

## P1: safe volume needs player-level support

The retained contract is: fresh, malformed or out-of-range state starts at 0%;
valid volume (including 23%) and mute restore before output; persistence precedes
acknowledgement/application; failed persistence must not apply an unrecorded
gain; a burst ending in mute must retain that final state.

Exact upstream gaps:

- `audio_sink.h:51`: `DEFAULT_SINK_VOLUME = 100`.
- `state_store.cpp:165-184` returns no value for invalid volume/mute;
  `main.cpp:845-858` substitutes the default volume and false mute.
- `player_listener.cpp:100-131` applies the sink change, then persists it,
  discarding the persistence result.
- SDK `src/player_role.cpp:498-509` updates/publishes role volume/mute before
  calling that listener. A CLI-only write-before-sink change would still leave
  premature protocol acknowledgement.
- Valid restoration itself is usefully supported: CLI `main.cpp:845-860` and
  `alsa_sink.cpp:481-485` put the restored gain in place before output.

Smallest proposed patch boundary: CLI safe fallback/restoration and transactional
volume+mute persistence; a non-cryptographic SDK acceptance hook before updating
or publishing player volume/mute. Keep the previous accepted state on failure.
Focused regression: initial/corrupt state silence, saved 23%/mute at first PCM,
failed write leaves both output and advertised state unchanged, burst ends muted.
No group `vol`/`mute` startup workaround.

## P2: preserve hard caps and codec preference

Propose CLI config options for maximum sample rate, maximum bit depth and codec
preference, applied to the probed advertised format list. Zero maxima retain
automatic probing; nonzero maxima filter, rather than merely reorder. Reject an
empty supported list. Keep upstream stream/encryption handling unchanged.

Focused regression: a 48 kHz / 16-bit cap never advertises a higher entry;
selected codec leads the remaining list; invalid/empty intersections fail.

## P3: offline management and pairing reset

SDK `include/sendspin/client.h:533-561` says identity/token are unavailable before
`start()`. `src/client.cpp:360-380` initializes identity/records during startup,
which also starts role/protocol threads and arms the WebSocket listener.

Propose a narrow local management interface using the SDK's own identity and
record-store routines: read-only status without generating identity, explicit
token initialization/retrieval without playback/network startup, and durable
reset of trust records while retaining device identity. If SDK API exposure is
needed, restrict it to lifecycle/persistence administration. Do not implement
cryptography, re-encode keys in shell, or change handshake/transport/pairing-wire
behavior.

Focused regression: stopped actions leave playback/enablement stopped, status
does not create state, reset retains client ID and rejects old trust after
restart, explicit token output is absent from normal status/logs.

## P4: configuration validation

Propose a CLI `--check-config` path through the real parser that exits before
state, device, hooks, sockets and networking initialization. The option table
must still validate every appliance value; it must not behave like `-l`.
Focused regression: valid config accepted, invalid values rejected, sentinel
identity/volume files byte-identical and no listener/child left behind.

## D2: buffer/delay decision

The live appliance accepts buffer 20–5000 ms and signed delay -10000–10000 ms
(`overlay/runtime/usr/local/bin/pcp-sendspin-config:168-169`). C++ accepts buffer
10–2000 ms (`src/cli.h:51-56`) as an ALSA output-ring request, not Go's startup
audio accumulation (`sendspin-go/pkg/sendspin/scheduler.go:44-81`).

The current encrypted Go scheduler actually clamps the accepted delay to
0–5000 ms and **adds** it to the scheduled time (`scheduler.go:54-63,85-86`).
C++ hardware latency is 0–5000 ms and is **subtracted** from the scheduled time
(SDK `src/sync_task.cpp:623-627`). Persisted delay overrides the config default
(`main.cpp:810-814`); the local `delay` command sets the effective value.

These controls cannot be silently renamed or mapped numerically. Arthur must
choose between retaining startup-buffer/signed-offset controls with a separately
approved implementation, or explicitly adopting C++ output-buffer/hardware-delay
semantics and ranges in the web UI. Either choice must reject unsupported values
and display the effective delay without editing the SDK's opaque delay blob.

## Packaging / toolchain findings

- Official base archive SHA-256 rechecked successfully:
  `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9`.
  Only a decompressed copy's partition was extracted to
  `build/cpp-player/stock-inspection/partition.ext4`.
- Stock optional-extension inventory is in
  `build/cpp-player/stock-inspection/stock-optional.txt`. It contains ALSA and its
  kernel modules, but no Avahi/D-Bus extension. Extracted `libasound.tcz` depends
  on `alsa-modules-KERNEL.tcz`.
- Candidate CMake requires C++20 and detects ALSA and `dns_sd` independently;
  `ON` does not guarantee either backend is present. Both need explicit build
  result checks. CLI source/capture code references SDK source types even without
  an input, so disabling that compiled role requires further compatibility work;
  no runtime capture is needed.
- SDK `cmake/host.cmake` fetches ArduinoJson v7.4.1, micro-flac v0.1.1,
  micro-opus v0.3.5, IXWebSocket v12.0.1 and noise-c v0.1.13. Codec submodules
  include Opus and micro-ogg-demuxer. Resolve every tag/submodule to commit and
  archive hash before building; no unpinned CMake fetch is authorized.
- Upstream host crypto uses its static noise-c reference backend. No new crypto
  library or custom Go crypto port is proposed.
- pCP's repository at `https://repo.picoreplayer.org/repo/15.x/aarch64/tcz/`
  offers `avahi.tcz`, whose declared dependencies are `libavahi.tcz`,
  `nss-mdns.tcz`, `libdaemon.tcz`. `libavahi.tcz` includes `libdns_sd.so.1` and
  depends on `dbus.tcz`, `gcc_libs.tcz`, `glib2.tcz`. `dbus.tcz` declares
  `expat2.tcz`, `libSM.tcz`, `libX11.tcz`. Its complete transitive closure, hashes,
  actual ELF dependencies and installation hooks still need inspection.
  The packages expose `/usr/local/etc/init.d/dbus` and
  `/usr/local/etc/init.d/avahi`; functioning DNS-SD needs those services, not just
  a shared library. Nothing has been installed or started.
- Host is ARM64, with GCC 13.3.0 and CMake 3.28.3. ALSA and DNS-SD development
  headers/link libraries are absent. Cached container
  `golang@sha256:ea341baa9bd5ba6784f6d7161ace70544349a6242d54d34a0fbfd2c4d51c9d58`
  has GCC 12.2.0, make and pkg-config, but neither headers nor CMake. It was
  inspected with `--network none --pull never`; no packages were installed.
  A build-local, hash-pinned sysroot/toolchain input needs approval before use.
- A prior exact-pCP libc extraction exports symbols through GLIBC_2.39. This is
  preliminary orientation only: actual candidate ELF/GLIBCXX/plugin checks and
  execution against freshly verified stock libraries remain required.

## Initial feasibility receipts

Initial dirty/untracked file hashes and tracked diff are preserved in
`build/cpp-player/evidence/initial-state.json` and `initial-tracked.diff`.
The prior encrypted-player ledger records all implementation leases released.
The task remains sequential, in the live checkout; no workers were dispatched.

No application tests or full suites were run during the initial investigation.
No upstream source, production helper, profile or rollback artifact was changed
at that checkpoint. With the approvals above, next is the pinned dependency
closure, focused builder RED→GREEN and early isolated ARM64 smoke.

## Current appliance interfaces

- `/usr/local/bin/sendspin-cli`, foreground under `tc:staff`, supervised by the
  existing service/watchdog. Squeezelite must be disabled and stopped first.
- `/etc/sysconfig/tcedir/sendspin/sendspin-cli.conf`: atomically managed native
  configuration. `--check-config` validates without state/audio/network effects.
- `cpp-state/state`: private CLI-managed identity, trust and playback state;
  parent mode 0700, file mode 0600. `/var/run/pcp-sendspin/control.sock` is volatile
  and same-account only. Historical `player.yaml`, `player-state/` and `security/`
  are never migrated or rewritten.
- Empty server selects `mdns:`; empty device selects ALSA `default`. The parsed
  `-l` catalog preserves raw identifiers and rejects unexpected section rows.
  pCP remains responsible for EQ installation/configuration and backing DAC.
- **ALSA output buffer**: 10–2000 ms. **Hardware latency compensation**: 0–5000 ms;
  larger values deliver earlier. Saved delay wins on restart; local status shows
  the current effective delay. Rate/depth maxima filter the actual advertised
  list, and preferred codec reorders only surviving formats.
- **Pairing token** is an explicit CSRF-protected POST. It works while stopped
  without enabling playback; while running it uses the private control socket.
  Enter it in a compatible Sendspin server. Default policy requires pairing.
- **Show pairing code** displays the running player's temporary six-digit code
  for Music Assistant's numeric pairing prompt. Start pairing in Music Assistant,
  then click the button under **Sendspin Pairing**. The protected POST reads the
  private control socket without restarting the player; its response is not
  cached. An inactive request or stopped player gets an explanatory message.
  It is packaged in the [pairing-code image rebuild](BUILD-RECORD-11.1.0-CPP.1-PAIRING-CODE.md).
  The original CPP.1 image predates this addition.
- **Reset pairings** clears paired-server trust, retaining device identity and
  the pairing token. Policy/reset temporarily stop a running service and restore
  it afterward; a stopped service stays stopped. Status and ordinary GET never
  reveal tokens or create player identity.

## Resolved build/runtime requirements

The actual pCP 11.1.0 rootfs is Tiny Core 16.1, so use the pinned pCP
`16.x/aarch64` repository closure rather than the initially inspected 15.x list.
`cpp_inputs.json` records 18 runtime packages, including stock OpenSSL/CA packages
that are verified and reused. Stock ALSA is separately pinned. `libevent.tcz`
and `libelf.tcz` cover ELF imports omitted from package dependency metadata.
There are no unresolved imports in `final-runtime-elf-closure.json`.

The existing GCC 12.2 ARM64 container, CMake 3.31.10, every FetchContent source,
codec submodule and native header package are hash-pinned. Production builds
disable upstream tests and desktop audio backends, fail if ALSA/DNS-SD is absent,
and use disconnected CMake. C++ runtime/codecs/noise-c are static; the player
requires stock-compatible GLIBC through 2.36, ALSA and DNS-SD.

The appliance starts D-Bus then Avahi under umask 022, retaining 077 for private
player state. Avahi's pinned package defaults to only 15 file descriptors, which
aborts daemonized dual-stack startup; the service narrowly raises that value to
64. Runtime checks use the exact pCP loader/libc/ALSA and TCZ libraries.

The strict reference server is unmodified **aiosendspin 10.0.0**. The previous
9.1.1 fixture lacks the required Noise `psk_category` field and cannot handshake
with this SDK. No protocol compatibility shim is supplied. Actual Music Assistant
version compatibility remains part of the separately authorized Pi/server check.
