"""Repository paths for the tests of every workspace member (plan repo-layout §8)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tests"
FIXTURES = TESTS / "fixtures"
DEADLINE_RULES = ROOT / "services" / "sync" / "config" / "deadline-rules.yaml"
CORE = ROOT / "packages" / "core" / "src" / "upb_sync_core"
SYNC = ROOT / "services" / "sync" / "src" / "upb_sync"
ENCODE_VIDEOS = ROOT / "services" / "encode-videos" / "src" / "upb_sync_encode_videos"
UTIL = ROOT / "services" / "util" / "src" / "upb_sync_util"
CALENDAR_SYNC = ROOT / "services" / "calendar-sync" / "src" / "upb_sync_calendar_sync"
SYNC_SCRIPTS = ROOT / "services" / "sync" / "scripts"
EVENT_FIXTURES = FIXTURES / "termine"
