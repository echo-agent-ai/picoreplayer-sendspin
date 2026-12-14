# CPP.1 pairing-code image — 2026-10-13

This rebuild adds **Sendspin Pairing → Show pairing code** to the web interface.
It contains the independently reviewed service/CGI addition tested with the
production ARM64 player and an isolated encrypted reference server.

## Location and hashes

Output directory relative to the original checkout:

```text
build/releases/cpp.1-pairing-code/image/
```

Artifact prefix: `piCorePlayer11.1.0-sendspin-cpp-cli-v0.3.0-pcp.1-arm64`.

| Artifact | SHA-256 |
|---|---|
| `.img.xz` (105,462,204 bytes) | `ebc92d6c4ac20a118547a9565941bd8345b2054bd9f3b947d4b769eb282fce87` |
| `.manifest.json` | `de6569d3d4051e06a7f3276c3b61796ca597f804e99e812611436c93bcbb239a` |
| `.rebuild-source.tar.gz` | `2002265bbad52752cf0ecd0b036071182a9fc9de695cec46a502d242f19a79b6` |

`SHA256SUMS` accompanies the three files. Uncompressed image SHA-256:
`77a0140cb21ab110ca33ed2e0376d994d2595ea4ad6520dedc7574bbf55e556c`.

Extension hashes:

- `pcp-sendspin.tcz`:
  `4312bc55a45e443aae9ca087a0f60c8ed385e689cff17252ba00b2fdcddb534b`
- `pcp-sendspin-www.tcz`:
  `68fe42bcc9374f90d53e70687105b720f4d3c3bcb9f0412cb723015dd7b057b8`

## Inputs and verification

The compatibility tuple, player binary, approved patches and 18 runtime packages
are unchanged from [the first CPP.1 image](BUILD-RECORD-11.1.0-CPP.1.md).
The only build-source changes are the service helper and CGI. The frozen source
was built through `scripts/build-image-clean-room-cpp.sh` using its pinned Python
container and squashfs-tools archive, with container networking disabled.
`inputs.json` and `build.log` are in the output directory's parent.

Independent inspection passed: all artifact checksums; unchanged MBR and bytes
outside the Linux partition; `e2fsck -fn` exit 0; extension contents/modes;
all 18 runtime package hashes; onboot order; one startup hook and watchdog;
credential-free disabled defaults; exact source-bundle identity; and BusyBox
syntax checks for 11 packaged/generated scripts. Receipt:
`../inspection/verification.json` relative to the output directory.

The extracted helper/CGI bytes match the accepted review snapshot, and the
extracted player retains SHA-256
`2f0538c1e476cd4855557295d79cdabd5aad63d485f343c858dbf46309af4a23`.
The prior 12 focused-test results and real CGI dynamic-code pairing receipt
therefore remain applicable; no full suite was run. The original CPP.1 image
was rehashed and remains unchanged.

This image has not been flashed or physically tested. Music Assistant must
support the newer Sendspin handshake; stable 2.10.6 remains incompatible.
See [MA compatibility and the Nightly pairing observation](MA-COMPATIBILITY.md).
No commit, publication or live-device change was performed.
