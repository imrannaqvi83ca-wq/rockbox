#!/usr/bin/env python3
"""Incrementally copy music files using source metadata fingerprints."""

import base64
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

try:
    from mutagen import File as MutagenFile
    from mutagen import MutagenError
    from mutagen.id3 import APIC, ID3, ID3NoHeaderError
except ImportError:
    MutagenFile = None
    class MutagenError(Exception):
        pass

    APIC = ()
    ID3 = None

    class ID3NoHeaderError(Exception):
        pass


DEFAULT_SOURCE = Path("/home/imran/music-sync")
DEFAULT_MOUNT_POINT = Path("/media/imran/IPOD")
DESTINATION_NAME = "music-sync"
MANIFEST_NAME = ".music-sync-manifest.json"
JOURNAL_NAME = ".music-sync-manifest.journal"
CHUNK_SIZE = 1024 * 1024
MANIFEST_VERSION = 2


class SyncError(Exception):
    """Raised when the source or sync manifest cannot be used safely."""


def format_duration(seconds):
    seconds = max(0, int(seconds))
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def format_size(size):
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024


class ProgressReporter:
    def __init__(
        self,
        phase,
        total_bytes,
        total_files,
        stream=None,
        interval=0.25,
        clock=time.monotonic,
    ):
        self.phase = phase
        self.total_bytes = total_bytes
        self.total_files = total_files
        self.stream = sys.stderr if stream is None else stream
        self.interval = interval if self.stream.isatty() else max(interval, 10)
        self.clock = clock
        self.started_at = clock()
        self.last_output_at = self.started_at - self.interval
        self.bytes_done = 0
        self.files_done = 0
        self.report(force=True)

    def update(self, byte_count=0, file_complete=False):
        self.bytes_done += byte_count
        if file_complete:
            self.files_done += 1
        self.report()

    def report(self, force=False):
        now = self.clock()
        if not force and now - self.last_output_at < self.interval:
            return

        elapsed = now - self.started_at
        if self.total_bytes:
            completed = min(self.bytes_done, self.total_bytes)
            fraction = completed / self.total_bytes
        else:
            completed = min(self.files_done, self.total_files)
            fraction = completed / self.total_files if self.total_files else 1

        eta = "--:--"
        if completed and elapsed > 0:
            rate = completed / elapsed
            remaining = (
                max(self.total_bytes - self.bytes_done, 0)
                if self.total_bytes
                else max(self.total_files - self.files_done, 0)
            )
            eta = format_duration(remaining / rate)

        if self.total_bytes:
            amount = (
                f"{self.files_done}/{self.total_files} files, "
                f"{format_size(self.bytes_done)}/{format_size(self.total_bytes)}"
            )
        else:
            amount = f"{self.files_done}/{self.total_files} entries"
        message = (
            f"{self.phase}: {fraction * 100:5.1f}% ({amount}) | "
            f"{format_duration(elapsed)} elapsed | ETA {eta}"
        )
        if self.stream.isatty():
            self.stream.write(f"\r{message}\033[K")
        else:
            self.stream.write(f"{message}\n")
        self.stream.flush()
        self.last_output_at = now

    def finish(self):
        self.report(force=True)
        if self.stream.isatty():
            self.stream.write("\n")
            self.stream.flush()


def tag_artwork_fingerprints(path):
    if MutagenFile is None:
        raise SyncError(
            "The mutagen package is required to fingerprint audio tags "
            "(install python3-mutagen)"
        )

    try:
        if path.suffix.lower() == ".mp3":
            try:
                tags = ID3(path)
            except ID3NoHeaderError:
                tags = None
        else:
            audio = MutagenFile(path, easy=False)
            tags = audio.tags if audio is not None else None
    except MutagenError as error:
        raise SyncError(f"Cannot read audio tags from {path}: {error}") from error

    metadata_digest = hashlib.sha256()
    image_data = []
    if tags is not None:
        for line in sorted(str(line) for line in tags.pprint()):
            encoded = line.encode("utf-8", errors="surrogatepass")
            metadata_digest.update(len(encoded).to_bytes(8, "big"))
            metadata_digest.update(encoded)

        for frame in tags.values():
            if isinstance(frame, APIC):
                image_data.append(frame.data)

        for picture in getattr(tags, "pictures", ()):
            data = getattr(picture, "data", None)
            if isinstance(data, bytes):
                image_data.append(data)

        for key, values in getattr(tags, "items", lambda: ())():
            key = str(key).lower()
            if key not in {"covr", "metadata_block_picture"}:
                continue
            if not isinstance(values, (list, tuple)):
                values = [values]
            for value in values:
                data = getattr(value, "data", value)
                if key == "metadata_block_picture" and isinstance(data, str):
                    try:
                        data = base64.b64decode(data, validate=True)
                    except ValueError as error:
                        raise SyncError(
                            f"Invalid embedded picture metadata in {path}"
                        ) from error
                if isinstance(data, bytes):
                    image_data.append(data)

    artwork_digest = hashlib.sha256()
    for image_hash in sorted(hashlib.sha256(data).digest() for data in image_data):
        artwork_digest.update(image_hash)
    return metadata_digest.hexdigest(), artwork_digest.hexdigest()


