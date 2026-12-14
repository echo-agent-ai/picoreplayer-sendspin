# Web updates and guided pairing build record

## Delivered candidate

Built and independently inspected on 2026-10-15. Profile:
`pcp-11.1.0-sendspin-cpp-cli-web-updates.1`.

Delivery directory:
`build/releases/cpp-web-updates.1/` in the original checkout.
Artifacts are in `image/`; retained receipts, screenshots and verifier sources
are in `verification/`. File prefix:
`piCorePlayer11.1.0-sendspin-cpp-cli-v0.3.0-pcp.1-web-updates.1-arm64`.

- `.img.xz` — 105,484,468 bytes; SHA256
  `e98bc6c0119b20a27d1ccc53bb0833b9134590cd20b5f1b7e91dd0499e0655af`
- `.pcpsu` — 1,327,821 bytes; SHA256
  `0924335d1c32dcab795a8528ee744db56221ce33b933f707682a37e15aeb9358`
- `.manifest.json` — SHA256
  `7b0acd09e3aee0d2a4692a88a71d7cefc3057322fe83ef0844a8c22004ebb2d2`
- `.rebuild-source.tar.gz` — SHA256
  `fb6fc358d6542c4193aa92bb29d1dd4d05e7b7d63fbec487d68b018eadf719cf`

Adjacent `SHA256SUMS` verifies the four files. Earlier deliveries, historical Go
artifacts and `build/releases/current/` were preserved. The previous pairing-code
image was rehashed as
`ebc92d6c4ac20a118547a9565941bd8345b2054bd9f3b947d4b769eb282fce87`.
No commit, publication, flashing or live Pi/Music Assistant changes were made.

## Retained compatibility and signing identity

- Official pCP 11.1.0 ARM64 image SHA256:
  `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9`.
- CLI revision: `05f99441f6a1255a1becf3cf4ab65eead11d63d8`.
- SDK revision: `1d9ef34a97e5422ce634b162910e60001d213ced`.
- Approved P1–P4 patches unchanged; production player SHA256:
  `2f0538c1e476cd4855557295d79cdabd5aad63d485f343c858dbf46309af4a23`.
- Public-key PEM SHA256:
  `d8080dc6b6b566c830e564062464f85249c832ef2ac33195234a70f22bf87908`.
- Factory generation:
  `da5aba817194a210a0c34e966c89f83ae944fc3cb99f4251ff87e6547bdc14c2`.

