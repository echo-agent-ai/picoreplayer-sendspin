# Music Assistant compatibility — 2026-10-13

## Confirmed failure on the Pi

The `cpp-cli-v0.3.0-pcp.1` image boots and runs its player. Arthur's Pi log
shows mDNS choosing Music Assistant, then reaching its WebSocket endpoint.
Every connection aborts with:

```text
handshake: msg1 payload psk_category missing or unknown ('')
Noise handshake aborted; closing connection
```

Music Assistant 2.10.6 pins `aiosendspin[server]==9.1.1`. That version omits
`psk_category` from Noise message 1; the pinned C++ SDK requires it. Discovery
and network reachability are working. Resetting identity, changing the server
address or changing pairing policy does not resolve this protocol mismatch.

The October 8 host workflow passed with aiosendspin 10.0.0, after 9.1.1 failed.
That receipt demonstrates the newer reference-server workflow, not compatibility
with Music Assistant 2.10.6. No successful physical playback has been reported.

## Upstream route preserving the handshake

Arthur selected investigation of an upstream-supported combination, retaining
the restriction against local encryption/handshake patches.

| Music Assistant revision | Sendspin dependency | Evidence / status |
|---|---|---|
| Stable `2.10.6` | `9.1.1` | Confirmed incompatible on Arthur's Pi |
| Development `2.11.0.dev2026100803`, commit `a813bcd44da9bac651eaabf08e9ede890dfaba53` | `10.0.0` | Same library version as the passing isolated player test; full MA build untested here |
| Development `2.11.0.dev2026101303`, commit `5f0282adc1210ff6a66e026b21e65e4532a3ec7f` | `10.0.1` | Current published development candidate with the newer protocol; full MA/player workflow untested here |

As checked on October 13, 2.10.6 is the latest stable release. The compatible
protocol is available in the development channel; it has not been confirmed in
a stable release. These are candidates, not a claim that the full Music
Assistant development build has passed this project's hardware gate.

- [MA #6716](https://github.com/music-assistant/server/pull/6716), merged into
  `dev` on October 6, explicitly adds Sendspin 1.0.0-rc1 using aiosendspin 10.0.0
  and adapts the provider APIs. Its author intended a stable backport, but the
  2.10.6 provider manifest still pins 9.1.1.
- [MA #6923](https://github.com/music-assistant/server/pull/6923), merged into
  `dev` on October 12, advances the dependency to 10.0.1.
- The newer C++ SDK `v0.9.4` still rejects a missing category. Updating only the
  player to that SDK would not fix the demonstrated failure.

Sources:

- [Stable provider manifest](https://github.com/music-assistant/server/blob/2.10.6/music_assistant/providers/sendspin/manifest.json)
- [October 8 development provider](https://github.com/music-assistant/server/blob/a813bcd44da9bac651eaabf08e9ede890dfaba53/music_assistant/providers/sendspin/manifest.json)
- [October 13 development provider](https://github.com/music-assistant/server/blob/5f0282adc1210ff6a66e026b21e65e4532a3ec7f/music_assistant/providers/sendspin/manifest.json)
- [Published October 13 development build](https://github.com/music-assistant/server/releases/tag/2.11.0.dev2026101303)
- [SDK v0.9.4 handshake](https://github.com/Sendspin/sendspin-cpp/blob/v0.9.4/src/noise_handshake.cpp)

Next decision: trial the upstream development server in an isolated installation,
or retain stable and wait for its upstream protocol update. Changes to Arthur's
live Music Assistant installation require approval. No Pi rebuild, server
upgrade, protocol modification or pairing reset was performed in this follow-up.

### Subsequent pairing result and web control

Arthur subsequently chose the Home Assistant **Music Assistant (NIGHTLY)** app
and supplied a Pi log showing dynamic-code pairing. After retrieving the code
over SSH, he reported that it appeared to work. The exact installed Nightly
version and physical audio measurements have not been supplied.

The approved follow-up adds **Show pairing code** to the web page. Start the
pairing request in Music Assistant, click the button under **Sendspin Pairing**,
and enter its six-digit code into Music Assistant. This is different from the
existing **Pairing token** action. The service queries the running player's
private socket as `tc:staff`, validates the six-digit response, and retains the
running process. Normal page loads and logs omit the code.

Source verification on October 13: 12 focused tests passed after the new
behavior failed in RED; both changed shell scripts passed `sh -n`. An isolated
loopback-only container using the shipped ARM64 binary, exact pCP libraries and
BusyBox completed encrypted dynamic-code pairing with unmodified aiosendspin
10.0.0 using the code returned by the CGI. The PID stayed unchanged; code
withdrawal after pairing, ordinary-page omission, stopped-player feedback and
socket cleanup passed. Receipts and the bounded pilot are in
`build/pairing-code/`. This verifies the web/service addition against the
reference server; it is not a new full-MA or physical Pi test. At Arthur's
subsequent request, a [separate flashable image](BUILD-RECORD-11.1.0-CPP.1-PAIRING-CODE.md)
was built and independently inspected with this control. The original delivered
image remains unchanged.

## Diagnostics entry

Arthur confirmed the log exists as mode 0600, owned by `tc:staff`, and the live
`diag_logs.cgi` links to the packaged patched page. The fixed-path redacted
reader works over SSH:

```sh
sudo /usr/local/bin/pcp-sendspin-log-view
```

The page includes the entry only when its process can read the file. Permissions
are a hypothesis, not a confirmed cause: stock pCP starts httpd without dropping
its launch user, and root or tc can read this file. The actual HTTP process user
and rendered page still need inspection. Do not widen log permissions on the
strength of mode 0600 alone.

## Worktree and verification scope

The follow-up runs on branch `ma-2-10-compatibility`, created with Arthur's
approval through OpenChamber. The existing uncommitted work moved with the
session. Original generated artifacts remain under
`build/releases/cpp.1/image/` in the original checkout.

Native worktree creation changed ordinary file/directory modes. After checking
every build-source file against the verified source bundle, those modes were
restored from its metadata. The worktree build closure again hashes to
`fd29804a90dd86de945691fc9fab3b30daade79ca748e9a8df8ccdd1efc0bc07`.

This investigation used user-supplied Pi observations, exact upstream manifests,
merged change metadata and source inspection. No new runtime pass or full test
suite is claimed. The original 10.0.0 isolated receipt remains valid for its
original inputs; it does not stand in for a 10.0.1/full-MA test.