def source_stat_key(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def source_fingerprint(path, stat_key=None):
    if stat_key is None:
        stat_key = source_stat_key(path)
    size, mtime_ns, ctime_ns = stat_key
    metadata_digest, artwork_digest = tag_artwork_fingerprints(path)
    fingerprint_data = (
        f"{size}\0{mtime_ns}\0{ctime_ns}\0"
        f"{metadata_digest}\0{artwork_digest}"
    )
    return hashlib.sha256(fingerprint_data.encode("ascii")).hexdigest()


def sha256_file(path, progress=None):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(CHUNK_SIZE), b""):
            digest.update(chunk)
            if progress:
                progress.update(byte_count=len(chunk))
    if progress:
        progress.update(file_complete=True)
    return digest.hexdigest()


def _raise_walk_error(error):
    raise error


def source_files(source):
    paths = []
    for root, directories, filenames in os.walk(source, onerror=_raise_walk_error):
        symlink_directories = [
            name for name in directories if (Path(root) / name).is_symlink()
        ]
        if symlink_directories:
            raise SyncError(
                f"Directory symlinks are not supported in source: "
                f"{Path(root) / symlink_directories[0]}"
            )
        directories[:] = sorted(directories)
        for name in filenames:
            path = Path(root) / name
            if path.is_symlink() and not path.is_file():
                raise SyncError(f"Broken file symlink in source: {path}")
            if path.is_file():
                paths.append(path)
    return sorted(paths, key=lambda path: path.relative_to(source).as_posix())


def _valid_stat_key(value):
    return (
        isinstance(value, list)
        and len(value) == 3
        and all(type(item) is int for item in value)
    )


