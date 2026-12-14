# Signed web updates

## Implementation status

The [`.2` build record](BUILD-RECORD-11.1.0-WEB-UPDATES.2.md) covers the
previous signed release. The `.3` source adds online checks to the replaceable
Sendspin page. It uses the same fixed updater as `.1` and `.2`. Use the
[production-signed `.3` bundle](https://github.com/echo-agent-ai/picoreplayer-sendspin/releases/tag/cpp-cli-v1.0.1-pcp.1-web-updates.3)
for installed cards. See [GitHub releases](GITHUB-RELEASES.md) for the
maintainer procedure.

## Guided numeric-code pairing

With Sendspin running, click **Show pairing code** once, then initiate pairing in
Music Assistant. Enter the six-digit code shown in the guide into Music Assistant.
The guide refreshes about every two seconds and reports **Paired with the current
server** only when the running player's current-server trust confirms it.

An ended/expired attempt clears the code and stops monitoring. **Try again**
opens a new two-minute observation window; it does not restart playback or reset
identity. Closing the guide, leaving the page or reaching the deadline stops
polling. Hidden pages pause and clear the code, then obtain a fresh snapshot on
return within the same window. Without JavaScript, the original protected manual
Show pairing code POST remains available. Ordinary GET/status responses omit codes.

Verified with strict unmodified aiosendspin 10.0.0 and the exact player. Arthur
reported pairing with the Home Assistant Music Assistant NIGHTLY app; its exact
installed version and the full physical Pi/DAC workflow remain to be recorded.

## Browser procedure

### Online checks on `.3` and later

On `.1` or `.2`, first upload the signed `.3` bundle once using **Updates and
recovery**, install it and reboot. Cards without that fixed recovery page need
an updater-aware image. After reboot, use **Check for updates** on **Sendspin**
itself. The device checks the 20 most recent GitHub releases from
`echo-agent-ai/picoreplayer-sendspin`, ignoring drafts and prereleases, and
compares the CLI, pCP and web revision numbers. Opening the page does not
contact GitHub.

Choose **Download and verify** to fetch the displayed project's newest matching
release. The Pi checks again in case a newer release was published, verifies
the signature, compatibility and payloads, and shows the verified version.
Review it before clicking **Install update**. Installation only selects the
next boot; playback continues. Use **Cancel pending update** to undo selection
or **Reboot now** when ready. Rollback and factory recovery remain on the
fixed recovery page. These controls do not reset pairings, gain or mute.

Online checks require working DNS, an accurate system clock, and HTTPS access
to GitHub and its release asset hosts. No account or GitHub token is required.
Downloads need room for the bundle and its verified payloads plus the
updater's free-space reserve. If GitHub rate-limits the device, a transfer is
interrupted, or verification fails, selection is unchanged. Retry later, or
use a locally saved `.pcpsu` with the offline procedure below.

### Offline upload and recovery

1. Open **Sendspin → Updates and recovery**. Keep the fixed recovery URL below.
2. Select a matching `.pcpsu` file and click **Upload and verify**. The signed
   release is checked before a candidate preview appears; playback continues.
3. Check the displayed version, then click **Install update**. The page shows
   running and next-boot releases separately. Installation does not reboot.
4. Click **Reboot now** when ready. Refresh after startup. Only this explicit
   action requests pCP's reboot mechanism.

Before reboot, **Cancel pending update** restores the current boot's selection.
After reboot, **Roll back** selects the retained previous release for the next
reboot. **Use factory release** selects the image's original signed generation.
All actions use same-origin protected POSTs and a boot-scoped token. The binary
upload body is the 48-character token plus a newline followed by the bundle;
neither tokens nor pairing secrets appear in URLs.

Recovery URL: `/cgi-bin/sendspin-update.cgi`. It works even when the replaceable
settings page or player configuration helper is unavailable. An interrupted
upload may be retried; a process killed outright can leave a lock until reboot,
where only updater-owned obsolete state is removed. Keep access to pCP's own
reboot controls for that case. This interface inherits pCP's local-network access
model; the request token is not a user login.

## Compatibility and storage

Profile `pcp-11.1.0-sendspin-cpp-cli-web-updates.2` targets the same pCP base,
runtime packages and fixed bootstrap ABI 1 as `.1`. The October updater calls
the on-disk state format `cpp-sdk-1d9ef34a97e5422ce634b162910e60001d213ced`.
The new profile names that format explicitly; the actual SDK revision is recorded
separately in `sendspin_library_revision`. Test upgrade and rollback with both
signed releases before carrying this identifier forward.
Updates must match pCP/base-image hash, architecture, ABI, pinned runtime-dependency
closure and configuration/state schema. A changed tuple needs a new image or an
explicit migration design.

Bundles contain `PCPSSU1\n`, a four-byte big-endian manifest length, canonical ASCII
manifest, 64-byte Ed25519 signature, runtime TCZ and web TCZ. The manifest is at
most 4096 bytes; the entire bundle at most 64 MiB. Receivers verify the signature,
tuple, exact lengths and SHA256 of both streamed payloads. Publishers additionally
reject paths outside the two extensions' explicit ownership. No uploaded paths or
installation scripts are executed.

Storage is under `/etc/sysconfig/tcedir/sendspin/updates/`. The updater never
replaces player configuration, enablement, identity, trust or stored playback
state. Uploads are private until verified and fully published. One durable
`selection.json` records selected and previous IDs; one early-boot pointer resolves
both TCZs. Mounted files are never overwritten. An install takes effect at reboot;
the current-boot receipt continues to identify the running release until then.

The boot selector checks stored verification receipts and payload hashes before
extensions load, without depending on OpenSSL at that phase. It falls back from
selected to previous to factory. Recovery events are reported explicitly.
No valid generation leaves the standalone recovery component installed, able to
receive a compatible replacement. The fixed URL is `/cgi-bin/sendspin-update.cgi`.

## Signing-key custody

Keep the delivery private key outside source and release artifacts, in a
0700 directory with mode 0600 on the key. `config/update-public-key.pem` is the public
half included in the source/image; the output manifest records its SHA256.
Temporary test keys are unrelated and are removed with their fixtures.

Back up that private file to encrypted private storage before relying on future
updates. Keep its matching public file with the backup. Do not put the private
file in Git, a source bundle, a Pi image, a review snapshot or a public artifact.
Loss of the private key prevents signing future bundles for these images; key
rotation is outside this updater ABI. Existing builds refuse a mismatched key.

For an intentionally separate product/key identity, the explicit initialization
command is `scripts/create-update-signing-key.sh /absolute/new/private/directory`.
It refuses an existing destination. Do not run it as part of an ordinary rebuild.

## Verification scope

Focused host regressions exercise real OpenSSL, TCZ payloads, no-root debugfs image
injection and interrupted writer subprocesses. The retained exact-pCP
MicroPython/BusyBox/OpenSSL container exercises A → B → A and tc's actual loader
readability through the extracted bootstrap hooks. These simulate boot selection;
they are not physical Pi reboot, SD-card power-loss or DAC validation.

For changes to online controls, run `scripts/verify-web-updates.py --mode online`
with the retained `.2` appliance and the independently inspected `.3` payloads.
The stock piCorePlayer stylesheet sets `display: inline-block` on buttons,
which can override the browser's default `[hidden]` rule. Keep the scoped
display rule and disable unavailable actions. After damaged and interrupted
downloads, check both computed visibility and enablement in Chromium; the
`hidden` attribute alone did not catch this failure.
