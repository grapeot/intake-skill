from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path


SUPPORTED_EXTENSIONS = {".m4a", ".qta"}
VOICE_MEMO_NAME = re.compile(r"^(\d{8} \d{6})")


@dataclass(frozen=True)
class SyncItem:
    source: str
    destination: str
    action: str
    reason: str


def recording_timestamp(path: Path) -> datetime:
    # Voice Memos names files "YYYYMMDD HHMMSS-ID.m4a" in local recording time.
    # Prefer that over mtime: iCloud downloads stamp mtime with the download time.
    match = VOICE_MEMO_NAME.match(path.name)
    if match:
        try:
            return datetime.strptime(match.group(1), "%Y%m%d %H%M%S")
        except ValueError:
            pass
    return datetime.fromtimestamp(path.stat().st_mtime)


def recording_day(path: Path) -> str:
    return recording_timestamp(path).strftime("%Y%m%d")


def destination_for(source: Path, data_dir: Path) -> Path:
    stamp = recording_timestamp(source)
    day = stamp.strftime("%Y%m%d")
    name = f"{stamp.strftime('%Y%m%d_%H%M')}_watch.m4a"
    return data_dir / day / name


def discover_voice_memos(source_dir: Path) -> list[Path]:
    if not source_dir.exists():
        return []
    files = [path for path in source_dir.rglob("*") if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS]
    return sorted(files, key=lambda item: (recording_timestamp(item), str(item)))


def build_sync_plan(source_dir: Path, data_dir: Path, day: str | None = None) -> list[SyncItem]:
    items: list[SyncItem] = []
    planned: set[Path] = set()
    for source in discover_voice_memos(source_dir):
        if day is not None and recording_day(source) != day:
            continue
        destination = destination_for(source, data_dir)
        suffix = 2
        base = destination
        while destination in planned:
            destination = base.with_name(f"{base.stem}_{suffix}{base.suffix}")
            suffix += 1
        planned.add(destination)
        if destination.exists():
            action = "skip"
            reason = "destination exists"
        elif source.suffix.lower() == ".qta":
            action = "convert"
            reason = "qta source requires m4a conversion"
        else:
            action = "copy"
            reason = "new m4a source"
        items.append(SyncItem(str(source), str(destination), action, reason))
    return items


def execute_sync_plan(plan: list[SyncItem], dry_run: bool = False) -> list[SyncItem]:
    if dry_run:
        return plan
    executed: list[SyncItem] = []
    for item in plan:
        if item.action == "skip":
            executed.append(item)
            continue
        source = Path(item.source)
        destination = Path(item.destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if item.action == "copy":
            shutil.copy2(source, destination)
        elif item.action == "convert":
            convert_qta_to_m4a(source, destination)
        else:
            raise ValueError(f"unknown sync action: {item.action}")
        executed.append(item)
    return executed


def convert_qta_to_m4a(source: Path, destination: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("syncing .qta files requires ffmpeg so the output is a real .m4a file")
    subprocess.run(
        [ffmpeg, "-y", "-i", str(source), "-c:a", "aac", str(destination)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def sync_voice_memos(source_dir: Path, data_dir: Path, dry_run: bool = False, day: str | None = None) -> dict[str, object]:
    plan = build_sync_plan(source_dir, data_dir, day=day)
    execute_sync_plan(plan, dry_run=dry_run)
    counts = {"copy": 0, "convert": 0, "skip": 0}
    for item in plan:
        counts[item.action] = counts.get(item.action, 0) + 1
    return {
        "command": "sync",
        "dry_run": dry_run,
        "source_dir": str(source_dir),
        "data_dir": str(data_dir),
        "day": day,
        "counts": counts,
        "items": [asdict(item) for item in plan],
    }


def dumps_summary(summary: dict[str, object]) -> str:
    return json.dumps(summary, indent=2, sort_keys=True)
