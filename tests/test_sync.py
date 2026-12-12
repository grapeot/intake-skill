from __future__ import annotations

import importlib
import os
from datetime import datetime
from pathlib import Path


sync = importlib.import_module("intake_skill.sync")


def write_recording(path: Path, stamp: datetime) -> None:
    path.write_bytes(b"fake-audio")
    timestamp = stamp.timestamp()
    os.utime(path, (timestamp, timestamp))


def test_sync_dry_run_plans_without_writing(tmp_path) -> None:
    source = tmp_path / "source"
    data = tmp_path / "data"
    source.mkdir()
    write_recording(source / "memo.m4a", datetime(2026, 5, 12, 9, 30))

    summary = sync.sync_voice_memos(source, data, dry_run=True)

    assert summary["counts"]["copy"] == 1
    destination = data / "20260512" / "20260512_0930_watch.m4a"
    assert not destination.exists()


def test_sync_is_idempotent_when_destination_exists(tmp_path) -> None:
    source = tmp_path / "source"
    data = tmp_path / "data"
    source.mkdir()
    write_recording(source / "memo.m4a", datetime(2026, 5, 12, 9, 30))

    first = sync.sync_voice_memos(source, data, dry_run=False)
    second = sync.sync_voice_memos(source, data, dry_run=False)

    assert first["counts"]["copy"] == 1
    assert second["counts"]["skip"] == 1
    assert sync.build_sync_plan(source, data)[0].action == "skip"


def test_sync_date_filter_limits_plan_to_one_day(tmp_path) -> None:
    source = tmp_path / "source"
    data = tmp_path / "data"
    source.mkdir()
    write_recording(source / "may12.m4a", datetime(2026, 5, 12, 9, 30))
    write_recording(source / "may13.m4a", datetime(2026, 5, 13, 9, 30))

    summary = sync.sync_voice_memos(source, data, dry_run=True, day="20260512")

    assert summary["day"] == "20260512"
    assert summary["counts"]["copy"] == 1
    assert len(summary["items"]) == 1
    assert "may12.m4a" in summary["items"][0]["source"]
    assert "may13.m4a" not in summary["items"][0]["source"]


def test_sync_uses_voice_memos_filename_time_over_mtime(tmp_path) -> None:
    source = tmp_path / "source"
    data = tmp_path / "data"
    source.mkdir()
    # iCloud downloads stamp every file with the download time, not the recording time.
    download_time = datetime(2026, 12, 12, 23, 14)
    write_recording(source / "20181107 194338-AAAA0001.m4a", download_time)
    write_recording(source / "20261212 231723-BBBB0002.m4a", download_time)

    plan = sync.build_sync_plan(source, data, day="20261212")

    assert [Path(item.source).name for item in plan] == ["20261212 231723-BBBB0002.m4a"]
    assert Path(plan[0].destination) == data / "20261212" / "20261212_2317_watch.m4a"
    older = sync.build_sync_plan(source, data, day="20181107")
    assert Path(older[0].destination) == data / "20181107" / "20181107_1943_watch.m4a"


def test_sync_falls_back_to_mtime_for_non_voice_memos_names(tmp_path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    write_recording(source / "20261399 999999-bad.m4a", datetime(2026, 5, 12, 9, 30))

    assert sync.recording_day(source / "20261399 999999-bad.m4a") == "20260512"


def test_sync_gives_same_minute_recordings_unique_destinations(tmp_path) -> None:
    source = tmp_path / "source"
    data = tmp_path / "data"
    source.mkdir()
    write_recording(source / "20261212 231701-AAAA.m4a", datetime(2026, 12, 12, 23, 30))
    write_recording(source / "20261212 231745-BBBB.m4a", datetime(2026, 12, 12, 23, 30))

    first = sync.sync_voice_memos(source, data, dry_run=False, day="20261212")
    second = sync.sync_voice_memos(source, data, dry_run=False, day="20261212")

    names = sorted(path.name for path in (data / "20261212").iterdir())
    assert names == ["20261212_2317_watch.m4a", "20261212_2317_watch_2.m4a"]
    assert first["counts"]["copy"] == 2
    assert second["counts"]["skip"] == 2
