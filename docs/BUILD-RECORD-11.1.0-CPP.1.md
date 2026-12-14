# First C++ CLI image — CPP.1

**Subsequent Pi result, 2026-10-13:** this artifact boots and discovers Music
Assistant 2.10.6, but its encrypted handshake is incompatible with that server's
aiosendspin 9.1.1. The host evidence below remains specific to 10.0.0. See
[compatibility findings](MA-COMPATIBILITY.md) for the upstream development-server
route and the checks still pending.

Built and host-verified on 2026-10-08. Profile:
`pcp-11.1.0-sendspin-cpp-cli-pcp.1`. All nine approved appliance feature groups
are included. **Physical Raspberry Pi/DAC validation is pending.**

## Delivered artifacts

Directory: `build/releases/cpp.1/image/`.
Filename prefix: `piCorePlayer11.1.0-sendspin-cpp-cli-v0.3.0-pcp.1-arm64`.

| Artifact | SHA-256 |
|---|---|
| `piCorePlayer11.1.0-sendspin-cpp-cli-v0.3.0-pcp.1-arm64.img.xz` (105,461,336 bytes) | `dd292e719dcdd26d578104de9fffe46b8c5f955767141447282a80c275985568` |
| `piCorePlayer11.1.0-sendspin-cpp-cli-v0.3.0-pcp.1-arm64.manifest.json` | `e9c7cffb0d11f3636cdb063762cd390e2fbdcc75d89e9aef3243c15458e23d06` |
| `piCorePlayer11.1.0-sendspin-cpp-cli-v0.3.0-pcp.1-arm64.rebuild-source.tar.gz` | `fd29804a90dd86de945691fc9fab3b30daade79ca748e9a8df8ccdd1efc0bc07` |
| `SHA256SUMS` | `c36edd39ffd2ce652ace54f6d20324d1ad19e8676b1f9f1cdd8e125f9b879b73` |

Uncompressed image SHA-256:
`7f11a875697012c65aab1571e3d0f89ea29a7ff0170a2a47b27d22d823cf05f1`.
Image extensions:

- `pcp-sendspin.tcz`: `26e8038ee4319dd96393f759d4e747cb21d3f73481a9a220e10e0aea728f447c`
- `pcp-sendspin-www.tcz`: `a4ee22bf3194fdce0156ce1cb069db2de4dd196b790000a9c890e92eefc14984`

## Frozen inputs

- Official pCP 11.1.0 64-bit archive:
  `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9`.
- Unreleased CLI `05f99441f6a1255a1becf3cf4ab65eead11d63d8` and SDK
  `1d9ef34a97e5422ce634b162910e60001d213ced`. The CLI reports
  `0.3.0-pcp.1+05f99441`; web build stamp is `cpp-cli-v0.3.0-pcp.1`.
- Approved CLI patch: `cf37542d4337e1e736240280dd7b09d2461c766d6330e14c60e8f337575d0037`.
- Approved SDK patch: `ad7bbd7807b5e9c8bb94126639f0501fedb64403a3a22a36c5042d865d82a495`.
- `cpp_inputs.json`: `8bcf8f832672ea21f8222df449471dba14ba695e96dd0df82134cc8a90c35339`.
  It pins all CMake/transitive sources, native headers and 18 runtime TCZs from
  pCP's matching `16.x/aarch64` repository. Stock ALSA/OpenSSL/CA certificates
  are separately verified and reused.
- Player binary: `2f0538c1e476cd4855557295d79cdabd5aad63d485f343c858dbf46309af4a23`.
- Player archive: `f9e3abfcf41ed4ec957fe27ee20244aab94330de6465ba2e4d60bc38cded3711`,
  under `build/releases/cpp.1/player/`.

The approved P1–P4 changes implement safe gain acceptance/restore, hard format
caps/codec preference, offline management and parser-only validation. Explicit
native output-delay configuration overrides remembered delay. No encryption,
handshake or pairing-wire implementation was changed or imported from Go.

Player tooling: GCC 12.2.0/C++20 in
`golang@sha256:ea341baa9bd5ba6784f6d7161ace70544349a6242d54d34a0fbfd2c4d51c9d58`,
CMake 3.31.10, network-disconnected CMake resolution, ALSA/DNS-SD required,
desktop backends and upstream production tests off. Runtime C++/codecs/noise-c
are statically linked. The ELF requires libc/libm/ALSA/DNS-SD and GLIBC through
2.36; stock pCP libraries satisfy the closure.

## Focused automated verification

Full suites were **intentionally not run at Arthur's request**: no baseline or
final suite, unrestricted CTest or conformance sweep.

Receipts are under `build/cpp-player/evidence/`:

| Changed behavior | Evidence |
|---|---|
| Persistence before sink/ack; failed save rejected; burst ends muted | Three `PcpVolume.*` cases, RED then GREEN in `p1-volume-red.log` / `p1-green-p2-p4-red.log` |
| Hard caps, codec ordering, parser/offline options | Four `PcpOptions.*` / `PcpFormats.*` cases in `p2-p3-p4-options-green.log` |
| Fresh/corrupt/out-of-range/malformed-mute status; valid restore | `p1-startup-green.log`; actual first-PCM correction and GREEN described below |
| Parser has no state/socket/log side effects; configured delay wins | `p3-p4-d2-runtime-green.log`, with token fixture corrected in `p3-offline-green.log` |
| No routine pairing-token logging | `p3-token-log-green.log` |
| Native config round-trip, accepted/rejected save isolation, ranges | Three named config cases, `config-cpp-red.log` → `config-cpp-green.log` |
| Foreground paths/private state; device fixture; Squeezelite/identity guards | Six selected service methods passed |
| Native timing/status, Save/restart, raw device IDs, CSRF/token protection, no shell evaluation | Six selected CGI methods passed |
| Running token, stopped mutations, failed reset restoration, status, timeout cleanup, EQ failure, parser account | Seven selected service/config methods passed |
| C++ profile/defaults/closure and preserved historical pins | `final-profile-focused.log` (five named methods) |
| Shell syntax | `shell-syntax.json`; image inspection also ran stock BusyBox `ash -n` on 11 packaged/generated scripts |

