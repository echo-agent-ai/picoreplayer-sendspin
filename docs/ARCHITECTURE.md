# Architecture

Current source profile: `pcp-11.1.0-sendspin-cpp-cli-web-updates.2` (2026-12-13).
Earlier C++ and Go artifacts retain their own build records and source bundles.

## Compatibility tuple

| Component | Version | Architecture | Pinned SHA-256 |
|---|---:|---|---|
| piCorePlayer image | 11.1.0 | 64-bit ARM (`aarch64`) | `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9` |
| Sendspin C++ CLI | v1.0.1-pcp.1 | Linux ARM64 | See `pcp_sendspin/build.py` and `BUILD-RECORD-11.1.0-WEB-UPDATES.2.md` |

The tuple is deliberate. A newer file must never be accepted merely because its URL still resolves.
CLI `ee76f35f851a468e9eae01f22354a38a98d85129` and SDK
`a10289a838a0c3e777efdd73b8ad19506b8f2bc9` correspond to v1.0.1 and v0.10.0. The P1–P4
patches add appliance safety/management; encryption and handshake code stays
upstream. All transitive inputs are in `pcp_sendspin/cpp_inputs.json`.

## Why the release image is the source of truth

The inspected piCorePlayer GitHub organization publishes kernels, firmware, Tiny Core base scripts, LMS/Jivelite components, and related projects. It does not expose an obvious complete recipe for the current main pCP extension, Squeezelite extension, web extension, and final release image. The builder therefore treats the checksum-pinned official image as input and verifies every path it patches.

## Existing piCorePlayer load graph

The 11.1.0 persistent ext partition contains:

```text
tce/onboot.lst
tce/mydata.tgz
tce/optional/*.tcz
tce/optional/*.tcz.dep
```

`onboot.lst` initially loads:

```text
pcp.tcz
pcp-11.1.0-www.tcz
```

`pcp.tcz.dep` recursively includes `pcp-squeezelite.tcz`. Squeezelite is therefore a Tiny Core extension dependency rather than a package installed by a visible command.

The restored `mydata.tgz` contains `/opt/bootlocal.sh`, which invokes `/usr/local/etc/init.d/pcp_startup.sh`. That startup script configures audio and networking, starts pCP services, runs the three user-command slots, then finishes the boot.

## Added load graph

The image builder appends two extensions after the stock web extension:

```text
pcp-sendspin.tcz
pcp-sendspin-www.tcz
```

### `pcp-sendspin.tcz`

Contains immutable runtime files:

```text
/usr/local/bin/sendspin-cli
/usr/local/bin/pcp-sendspin-config
/usr/local/bin/pcp-sendspin-run
/usr/local/bin/pcp-sendspin-watchdog
/usr/local/bin/pcp-sendspin-alsa-hint
/usr/local/etc/init.d/sendspin
/usr/local/share/pcp-sendspin/devices.awk
```

Its `.dep` file explicitly declares:

```text
libasound.tcz
avahi.tcz
libevent.tcz
libelf.tcz
```

The player dynamically links libc, libm, libasound and libdns_sd, with C++ runtime,
codecs and upstream noise-c linked statically. Required GLIBC versions are covered
by stock pCP. The pinned pCP `16.x/aarch64` dependency closure includes Avahi,
D-Bus and their libraries; stock ALSA/OpenSSL/CA certificates are hash-verified
and reused. Shared services start under umask 022; player state stays private.
The service raises only Avahi's packaged `rlimit-nofile=15` to 64 because 15
aborts daemonized IPv4/IPv6 startup. pCP still owns equalizer modules/configuration.

### `pcp-sendspin-www.tcz`

Contains the replaceable Sendspin settings CGI and its pairing assets. Shared
pCP files are carried by the fixed bootstrap instead:

```text
/var/www/cgi-bin/sendspin.cgi
```

### `pcp-sendspin-bootstrap.gz`

The stock `tce-setup` extracts this fixed newc CPIO archive and runs its hook
before parallel TCZ mounting/linking. It installs:

