from contextlib import redirect_stderr
import io
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mutagen.id3 import APIC, ID3, TIT2

import sync_ipod_music
from sync_ipod_music import (
    ProgressReporter,
    _atomic_copy,
    create_source_manifest,
    main,
    source_fingerprint,
    sync_tree,
    tag_artwork_fingerprints,
)


class TerminalBuffer:
    def __init__(self):
        self.contents = []

    def isatty(self):
        return True

    def write(self, text):
        self.contents.append(text)

    def flush(self):
        pass


class SyncTreeTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.source = self.root / "source"
        self.destination = self.root / "destination"
        self.manifest = self.root / ".music-sync-manifest.json"
        self.source.mkdir()
        self.destination.mkdir()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def run_sync(self, dry_run=False):
        with redirect_stderr(io.StringIO()):
            return sync_tree(
                self.source,
                self.destination,
                self.manifest,
                dry_run=dry_run,
            )

    def create_manifest_only(self):
        with redirect_stderr(io.StringIO()):
            return create_source_manifest(
                self.source, self.destination, self.manifest
            )

    def test_hash_manifest_skips_unchanged_files_and_supports_unusual_names(self):
        unusual_name = "Live set\tone\ntrack.mp3"
        source_file = self.source / unusual_name
        destination_file = self.destination / unusual_name
        source_file.write_bytes(b"first version")

        self.assertEqual(self.run_sync(), (1, 0, 0))
        self.assertEqual(destination_file.read_bytes(), b"first version")
        self.assertEqual(self.run_sync(), (0, 1, 0))

        manifest_data = json.loads(self.manifest.read_text(encoding="utf-8"))
        self.assertIn(unusual_name, manifest_data["files"])

    def test_changed_content_is_copied_when_size_and_mtime_are_unchanged(self):
        source_file = self.source / "track.mp3"
        destination_file = self.destination / "track.mp3"
        source_file.write_bytes(b"before")
        self.run_sync()

        original_mtime = source_file.stat().st_mtime_ns
        source_file.write_bytes(b"after!")
        os.utime(source_file, ns=(original_mtime, original_mtime))

        self.assertEqual(self.run_sync(), (1, 0, 0))
        self.assertEqual(destination_file.read_bytes(), b"after!")

    def test_unchanged_files_keep_their_fingerprint_without_reading_tags(self):
        (self.source / "kept.mp3").write_bytes(b"kept")
        changed = self.source / "changed.mp3"
        changed.write_bytes(b"old")
        self.assertEqual(self.run_sync(), (2, 0, 0))
        first_manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        self.assertEqual(set(first_manifest["stats"]), {"kept.mp3", "changed.mp3"})

        changed.write_bytes(b"new and longer")
        real = sync_ipod_music.tag_artwork_fingerprints
        with patch(
            "sync_ipod_music.tag_artwork_fingerprints", side_effect=real
        ) as read_tags:
            self.assertEqual(self.run_sync(), (1, 1, 0))
        self.assertEqual([call.args[0].name for call in read_tags.call_args_list],
                         ["changed.mp3"])
        second_manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        self.assertEqual(
            second_manifest["files"]["kept.mp3"], first_manifest["files"]["kept.mp3"]
        )
        self.assertNotEqual(
            second_manifest["files"]["changed.mp3"],
            first_manifest["files"]["changed.mp3"],
        )

        del second_manifest["stats"]
        self.manifest.write_text(json.dumps(second_manifest), encoding="utf-8")
        with patch(
            "sync_ipod_music.tag_artwork_fingerprints", side_effect=real
        ) as read_tags:
            self.assertEqual(self.run_sync(), (0, 2, 0))
        self.assertEqual(read_tags.call_count, 2)

    def test_rescan_tags_reads_every_source_file_again(self):
        (self.source / "track.mp3").write_bytes(b"track")
        self.run_sync()

        real = sync_ipod_music.tag_artwork_fingerprints
        with patch(
            "sync_ipod_music.tag_artwork_fingerprints", side_effect=real
        ) as read_tags, redirect_stderr(io.StringIO()):
            result = sync_tree(
                self.source, self.destination, self.manifest, rescan_tags=True
            )
        self.assertEqual(result, (0, 1, 0))
        self.assertEqual(read_tags.call_count, 1)

    def test_missing_destination_is_restored_and_stale_files_are_removed(self):
        source_file = self.source / "track.mp3"
        destination_file = self.destination / "track.mp3"
        stale_file = self.destination / "old-track.mp3"
        source_file.write_bytes(b"track")
        stale_file.write_bytes(b"old")
        self.assertEqual(self.run_sync(), (1, 0, 1))
        self.assertFalse(stale_file.exists())

        destination_file.unlink()
        self.assertEqual(self.run_sync(), (1, 0, 0))
        self.assertEqual(destination_file.read_bytes(), b"track")

        source_file.unlink()
        self.assertEqual(self.run_sync(), (0, 0, 1))
        self.assertFalse(destination_file.exists())
        self.assertFalse(stale_file.exists())

    def test_destination_symlink_is_removed_without_touching_its_target(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.destination / "linked").symlink_to(outside, target_is_directory=True)
        (self.source / "linked").mkdir()
        (self.source / "linked" / "track.mp3").write_bytes(b"track")

        self.assertEqual(self.run_sync(), (1, 0, 1))
        self.assertFalse((self.destination / "linked").is_symlink())
        self.assertEqual(
            (self.destination / "linked" / "track.mp3").read_bytes(), b"track"
        )
        self.assertFalse((outside / "track.mp3").exists())

    def test_dry_run_reports_removals_without_changing_files_or_manifest(self):
        source_file = self.source / "track.mp3"
        stale_file = self.destination / "old-track.mp3"
        source_file.write_bytes(b"track")
        stale_file.write_bytes(b"old")

        self.assertEqual(self.run_sync(dry_run=True), (1, 0, 1))
        self.assertTrue(stale_file.exists())
        self.assertFalse((self.destination / "track.mp3").exists())
        self.assertFalse(self.manifest.exists())

    def test_source_file_replaces_a_stale_destination_directory(self):
        destination_file = self.destination / "album"
        destination_file.mkdir()
        (destination_file / "old-track.mp3").write_bytes(b"old")
        (self.source / "album").write_bytes(b"new")

        self.assertEqual(self.run_sync(), (1, 0, 2))
        self.assertTrue(destination_file.is_file())
        self.assertEqual(destination_file.read_bytes(), b"new")

    def test_progress_reports_an_eta_from_observed_throughput(self):
        stream = TerminalBuffer()
        now = [0.0]
        progress = ProgressReporter(
            "Copying",
            total_bytes=100,
            total_files=1,
            stream=stream,
            interval=0,
            clock=lambda: now[0],
        )

        now[0] = 5
        progress.update(byte_count=25)
        self.assertIn("ETA 00:15", "".join(stream.contents))

    def test_create_manifest_only_records_fingerprints_without_touching_music(self):
        matching_source = self.source / "matching.mp3"
        changed_source = self.source / "changed.mp3"
        missing_source = self.source / "missing.mp3"
        matching_destination = self.destination / "matching.mp3"
        changed_destination = self.destination / "changed.mp3"
        stale_destination = self.destination / "stale.mp3"
        matching_source.write_bytes(b"same")
        changed_source.write_bytes(b"new!")
        missing_source.write_bytes(b"also")
        matching_destination.write_bytes(b"same")
        changed_destination.write_bytes(b"old!")
        stale_destination.write_bytes(b"stale")

        self.assertEqual(self.create_manifest_only(), 3)
        manifest_data = json.loads(self.manifest.read_text(encoding="utf-8"))
        self.assertEqual(
            set(manifest_data["files"]),
            {"matching.mp3", "changed.mp3", "missing.mp3"},
        )
        self.assertEqual(changed_destination.read_bytes(), b"old!")
        self.assertFalse((self.destination / "missing.mp3").exists())
        self.assertTrue(stale_destination.exists())

    def test_legacy_full_hash_manifest_migrates_without_recopying_matching_files(self):
        source_file = self.source / "track.mp3"
        destination_file = self.destination / "track.mp3"
        new_source = self.source / "new.mp3"
        new_destination = self.destination / "new.mp3"
        contents = b"existing synced track"
        source_file.write_bytes(contents)
        destination_file.write_bytes(contents)
        new_source.write_bytes(b"new")
        new_destination.write_bytes(b"old")
        self.manifest.write_text(
            json.dumps(
                {
                    "version": 1,
                    "source": str(self.source.resolve()),
                    "files": {
                        "track.mp3": hashlib.sha256(contents).hexdigest(),
                    },
                }
            ),
            encoding="utf-8",
        )

        self.assertEqual(self.run_sync(), (1, 1, 0))
        self.assertEqual(new_destination.read_bytes(), b"new")
        migrated_manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        self.assertEqual(migrated_manifest["version"], 2)

    def test_interrupted_sync_resumes_from_journaled_copies(self):
        source_contents = {
            "a.mp3": b"first track",
            "b.mp3": b"second track",
            "c.mp3": b"third track",
        }
        for name, contents in source_contents.items():
            (self.source / name).write_bytes(contents)

        original_copy = sync_ipod_music._atomic_copy
        copy_calls = []

        def fail_on_second_copy(*args, **kwargs):
            copy_calls.append(args[1])
            if len(copy_calls) == 2:
                raise OSError("simulated interruption")
            return original_copy(*args, **kwargs)

        with patch(
            "sync_ipod_music._atomic_copy", side_effect=fail_on_second_copy
        ):
            with self.assertRaisesRegex(OSError, "simulated interruption"):
                self.run_sync()

        journal_path = self.manifest.with_name(".music-sync-manifest.journal")
        journal_records = [
            json.loads(line)
            for line in journal_path.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual([record["file"] for record in journal_records], ["a.mp3"])
        self.assertTrue((self.destination / "a.mp3").exists())
        self.assertFalse((self.destination / "b.mp3").exists())

        self.assertEqual(self.run_sync(), (2, 1, 0))
        self.assertFalse(journal_path.exists())
        for name, contents in source_contents.items():
            self.assertEqual((self.destination / name).read_bytes(), contents)

    def test_interrupted_atomic_copy_keeps_old_file_and_removes_temporary_file(self):
        source_file = self.source / "track.mp3"
        destination_file = self.destination / "track.mp3"
        source_file.write_bytes(b"new contents")
        destination_file.write_bytes(b"old contents")

        with patch("sync_ipod_music.os.fsync", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                _atomic_copy(
                    source_file,
                    destination_file,
                    source_fingerprint(source_file),
                )

        self.assertEqual(destination_file.read_bytes(), b"old contents")
        self.assertEqual(list(self.destination.glob(".track.mp3.sync-*")), [])

    def test_main_reports_ctrl_c_without_a_traceback(self):
        error_output = io.StringIO()
        with (
            patch.object(sys, "argv", ["sync_ipod_music.py"]),
            patch("sync_ipod_music.os.path.ismount", return_value=True),
            patch.object(Path, "is_dir", return_value=True),
            patch("sync_ipod_music.sync_tree", side_effect=KeyboardInterrupt),
            redirect_stderr(error_output),
        ):
            with self.assertRaises(SystemExit) as exit_info:
                main()

        self.assertEqual(exit_info.exception.code, 130)
        self.assertIn("rerun the command to resume", error_output.getvalue())
        self.assertNotIn("Traceback", error_output.getvalue())

    def test_mp3_tag_and_artwork_changes_affect_fingerprint_without_size_change(self):
        track = self.source / "tagged.mp3"
        tags = ID3()
        tags.add(TIT2(encoding=3, text=["Track A"]))
        tags.add(
            APIC(
                encoding=3,
                mime="image/jpeg",
                type=3,
                desc="cover",
                data=b"image-data",
            )
        )
        tags.save(track)
        original_size = track.stat().st_size
        original_metadata, original_artwork = tag_artwork_fingerprints(track)

        tags = ID3(track)
        tags.delall("TIT2")
        tags.add(TIT2(encoding=3, text=["Track B"]))
        tags.save(track)
        self.assertEqual(track.stat().st_size, original_size)
        changed_metadata, changed_artwork = tag_artwork_fingerprints(track)
        self.assertNotEqual(changed_metadata, original_metadata)
        self.assertEqual(changed_artwork, original_artwork)

        tags = ID3(track)
        tags.delall("APIC")
        tags.add(
            APIC(
                encoding=3,
                mime="image/jpeg",
                type=3,
                desc="cover",
                data=b"other-data",
            )
        )
        tags.save(track)
        self.assertEqual(track.stat().st_size, original_size)
        metadata_after_artwork_change, changed_artwork = tag_artwork_fingerprints(
            track
        )
        self.assertEqual(metadata_after_artwork_change, changed_metadata)
        self.assertNotEqual(changed_artwork, original_artwork)


if __name__ == "__main__":
    unittest.main()