The first assembled PCM check correctly failed: changing the numeric default to
0 did not initialize ALSA's independent gain multiplier. P1 was corrected to
initialize sink gain/mute before `client.start()` on missing/invalid state. The
initial failed player is retained as `player-p1-incomplete`; **only the corrected
binary above is in the image**. Startup status alone was insufficient evidence.

Avahi startup also exposed two integration defects. Its pinned 15-FD default
aborted daemonized IPv4/IPv6 setup (`avahi-strace.*`); appliance startup now
raises that exact default to 64. D-Bus/Avahi start under umask 022 while private
player state uses 077. The real packaged daemons subsequently started correctly.

## Isolated assembled runtime

`assembled-p1-initialization-fixed.log` and `assembled-interop.json` record the
successful production-binary/helper workflow, extracted from actual TCZs and
run with stock pCP BusyBox, loader/libc/ALSA and pinned runtime libraries.
Networking was `--network none` (loopback only); no physical audio device existed.

Unmodified strict **aiosendspin 10.0.0** reference-server wheel SHA-256:
`ed17f8b91ff1389e805eee7eddcfa1724a9fe654e93e3bc2aabdcc4544955f03`.
The historical 9.1.1 fixture lacks the SDK-required Noise `psk_category` field;
it was replaced for this fixture, not modified to bypass the handshake.

Observed journey: GET without identity creation → stopped protected token →
accepted/rejected Save without state changes → enabled Start → live token via
private socket → encrypted pairing → PCM → restart → mute/restart → reset →
policy changes while stopped → explicit Stop/watchdog tick.

| ALSA captured 16-bit audio | Peak absolute sample | Result |
|---|---:|---|
| Fresh 0% | 0 | Silent |
| Accepted 23% | 452 | Correct upstream gain curve for ±4096 input |
| Restored 23%, first PCM | 452 | No full-volume interval |
| Restored mute, first PCM | 0 | Silent |

The wire-advertised formats all obeyed 48 kHz/16-bit maxima. Trusted restart
retained identity/gain/mute. Reset cleared real paired trust and preserved
identity; the old record fell back to unpaired state. Tokens were absent from
ordinary GET/logs. Private modes, stopped enablement, socket cleanup and explicit
stop suppression passed. Avahi and D-Bus reported running.

Reproduce this bounded workflow with the retained fixture:

```sh
CPP_TARGET_ROOT=1 \
CPP_TARGET_IMAGE=python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c \
CPP_RECEIPT=assembled-rerun.log \
python3 build/cpp-player/target.py sh /work/assembled.sh
```

Root is confined to the disposable service fixture, where creating `tc:staff`
and exercising BusyBox privilege dropping are necessary. Image construction
itself ran unprivileged.

## Image construction and integrity

One image was built from the frozen source bundle with
`scripts/build-image-clean-room-cpp.sh`, the digest-pinned Python 3.12.3 image,
squashfs-tools 4.5.1 and e2fsprogs 1.47.0. Source and tool hashes were rechecked
before publication. The exact rebuild command is in [`REBUILD.md`](REBUILD.md).
Repeated clean-room byte comparisons are deferred; this is reproducible pinned
tooling and a verified first build, not measured repeat-build identity.

Independent extraction receipt:
`build/cpp-player/image-integrity-verified/verification.json`, generated by:

```sh
PYTHONPATH=. python3 build/cpp-player/verify-image.py \
  build/releases/cpp.1/image build/cpp-player/image-integrity-verified
```

Use a new empty evidence directory for a rerun. Results:

- all three `SHA256SUMS` entries pass; manifest/source bundle hashes match;
- unchanged MBR and every byte outside Linux partition 2 (start 270336,
  length 172032 sectors of 512 bytes); official input checksum unchanged;
- `e2fsck -fn` exits 0;
- stock onboot entries followed by exactly one runtime and one web extension;
- exactly one late startup hook plus watchdog;
- correct payload bytes, modes, binary, dependencies and all 18 package hashes;
- only `sendspin-cli.conf` in initial Sendspin state: disabled, require-pairing,
  no generated identity/trust/token/socket;
- source bundle strictly extracts and matches the final rebuild closure;
- 11 packaged/generated shell scripts pass stock BusyBox syntax checking.

The inspector's first run used the player version as the expected web stamp;
the builder intentionally stamps the C++ artifact version. Correcting that
inspection assertion produced the receipt above without rebuilding the image.

## Scope and handoff

All changes remain uncommitted. No publication, host package installation,
flashing, live Music Assistant/Pi access or deployment occurred. Initial dirty
work was inventoried (333 paths); unrelated files and historical Go patches,
builders and release artifacts were preserved. `build/releases/current/` is
unchanged. Graph coverage was best-effort; the CGI's reported partial line was
read directly, and ignored upstream sources were inspected on disk.

Pending: spare-card Pi boot, physical IQaudio equalization, hardware startup
gain/mute, reboot persistence, actual Music Assistant compatibility, LAN mDNS,
network recovery, multiroom synchronization and long soaks. Follow the new C++
section in [`HARDWARE-VALIDATION.md`](HARDWARE-VALIDATION.md).
