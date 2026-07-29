"""Strict validation and extraction for deterministic rebuild-source bundles."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
import shutil
import tarfile
from typing import Mapping


BUNDLE_PREFIX = "picoreplayer-sendspin"
MAX_MEMBERS = 10_000
MAX_FILE_SIZE = 64 * 1024 * 1024
MAX_TOTAL_FILE_SIZE = 256 * 1024 * 1024


class SourceBundleError(RuntimeError):
    """Raised when a rebuild-source archive violates its closed-source invariant."""


def _canonical_member_path(member: tarfile.TarInfo) -> PurePosixPath:
    raw = member.name
    if not raw or raw.startswith("/"):
        raise SourceBundleError(f"absolute path is not allowed in source bundle: {raw!r}")
    if "\\" in raw or any(ord(character) < 32 for character in raw):
        raise SourceBundleError(f"unsafe path delimiter in source bundle: {raw!r}")

    path = PurePosixPath(raw)
    if ".." in path.parts:
        raise SourceBundleError(f"parent traversal is not allowed in source bundle: {raw!r}")
    if not path.parts or path.parts[0] != BUNDLE_PREFIX:
        raise SourceBundleError(f"member is outside prefix {BUNDLE_PREFIX!r}: {raw!r}")
    return path


def _validated_members(archive: tarfile.TarFile) -> list[tuple[PurePosixPath, tarfile.TarInfo]]:
    members = archive.getmembers()
    if len(members) > MAX_MEMBERS:
        raise SourceBundleError(
            f"source bundle contains too many members: {len(members)} > {MAX_MEMBERS}"
        )

    validated: list[tuple[PurePosixPath, tarfile.TarInfo]] = []
    by_path: dict[PurePosixPath, tarfile.TarInfo] = {}
    total_size = 0
    for member in members:
        path = _canonical_member_path(member)
        if path in by_path:
            raise SourceBundleError(f"duplicate path in source bundle: {path.as_posix()}")

        if member.issym():
            raise SourceBundleError(f"symbolic link is not allowed in source bundle: {member.name}")
        if member.islnk():
            raise SourceBundleError(f"hard link is not allowed in source bundle: {member.name}")
        if not member.isfile() and not member.isdir():
            raise SourceBundleError(f"special member is not allowed in source bundle: {member.name}")
        if member.mode & ~0o777:
            raise SourceBundleError(f"special mode bits are not allowed: {member.name}")
        if member.uid != 0 or member.gid != 0 or member.mtime != 0:
            raise SourceBundleError(f"non-canonical metadata in source bundle: {member.name}")
        if member.isfile():
            if member.size < 0 or member.size > MAX_FILE_SIZE:
                raise SourceBundleError(f"source-bundle member is too large: {member.name}")
            total_size += member.size
            if total_size > MAX_TOTAL_FILE_SIZE:
                raise SourceBundleError("source bundle expands beyond the permitted total size")

        by_path[path] = member
        validated.append((path, member))

    for path, _member in validated:
        for parent in path.parents:
            if parent == PurePosixPath("."):
                break
            existing = by_path.get(parent)
            if existing is not None and not existing.isdir():
                raise SourceBundleError(
                    f"non-directory parent in source bundle: {parent.as_posix()}"
                )

    return validated


def extract_rebuild_source_bundle(
    archive_path: Path,
    destination: Path,
    *,
    bound_files: Mapping[str, Path] | None = None,
) -> None:
    """Validate all members, then extract regular files/directories into a fresh tree."""

    if destination.exists():
        raise SourceBundleError(f"extraction destination already exists: {destination}")

    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            members = _validated_members(archive)
            members_by_name = {path.as_posix(): member for path, member in members}
            for relative, live_path in (bound_files or {}).items():
                member_name = f"{BUNDLE_PREFIX}/{relative}"
                member = members_by_name.get(member_name)
                if member is None or not member.isfile():
                    raise SourceBundleError(f"bound tool is missing from source bundle: {relative}")
                payload = archive.extractfile(member)
                if payload is None:
                    raise SourceBundleError(f"bound tool has no payload: {relative}")
                with payload:
                    archived_bytes = payload.read()
                if archived_bytes != live_path.read_bytes():
                    raise SourceBundleError(
                        f"bound tool differs from source-bundle member: {relative}"
                    )
                if member.mode != live_path.stat().st_mode & 0o777:
                    raise SourceBundleError(
                        f"bound tool mode differs from source-bundle member: {relative}"
                    )
            destination.mkdir(parents=True, mode=0o700)
            try:
                directories = sorted(
                    ((path, member) for path, member in members if member.isdir()),
                    key=lambda item: (len(item[0].parts), item[0].as_posix()),
                )
                files = sorted(
                    ((path, member) for path, member in members if member.isfile()),
                    key=lambda item: item[0].as_posix(),
                )

                for path, _member in directories:
                    target = destination.joinpath(*path.parts)
                    target.mkdir(parents=True, exist_ok=True)

                for path, member in files:
                    target = destination.joinpath(*path.parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    source = archive.extractfile(member)
                    if source is None:
                        raise SourceBundleError(
                            f"regular member has no payload: {member.name}"
                        )
                    with source, target.open("xb") as output:
                        shutil.copyfileobj(source, output, length=1024 * 1024)
                    target.chmod(member.mode & 0o777)

                for path, member in reversed(directories):
                    destination.joinpath(*path.parts).chmod(member.mode & 0o777)
            except Exception:
                shutil.rmtree(destination, ignore_errors=True)
                raise
    except SourceBundleError:
        raise
    except (OSError, tarfile.TarError) as error:
        raise SourceBundleError(f"invalid rebuild-source archive: {error}") from error