```text
/usr/local/bin/pcp-sendspin-update
/usr/local/share/pcp-sendspin-updater/            # controller, trust tuple, public key
/var/www/cgi-bin/sendspin-update.cgi             # standalone fixed recovery URL
/usr/local/tce.installed/pcp-sendspin-bootstrap   # early generation selector
/usr/local/bin/pcp-sendspin-log-view              # fixed-path bounded/redacted renderer
/usr/local/share/pcp-sendspin/pcp-functions      # exact upstream file plus navigation patch
/usr/local/share/pcp-sendspin/diag_logs.cgi       # exact upstream file plus Sendspin-log patch
/usr/local/tce.installed/pcp-sendspin-www          # deterministic post-link installer
```

The builder derives navigation and diagnostics from the exact stock web extension
using narrow fail-closed patches. Neither replaceable extension owns those paths.
After parallel TCZ linking, the fixed `pcp-sendspin-www` hook installs the patched
shared files. Keeping them fixed protects HTTP startup, which itself sources
`pcp-functions`.

The selector validates one complete runtime/web generation before mounting. Both
`optional/pcp-sendspin*.tcz` links (and their legacy MD5 metadata) resolve through
`sendspin/updates/boot-selected`. Install/rollback atomically writes a separate
selected/previous record for the next boot. Factory, running, selected and previous
generations are retained. Payload directories are traversable and TCZs readable by
`tc`, because the stock loader checks access before its privileged mount call;
staging and verification/selection metadata remain private. OpenSSL is explicitly
onboot for recovery even when the replaceable runtime cannot load.

See [Web updates](WEB-UPDATES.md) for framing, compatibility and key custody.

## Mutable state

All mutable state is outside the read-only extensions:

```text
/etc/sysconfig/tcedir/sendspin/sendspin-cli.conf
/etc/sysconfig/tcedir/sendspin/cpp-state/state
/etc/sysconfig/tcedir/sendspin/enabled
/var/run/pcp-sendspin/control.sock
```

`/etc/sysconfig/tcedir` points to pCP's persistent `tce` partition. CLI-owned
`cpp-state/` is mode 0700 and its state file is 0600, owned by `tc:staff`; it holds
identity, trust, gain/mute and other playback state. The control directory is
private and volatile. Saves never edit opaque player state or legacy Go files.

The initial image ships Sendspin **disabled**. This prevents the new daemon from claiming an ALSA device on first boot before the user has selected a sound card and disabled Squeezelite.

## Runtime lifecycle

The builder patches the exact 11.1.0 `pcp_startup.sh` restored from `mydata.tgz` and inserts a marked block after pCP user commands. The block runs only when the persistent enable marker exists and reports a failed service start without aborting the rest of pCP boot:

```text
pcp startup -> network/audio configuration -> user commands
            -> /usr/local/etc/init.d/sendspin boot
```

The service:

1. exits successfully when Sendspin is disabled;
2. refuses to start if `SQUEEZELITE="yes"` in pCP's trusted configuration or the Squeezelite PID file still points to a live process;
3. checks the persistent C++ configuration, player binary and equalizer readiness, then starts D-Bus/Avahi;
4. launches as the unprivileged `tc:staff` account through BusyBox `start-stop-daemon` with a PID file;
5. verifies both PID liveness and `/proc/<pid>/exe` before reporting or stopping the process, then applies bounded TERM/KILL shutdown;
6. writes daemon output to `/var/log/sendspin-player.log` and rotates it to `.1` before a start when it exceeds 1 MiB;
7. supports `start`, `stop`, `restart`, `status`, `boot`, and `precheck`.

The boot hook launches a watchdog (`pcp-sendspin-watchdog`) after a successful boot start. The watchdog runs as root, re-checks every 15 seconds, and restarts the player through the service script when it dies while the enable marker exists. An explicit stop writes `/var/run/sendspin-player.stopped` and suppresses restarts until the next start or reboot. Consecutive failed restarts back off exponentially (30 s doubling) and give up after five failures, recording `/var/run/sendspin-watchdog.gave-up` so `status` can say so; a recovered player or reboot clears the marker. The watchdog never starts the player while Squeezelite is enabled or running, and it exits as soon as the enable marker is gone. It also records every restart event in a fixed-key `/var/run/sendspin-watchdog.state` file (attempt count, consecutive failures, timestamp, outcome), which the web status panel displays.

