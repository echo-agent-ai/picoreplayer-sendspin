# Publishing a Sendspin device update

The workflow builds two replaceable extensions for pCP 11.1.0 ARM64. Existing cards trust the Ed25519 **public** key in `config/update-public-key.pem`; neither a GitHub token nor a new signing identity belongs on the Pi. See [WEB-UPDATES.md](WEB-UPDATES.md) for installing a bundle.

## Before enabling releases

1. Review the unpublished December C++ sources in `web-updates-guided-pairing`. Public `main` at `ad7d8b6` contains the older Go implementation. Reconcile the December baseline against the `.2` rebuild archive. Integrate the reviewed source closure, compatibility patches, tests, public key, documentation and workflow; do not publish work ledgers, build directories, private paths, device files or keys.
2. With the maintainer’s authorization, protect **main** and restrict workflow edits and pushes to trusted maintainers. Set the repository’s default token permissions to read-only. Protect the **release** environment: select the `main` **branch** only (not matching tags), require a maintainer reviewer and disable bypass where supported. If one maintainer approves scheduled runs, configure self-review accordingly. Do not configure permissive fallback environments. Confirm the repository plan supports these protections.
3. Before provisioning a key, run the manual **trial** on hosted ARM64. Check the real null-output player, simulated upgrade/rollback, isolated encrypted PCM, failed persistence, restored volume/mute, independent image inspection and disposable detached rebuild. A trial never requests the release environment, creates a draft or uploads a full image.
4. Verify forks, PRs, tags and other branches cannot deploy to `release`. Configure **only the environment secret** `SENDSPIN_ED25519_PEM` with the existing key matching the installed public key. Keep a separate encrypted backup. Never put the key in a repository or organization secret, workflow input, issue, chat, shell history, artifact or device image. Adding secrets, changing settings, pushing source, hosted runs and publishing require explicit authorization.

## Running and reviewing a candidate

- **trial** (manual default): exercise the pinned `.3` candidate, including signing with a disposable identity and a separate detached rebuild. The temporary source has a test public key; the production source is untouched.
- **discover** (daily 05:37 UTC or manual): select a newer numeric **stable CLI** version; no change means no candidate or signer. If source pins, exact patches, dependencies or ABI checks disagree, stop and port the change. Never replace a failed build with an upstream binary.
- **revision**: enter a strictly newer web revision for the last published CLI. This checkout must already contain trusted pins for that CLI/SDK, patch version, player binary and archive. A public version tag alone is not enough: if the last published player has changed, review and integrate its immutable pins first. For the first `.3` using the pinned player, choose `revision` and enter `3`. Runs are serialized; a published version is never overwritten.

Read the candidate job’s summary **before** approving its pending environment deployment. Check repository and commit, release and profile, CLI/SDK revisions, changed dependencies, both patch identities, the full canonical manifest (including both payload sizes and hashes), evidence, review SHA-256 and immutable GitHub artifact ID. For changed players the test needs the previous public production-signed release to prove old → new → old paired state. An absent baseline, a wrong signature/release or failed test blocks signing. A changed input requires another candidate and approval. Do not approve a stale run; rerun the workflow rather than swapping artifact files.

The protected signer checks the downloaded data against the reviewed digest and installed compatibility tuple. It does not import candidate source, unpack executable content or run builds. OpenSSL checks the key against the installed identity and signs only the canonical manifest bytes via stdin-backed private key input. Only `manifest.sig` and `binding.json` leave that job.

The next ARM64 job has no private key. It rebuilds from the approved production-key source and player archive, uses `--signature`, checks every build checksum and independently inspects the actual image, including the selected extensions. Only the publisher has `contents: write`. It creates a new draft, uploads four allowlisted files, downloads the draft assets and verifies their names and bytes before publishing. Failed upload or verification leaves an unpublished draft: inspect it; never automatically overwrite it on retry.

Public assets: `piCorePlayer11.1.0-sendspin-<release>-arm64.pcpsu`, matching `.manifest.json`, `.rebuild-source.tar.gz`, and `SHA256SUMS`. The checksum file covers only the three downloadable assets. In provenance, `release_approval.evidence.boot_generation` identifies the generation selected during the rollback trial. `final_image_inspection` records the independent checks on the detached build and its image, bundle, source and generation hashes. The publisher checks for newer stable releases again after downloading and verifying the draft; a stale draft cannot become latest on retry. The `.img.xz`, test keys, logs and player identities stay off both the Releases page **and** Actions artifacts. Hardware boot, DAC playback and rollback still need a user-controlled Pi test.

## Local keyless rehearsal

On native ARM64 provide Docker with the two exact image digests named in the workflow, Python 3.12, mtools, cpio, squashfs-tools, e2fsprogs, OpenSSL and the player-builder prerequisites. Use fresh scratch outside the checkout or under `build/` and an isolated cache. No production key or GitHub token is needed.

```bash
scratch="$PWD/build/release-rehearsal"
mkdir -p "$scratch"
python3 -B -m pcp_sendspin.release_candidate --mode trial --output "$scratch/discovery"
python3 -IB scripts/release.py prepare --discovery "$scratch/discovery" \
  --commit "$(git rev-parse HEAD)" --cache "$scratch/cache" \
  --work "$scratch/work" --output "$scratch/reviewed"
python3 -IB scripts/release.py verify --candidate "$scratch/reviewed" \
  --release cpp-cli-v1.0.1-pcp.1-web-updates.3 --commit "$(git rev-parse HEAD)" \
  --digest "$(sha256sum "$scratch/reviewed/review.json" | cut -d' ' -f1)"
(cd "$scratch/work/trial-detached/assets" && sha256sum --check SHA256SUMS)
```

`prepare --player <path>` reuses a **separately built** candidate archive only after checking the discovery SHA-256. CI instead builds from the isolated source. `PCP_REFERENCE_SITE` can point at an existing local ARM64/Python 3.12 playback test fixture; clean runners restore its checksum-pinned wheels into disposable storage. Use `--help` on `sign`, `assemble`, and `verify` for the individual interfaces. Never use `publish` for local rehearsal; it writes to GitHub.