def load_manifest(manifest_path, source):
    if not manifest_path.exists():
        return None, {}, {}
    try:
        with manifest_path.open(encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise SyncError(
            f"Cannot read sync manifest {manifest_path}: {error}"
        ) from error

    if (
        not isinstance(data, dict)
        or data.get("version") not in (1, MANIFEST_VERSION)
        or not isinstance(data.get("source"), str)
        or not isinstance(data.get("files"), dict)
    ):
        raise SyncError(f"Unsupported or invalid sync manifest: {manifest_path}")

    if data["source"] != str(source):
        return None, {}, {}

    files = data["files"]
    for relative_path, digest in files.items():
        if (
            not isinstance(relative_path, str)
            or not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            raise SyncError(f"Invalid file entry in sync manifest: {manifest_path}")

    # Optional: the source size and timestamps each fingerprint was made from.
    # An entry that cannot be used only costs reading that file's tags again.
    stats = data.get("stats")
    if data["version"] != MANIFEST_VERSION or not isinstance(stats, dict):
        stats = {}
    stats = {
        relative_path: stat_key
        for relative_path, stat_key in stats.items()
        if relative_path in files and _valid_stat_key(stat_key)
    }
    return data["version"], files, stats


def load_journal(journal_path, source):
    if journal_path.is_symlink():
        raise SyncError(f"Sync journal must not be a symlink: {journal_path}")
    if not journal_path.exists():
        return {}

    try:
        contents = journal_path.read_bytes()
    except OSError as error:
        raise SyncError(f"Cannot read sync journal {journal_path}: {error}") from error

    files = {}
    lines = contents.splitlines(keepends=True)
    for index, line in enumerate(lines):
        complete_line = line.endswith(b"\n") or index < len(lines) - 1
        try:
            record = json.loads(line)
        except (UnicodeError, json.JSONDecodeError) as error:
            if not complete_line and index == len(lines) - 1:
                break
            raise SyncError(
                f"Invalid record in sync journal {journal_path}: {error}"
            ) from error

        if not isinstance(record, dict):
            raise SyncError(f"Invalid record in sync journal: {journal_path}")
        if record.get("source") != str(source):
            continue

        relative_path = record.get("file")
        fingerprint = record.get("fingerprint")
        if (
            not isinstance(relative_path, str)
            or not relative_path
            or Path(relative_path).is_absolute()
            or ".." in Path(relative_path).parts
            or not isinstance(fingerprint, str)
            or len(fingerprint) != 64
            or any(character not in "0123456789abcdef" for character in fingerprint)
        ):
            raise SyncError(f"Invalid file record in sync journal: {journal_path}")
        files[relative_path] = fingerprint
    return files


def append_journal_record(journal_path, source, relative_path, fingerprint):
    record = json.dumps(
        {
            "source": str(source),
            "file": relative_path,
            "fingerprint": fingerprint,
        },
        ensure_ascii=True,
        separators=(",", ":"),
    )
    with journal_path.open("a", encoding="utf-8") as file:
        file.write(record + "\n")
        file.flush()
        os.fsync(file.fileno())


def _atomic_copy(
    source_path,
    destination_path,
    expected_fingerprint,
    progress=None,
    expected_stat=None,
):
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination_path.name}.sync-",
        dir=destination_path.parent,
    )
    try:
        with source_path.open("rb") as source_file, os.fdopen(
            descriptor, "wb"
        ) as destination_file:
            descriptor = -1
            for chunk in iter(lambda: source_file.read(CHUNK_SIZE), b""):
                destination_file.write(chunk)
                if progress:
                    progress.update(byte_count=len(chunk))
            os.fchmod(destination_file.fileno(), 0o644)
            destination_file.flush()
            os.fsync(destination_file.fileno())

        if expected_stat is not None:
            source_changed = source_stat_key(source_path) != expected_stat
        else:
            source_changed = source_fingerprint(source_path) != expected_fingerprint
        if source_changed:
            raise SyncError(f"Source changed while it was being copied: {source_path}")
        os.replace(temporary_name, destination_path)
        if progress:
            progress.update(file_complete=True)
    finally:
        if descriptor != -1:
            os.close(descriptor)
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass


def _write_manifest(manifest_path, source, files, stats=None):
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{manifest_path.name}.",
        dir=manifest_path.parent,
        text=True,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            descriptor = -1
            data = {
                "version": MANIFEST_VERSION,
                "source": str(source),
                "files": files,
            }
            if stats is not None:
                data["stats"] = stats
            json.dump(
                data,
                file,
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            )
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_name, manifest_path)
    finally:
        if descriptor != -1:
            os.close(descriptor)
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass


def _reject_symlink_parent(destination, path):
    current = path
    while current != destination:
        if current.is_symlink():
            raise SyncError(f"Destination path contains a symlink: {current}")
        if destination not in current.parents:
            raise SyncError(f"Destination path escapes {destination}: {path}")
        current = current.parent


def _resolve_sync_paths(source, destination, manifest_path):
    source = source.resolve(strict=True)
    destination = destination.absolute()
    manifest_path = manifest_path.absolute()
    if not source.is_dir():
        raise SyncError(f"Music source is not a directory: {source}")
    if destination.is_symlink():
        raise SyncError(f"Destination directory must not be a symlink: {destination}")
    if manifest_path.is_symlink():
        raise SyncError(f"Sync manifest must not be a symlink: {manifest_path}")
    destination = destination.parent.resolve() / destination.name
    manifest_path = manifest_path.parent.resolve() / manifest_path.name
    journal_path = manifest_path.with_name(JOURNAL_NAME)
    if journal_path.is_symlink():
        raise SyncError(f"Sync journal must not be a symlink: {journal_path}")
    if destination.exists() and not destination.is_dir():
        raise SyncError(f"Music destination is not a directory: {destination}")
    if (
        destination == source
        or destination in source.parents
        or source in destination.parents
    ):
        raise SyncError("Source and destination directories must not contain each other")
    return source, destination, manifest_path