The web page renders a read-only status panel next to the service controls: service state, persistent enable state, startup readiness from `precheck`, the build-stamped player version from `/usr/local/share/pcp-sendspin/version`, the last watchdog event, server reachability, player name, and server. Reachability is a bounded read-only `nc -z` probe (2 s timeout) against a strictly parsed `host:port`; empty, unparseable, or un-checkable server values are reported as not checked rather than guessed. Every reflected value is HTML-escaped, and the panel performs no state-changing actions.

The web page can save settings and control the service. Enabling Sendspin does not silently rewrite pCP's Squeezelite setting; the page explains the conflict and links the user to the existing pCP setting. While Sendspin is not yet enabled, configured, and running, the page renders a stateless Getting Started checklist derived from live system state: a Squeezelite conflict links out to the stock Squeezelite page, and the enable, device-choice, and start steps reuse the existing token-protected Save/Start POSTs with all current values carried as hidden fields. The checklist disappears entirely once every step passes. Supporting it, the service's `precheck` action prints every applicable failure reason (not just the first), and the watchdog logs only the first line.

## Web security model

piCorePlayer uses BusyBox shell CGI. The Sendspin page does **not** use pCP's `pcp_httpd_query_string`, because that helper decodes input and passes it through `eval`.

Instead, the page:

- accepts state-changing actions only as bounded form-encoded POST bodies;
- requires a boot-scoped, random 192-bit request token that cross-origin pages cannot read;
- splits known form keys without `eval`;
- URL-decodes values with BusyBox `httpd -d`;
- sends only quoted positional arguments to `pcp-sendspin-config`;
- validates enums, booleans, numeric ranges, lengths, and control characters;
- asks the real C++ parser, running as `tc:staff`, to validate with bounded `--check-config`, which never creates state, sockets or audio output;
- HTML-escapes every reflected value;
- writes native `key = value` configuration atomically through a temporary file and rename.

Protected pairing actions use the running control socket for token retrieval or
the approved offline management API while stopped. Status is read-only; reset
clears server trust while preserving identity and the pairing token. Policy/reset
restore the prior running state and never enable a stopped service. Native buffer
and delay ranges are validated; configured delay wins at restart and effective
delay is displayed from the local player status. Invalid volume state starts at
zero; valid volume/mute initialize the sink before output. Subsequent changes
must persist before the SDK acknowledges or the sink applies them.

The derived diagnostics page remains part of pCP's stock CGI stack and therefore still uses pCP's upstream query parser; this project does not claim to replace or generally harden that parser. The added log path is nevertheless constrained after parsing: the requested selection must equal one of the page's generated log names, and the Sendspin branch invokes a fixed command that accepts no path argument. Its helper tails at most 65,536 raw bytes, redacts common credentials, and escapes textarea-breaking characters. The raw Sendspin log is excluded from pCP's Pastebin action.

## Build pipeline

```text
pinned image.xz + pinned Sendspin tarball
  -> verify SHA-256
  -> decompress image
  -> parse MBR in Python
  -> copy the fixed ext partition region in Python
  -> read stock files with debugfs
  -> build runtime and web SquashFS extensions
  -> patch mydata.tgz and onboot.lst
  -> inject files with debugfs
  -> normalize generated SquashFS/ext4 timestamps
  -> e2fsck read-only verification
  -> splice ext partition back into copied image
  -> inspect the final image again
  -> stage .img.xz + manifest.json + SHA256SUMS
  -> atomically publish each file, with checksum metadata published last
```

Every `debugfs` path is passed as a quoted command argument without a shell. Whitespace is supported; double quotes, backslashes, NUL, CR, and LF are rejected because `debugfs` cannot represent those delimiters reliably.

No loop device, mount, or root privilege is required.

## Evidence limits

A structurally correct image does not prove:

- real ALSA output on a selected DAC/HAT;
- mDNS discovery on the user's network;
- Music Assistant protocol interoperability;
- synchronized playback quality;
- reconnect after Wi-Fi or server loss;
- long-idle recovery;
- CPU and memory behavior on each Pi model.

Those are tracked separately in `HARDWARE-VALIDATION.md`.