The existing private key was reused after deriving and comparing its public half
with both stored public copies. Directory/key permissions were checked as
0700/0600. Only the public key is packaged. Keep the private key backed up as
described in [WEB-UPDATES.md](WEB-UPDATES.md#signing-key-custody).

## Automated and artifact verification

Focused RED→GREEN and correction receipts are retained in `M1-test-log.md`,
`M2-test-log.md` and `M3-test-log.md`. They cover signature/framing/compatibility
rejection, interrupted writers, transactional selection and fallback, protected
CGI actions, stopped/read-only pairing snapshots and manual fallback. No full
suite was run, as requested. Valid earlier receipts were reused where relevant
code and environment remained unchanged.

Read-only independent reviews accepted M1 at R2, M2 at R1 and the assembled
source at R2. The final review correction added explicit verification of both
generated shared-web helpers against independently extracted official stock
inputs, and use of extracted delivered bootstrap code in the final pilot.

The clean-room build used `scripts/build-image-clean-room-web-updates.sh`, frozen
source hash above, exact official image/player archives and the existing private
key mounted read-only outside source/output trees. Construction ran without
networking or root in pinned Python image
`sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c`.
The pinned squashfs-tools archive was extracted build-locally. This was one
clean-room build, not a repeated byte-reproducibility campaign.

Independent `--mode image` inspection passed:

- unchanged MBR and bytes outside the Linux partition;
- `e2fsck -fn` exit 0, expected onboot entries and selected-generation links;
- fixed bootstrap CPIO, hooks, shared-web ownership and stock-derived helper bytes;
- Ed25519 verification using the public key extracted from the image;
- exact image/bundle runtime and web payload equality;
- all 18 pinned runtime-package entries and dependency metadata;
- original pinned player, source bundle and provenance agreement;
- initially disabled Sendspin, no generated device identity/private signing key;
- target BusyBox shell syntax for all 14 packaged/generated shell files.

Final runtime TCZ SHA256:
`ac15f9eae20f19aa72e9944752b8e96c758b088004f022486f528bc9a786759b`.
Final web TCZ SHA256:
`7325032ca37ecd35498a60f0afcbd93e91bb02e78d7d5dd8d89049b60efc67f5`.

## Browser and encrypted reference-runtime observations

`final-payload.json` records the workflow against the independently extracted
final runtime/web bytes and bootstrap code. Fixture generation B's two TCZ hashes
equal the image/bundle hashes above. A differs in its test release stamp. Fixture
bundles use a disposable signing identity; only bootstrap trust configuration is
changed for that identity. Delivered signatures were checked separately above.

Exact retained pCP MicroPython/BusyBox HTTPD/OpenSSL and the production C++ player
ran in a network-disabled appliance container. Chromium 140 with Playwright
1.55.0 ran in a pinned sidecar sharing only its loopback network. No host or live
device reboot was invoked.

Observed:

- one-click polling, real dynamic six-digit pairing through unmodified strict
  aiosendspin 10.0.0, and explicit current-server paired-trust confirmation;
- cancellation reported as ended/expired, with stale code cleared;
- no player PID change during pairing; close, timeout, pagehide and success stop
  requests; hidden-page pause/resume checked using simulated browser lifecycle;
- browser upload → verified preview → install → cancel → install → boot B →
  rollback → boot A, with running/next-boot versions distinguished;
- genuine identity/trust, configuration, historical Go data and acknowledged
  volume 23/mute preserved through the update/rollback cycle;
- PID/data unchanged before reboot, explicit-only reboot sentinel and recovery
  with replaceable settings/config helpers removed;
- desktop/mobile layouts and no browser JavaScript errors.

Boot boundaries were simulated service stop/select/start operations. The fixture
also logged existing pCP footer/control probes unavailable in its reduced
environment; these are preserved in `final-payload.log`. The browser workflow
passed; this is not a full pCP UI or hardware acceptance claim.

## Reproduce the final gates

From the implementation checkout, set `ARTIFACTS_ROOT` to the absolute path of
the original checkout's `build/` directory with the retained inputs:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify-web-updates.py --mode image \
  --artifacts-root "$ARTIFACTS_ROOT" \
  --release-dir "$ARTIFACTS_ROOT/releases/cpp-web-updates.1/image" \
  --work-dir build/web-updates/fresh-inspection \
  --output build/web-updates/evidence/fresh-image.json

PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify-web-updates.py --mode pairing \
  --artifacts-root "$ARTIFACTS_ROOT" \
  --payload-root build/web-updates/fresh-inspection \
  --work-dir build/web-updates \
  --output build/web-updates/evidence/fresh-payload.json
```

Browser prerequisite: `build/web-updates/browser-tools/playwright-core-1.55.0.tgz`,
SHA256 `6b63fdf41725afb924880728d39cf560d770f785a861d18c15611e99dd3172bd`;
the wrapper re-extracts and verifies it. Both pinned container images must
already be available. Receipt files name their exact digests.

## Use and deferred physical checks

Flash this image once to install the fixed updater. An older image without the
updater cannot consume the `.pcpsu` directly. Subsequent compatible signed
releases use **Sendspin → Updates and recovery → Upload and verify → Install
update → Reboot now**. The matching bundle here contains this image's release;
it is not a newer release for an already-flashed copy of the same image.

For pairing: with Sendspin running, click **Show pairing code** once, initiate
pairing in Music Assistant, enter the displayed code there and wait for the
guide's confirmation. Recovery is `/cgi-bin/sendspin-update.cgi`.

Physical Pi reboot/recovery, SD-card power interruption, audible DAC playback
and the exact installed Music Assistant NIGHTLY workflow remain pending.
Arthur reported apparent NIGHTLY pairing success; its installed version has not
been recorded. Follow [HARDWARE-VALIDATION.md](HARDWARE-VALIDATION.md).