def create_source_manifest(source, destination, manifest_path):
    source, destination, manifest_path = _resolve_sync_paths(
        source, destination, manifest_path
    )
    journal_path = manifest_path.with_name(JOURNAL_NAME)
    if journal_path.exists():
        raise SyncError(
            f"An interrupted sync journal exists; run a normal sync to resume: "
            f"{journal_path}"
        )
    paths = source_files(source)
    source_fingerprints = {}
    source_stats = {}
    source_progress = (
        ProgressReporter("Fingerprinting source", 0, len(paths))
        if paths
        else None
    )
    try:
        for source_path in paths:
            relative_path = source_path.relative_to(source).as_posix()
            stat_key = source_stat_key(source_path)
            source_fingerprints[relative_path] = source_fingerprint(
                source_path, stat_key
            )
            source_stats[relative_path] = stat_key
            source_progress.update(file_complete=True)
    finally:
        if source_progress:
            source_progress.finish()

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    _write_manifest(manifest_path, source, source_fingerprints, source_stats)
    return len(paths)


def prune_destination(destination, current_files, dry_run=False):
    if not destination.exists():
        return 0

    current_directories = set()
    for relative_path in current_files:
        parent = Path(relative_path).parent
        while parent != Path("."):
            current_directories.add(parent.as_posix())
            parent = parent.parent

    stale_files = []
    stale_directories = []
    for root, directories, filenames in os.walk(
        destination, topdown=False, followlinks=False, onerror=_raise_walk_error
    ):
        root_path = Path(root)
        for name in filenames:
            path = root_path / name
            relative_path = path.relative_to(destination).as_posix()
            if relative_path not in current_files:
                stale_files.append(path)

        for name in directories:
            path = root_path / name
            relative_path = path.relative_to(destination).as_posix()
            if path.is_symlink() or relative_path not in current_directories:
                stale_directories.append(path)

    stale_entries = stale_files + stale_directories
    if not stale_entries:
        return 0

    phase = "Checking stale entries" if dry_run else "Removing stale entries"
    progress = ProgressReporter(phase, 0, len(stale_entries))
    try:
        for path in stale_files:
            if not dry_run:
                path.unlink()
            progress.update(file_complete=True)
        for path in stale_directories:
            if not dry_run:
                if path.is_symlink():
                    path.unlink()
                else:
                    path.rmdir()
            progress.update(file_complete=True)
    finally:
        progress.finish()
    return len(stale_entries)


