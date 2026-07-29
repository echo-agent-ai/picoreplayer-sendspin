# Architecture

Research snapshot: 2026-07-24.

## Compatibility tuple

| Component | Version | Architecture | Pinned SHA-256 |
|---|---:|---|---|
| piCorePlayer image | 11.1.0 | 64-bit ARM (`aarch64`) | `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9` |
| Sendspin Go player | v0.1.1 | Linux ARM64 | `46f4cc74c01ba98597d27efeb7dbe820c400e27232c5728144e24b3fa08dbbaa` |

The tuple is deliberate. A newer file must never be accepted merely because its URL still resolves.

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
/usr/local/bin/sendspin-player
/usr/local/bin/pcp-sendspin-config
/usr/local/bin/pcp-sendspin-run
/usr/local/etc/init.d/sendspin
```

Its `.dep` file explicitly declares:

```text
pcp-libopus.tcz
libasound.tcz
```

The release binary is dynamically linked against glibc, `libm.so.6`, and `libopus.so.0`; it opens `libasound.so.2` at runtime. Compatibility inspection found a maximum required symbol of `GLIBC_2.34`, while the pCP 11.1.0 userspace provides newer symbols.

### `pcp-sendspin-www.tcz`

Contains:

```text
/var/www/cgi-bin/sendspin.cgi
/usr/local/bin/pcp-sendspin-log-view              # fixed-path bounded/redacted renderer
/usr/local/share/pcp-sendspin/pcp-functions      # exact upstream file plus navigation patch
/usr/local/share/pcp-sendspin/diag_logs.cgi       # exact upstream file plus Sendspin-log patch
/usr/local/tce.installed/pcp-sendspin-www          # deterministic post-link installer
```

The pCP navigation and diagnostics log list are hardcoded. The builder derives both staged files from the exact stock web extension, applies narrow fail-closed patches, and refuses to continue if any expected original block is absent, duplicated, or already patched. Tiny Core 16 links TCZ payloads into the live filesystem concurrently, so the custom extension deliberately contains neither `/var/www/cgi-bin/pcp-functions` nor `/var/www/cgi-bin/diag_logs.cgi`: duplicate live paths would race the stock web extension. After all payloads have been linked, the extension's `tce.installed` hook preflights both staged payloads, creates temporary links, and atomically replaces each live path. This coupling and post-load behavior are explicit and tested.

## Mutable state

All mutable state is outside the read-only extensions:

```text
/etc/sysconfig/tcedir/sendspin/player.yaml
/etc/sysconfig/tcedir/sendspin/enabled
```

`/etc/sysconfig/tcedir` points to pCP's persistent `tce` partition. The Go player may add a generated `client_id` to `player.yaml`; the web config writer preserves it.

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
3. checks the persistent YAML and player binary;
4. launches as the unprivileged `tc:staff` account through BusyBox `start-stop-daemon` with a PID file;
5. verifies both PID liveness and `/proc/<pid>/exe` before reporting or stopping the process, then applies bounded TERM/KILL shutdown;
6. writes daemon output to `/var/log/sendspin-player.log` and rotates it to `.1` before a start when it exceeds 1 MiB;
7. supports `start`, `stop`, `restart`, `status`, and `boot`.

The web page can save settings and control the service. Enabling Sendspin does not silently rewrite pCP's Squeezelite setting; the page explains the conflict and links the user to the existing pCP setting.

## Web security model

piCorePlayer uses BusyBox shell CGI. The Sendspin page does **not** use pCP's `pcp_httpd_query_string`, because that helper decodes input and passes it through `eval`.

Instead, the page:

- accepts state-changing actions only as bounded form-encoded POST bodies;
- requires a boot-scoped, random 192-bit request token that cross-origin pages cannot read;
- splits known form keys without `eval`;
- URL-decodes values with BusyBox `httpd -d`;
- sends only quoted positional arguments to `pcp-sendspin-config`;
- validates enums, booleans, numeric ranges, lengths, and control characters;
- asks the real Sendspin binary, running as `tc:staff`, to parse each generated configuration and reach a deliberate loopback connection failure before replacing the active file (the player's device-list mode exits before parsing configuration);
- HTML-escapes every reflected value;
- writes YAML atomically through a temporary file and rename.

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

- real ALSA/miniaudio output on a selected DAC/HAT;
- mDNS discovery on the user's network;
- Music Assistant protocol interoperability;
- synchronized playback quality;
- reconnect after Wi-Fi or server loss;
- long-idle recovery;
- CPU and memory behavior on each Pi model.

Those are tracked separately in `HARDWARE-VALIDATION.md`.