def sync_tree(source, destination, manifest_path, dry_run=False, rescan_tags=False):
    source, destination, manifest_path = _resolve_sync_paths(
        source, destination, manifest_path
    )

    previous_version, previous_files, previous_stats = load_manifest(
        manifest_path, source
    )
    journal_path = manifest_path.with_name(JOURNAL_NAME)
    journal_files = load_journal(journal_path, source)
    current_files = {}
    current_stats = {}
    source_sizes = {}
    paths = source_files(source)
    hash_progress = (
        ProgressReporter("Fingerprinting source", 0, len(paths))
        if paths
        else None
    )
    try:
        for source_path in paths:
            relative_path = source_path.relative_to(source).as_posix()
            stat_key = source_stat_key(source_path)
            # A file whose size and timestamps are those recorded with its
            # fingerprint has not changed, so its tags are not read again.
            if not rescan_tags and previous_stats.get(relative_path) == stat_key:
                fingerprint = previous_files[relative_path]
            else:
                fingerprint = source_fingerprint(source_path, stat_key)
            current_files[relative_path] = fingerprint
            current_stats[relative_path] = stat_key
            source_sizes[source_path] = stat_key[0]
            hash_progress.update(file_complete=True)
    finally:
        if hash_progress:
            hash_progress.finish()

    legacy_hashes = {}
    if previous_version == 1:
        legacy_paths = [
            path
            for path in paths
            if path.relative_to(source).as_posix() in previous_files
        ]
        legacy_progress = (
            ProgressReporter(
                "Checking legacy hashes",
                sum(path.stat().st_size for path in legacy_paths),
                len(legacy_paths),
            )
            if legacy_paths
            else None
        )
        try:
            for source_path in legacy_paths:
                relative_path = source_path.relative_to(source).as_posix()
                legacy_hashes[relative_path] = sha256_file(
                    source_path, legacy_progress
                )
        finally:
            if legacy_progress:
                legacy_progress.finish()

    removed = prune_destination(destination, current_files, dry_run=dry_run)
    unchanged = 0
    copy_plan = []
    for source_path in paths:
        relative_path = source_path.relative_to(source).as_posix()
        digest = current_files[relative_path]
        destination_path = destination / relative_path
        _reject_symlink_parent(destination, destination_path.parent)
        if previous_version == 1:
            previous_digest = previous_files.get(relative_path)
            previous_matches = journal_files.get(relative_path) == digest or (
                previous_digest is not None
                and legacy_hashes.get(relative_path) == previous_digest
            )
        else:
            previous_matches = (
                journal_files.get(relative_path) == digest
                or previous_files.get(relative_path) == digest
            )

        if (
            previous_matches
            and not destination_path.is_symlink()
            and destination_path.is_file()
            and destination_path.stat().st_size == source_sizes[source_path]
        ):
            unchanged += 1
            continue

        copy_plan.append((source_path, destination_path, digest))

    copied = len(copy_plan)
    if not dry_run:
        copy_progress = (
            ProgressReporter(
                "Copying changed files",
                sum(source_sizes[source_path] for source_path, _, _ in copy_plan),
                copied,
            )
            if copy_plan
            else None
        )
        try:
            for source_path, destination_path, digest in copy_plan:
                destination_path.parent.mkdir(parents=True, exist_ok=True)
                relative_path = source_path.relative_to(source).as_posix()
                _atomic_copy(
                    source_path,
                    destination_path,
                    digest,
                    copy_progress,
                    expected_stat=(
                        None if rescan_tags else current_stats[relative_path]
                    ),
                )
                append_journal_record(
                    journal_path, source, relative_path, digest
                )
        finally:
            if copy_progress:
                copy_progress.finish()
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        _write_manifest(manifest_path, source, current_files, current_stats)
        try:
            journal_path.unlink()
        except FileNotFoundError:
            pass
    return copied, unchanged, removed


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Copy new and changed music files to the iPod. Source file size, "
            "timestamps, tags, and embedded artwork are fingerprinted. A file "
            "whose size and timestamps are unchanged since the last sync keeps "
            "its fingerprint without its tags being read again. The "
            "destination is mirrored: files absent from the source are removed. "
            "Use --create-manifest-only to write source fingerprints without syncing."
        )
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help=f"music directory to copy (default: {DEFAULT_SOURCE})",
    )
    parser.add_argument(
        "--mount-point",
        type=Path,
        default=DEFAULT_MOUNT_POINT,
        help=f"mounted iPod filesystem (default: {DEFAULT_MOUNT_POINT})",
    )
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument(
        "--dry-run",
        action="store_true",
        help="show planned copies and removals without changing anything",
    )
    operation.add_argument(
        "--create-manifest-only",
        action="store_true",
        help=(
            "write a manifest from source fingerprints without reading, copying, "
            "or deleting iPod music; assumes the iPod already matches"
        ),
    )
    parser.add_argument(
        "--rescan-tags",
        action="store_true",
        help=(
            "read the tags of every source file again, even when its size and "
            "timestamps are unchanged; use this if the source filesystem does "
            "not keep a reliable change time"
        ),
    )
    args = parser.parse_args()

    if not args.mount_point.is_dir() or not os.path.ismount(args.mount_point):
        parser.error(f"{args.mount_point} is not a mounted filesystem")
    if not (args.mount_point / ".rockbox").is_dir():
        parser.error(f"{args.mount_point} does not contain a .rockbox directory")

    destination = args.mount_point / DESTINATION_NAME
    manifest = args.mount_point / MANIFEST_NAME
    try:
        if args.create_manifest_only:
            file_count = create_source_manifest(args.source, destination, manifest)
            print(f"Manifest created for {file_count} source file(s).")
            print("No iPod music files were read, copied, or deleted.")
            print("This assumes the iPod already matches the source.")
            print(f"Fingerprint manifest: {manifest}")
            return

        copied, unchanged, removed = sync_tree(
            args.source,
            destination,
            manifest,
            dry_run=args.dry_run,
            rescan_tags=args.rescan_tags,
        )
    except KeyboardInterrupt:
        if args.dry_run:
            message = "\nDry run interrupted; no changes were made.\n"
        elif args.create_manifest_only:
            message = (
                "\nManifest creation interrupted. Rerun the command to complete it; "
                "no music files were changed.\n"
            )
        else:
            message = (
                "\nSync interrupted. Completed file checkpoints were retained; "
                "rerun the command to resume. Any unfinished file will be retried.\n"
            )
        parser.exit(130, message)
    except (OSError, SyncError) as error:
        parser.exit(1, f"Error: {error}\n")

    action = "Would copy" if args.dry_run else "Copied"
    print(f"{action} {copied} file(s); {unchanged} unchanged.")
    removal_action = "Would remove" if args.dry_run else "Removed"
    print(f"{removal_action} {removed} stale file/directory entry(s).")
    if not args.dry_run:
        print(f"Fingerprint manifest: {manifest}")


if __name__ == "__main__":
    main()
