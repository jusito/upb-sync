"""Code review calendar-sync round 1, F1: the throwaway acceptance never builds, runs or removes a production image.

Every service with `build:` in the Compose files gets a throwaway tag in both harness modes (env-gate, radicale);
the extra images of the radicale mode are throwaway as well. The model is the merged structure of the real
Compose files, as `include:` in the root compose.yaml merges them.
"""

import importlib.util

import pytest
import yaml

from helpers.paths import ROOT

SPEC = importlib.util.spec_from_file_location("acceptance", ROOT / "services/calendar-sync/acceptance/acceptance.py")
acceptance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acceptance)
PROJECT = "upbcsaccept0123abcd"


def model():
    services = {}
    for rel in yaml.safe_load((ROOT / "compose.yaml").read_text())["include"]:
        services.update(yaml.safe_load((ROOT / rel).read_text())["services"])
    return {"services": services}


def production_tags():
    return {d["image"] for d in model()["services"].values() if "image" in d}


def test_every_service_with_a_build_gets_a_throwaway_tag():
    overrides = acceptance.throwaway_overrides(model(), PROJECT)
    built = {s for s, d in model()["services"].items() if "build" in d}
    assert set(overrides) == built and {"calendar-sync", "sync", "encode-videos", "validate-env",
                                        "initialize-storage"} <= built
    for service, override in overrides.items():
        assert override["image"] == acceptance.throwaway_tag(PROJECT, service)
        assert override["image"] not in production_tags() and override["image"].startswith(PROJECT + "-")


@pytest.mark.parametrize("extra", ["radicale", "calendar-sync-trusting", "calendar-sync", "calendar-sync-before",
                                   "calendar-sync-before-trusting"])
def test_extra_images_of_the_radicale_mode_are_throwaway(extra):
    tag = acceptance.throwaway_tag(PROJECT, extra)
    assert tag not in production_tags() and tag.startswith(PROJECT + "-") and tag.endswith(":throwaway")


def test_a_service_left_on_a_production_tag_stops_the_harness():
    merged = model()
    acceptance.check_throwaway(model(), {"services": {
        s: {**d, **acceptance.throwaway_overrides(model(), PROJECT).get(s, {})} for s, d in merged["services"].items()}},
        PROJECT)
    leaked = {"services": {**merged["services"]}}  # no override at all: production tags stay
    with pytest.raises(SystemExit):
        acceptance.check_throwaway(model(), leaked, PROJECT)


def test_a_new_service_with_build_cannot_slip_through():
    merged = model()
    merged["services"]["new-service"] = {"build": {"context": "."}, "image": "upb-sync-new:local"}
    overrides = acceptance.throwaway_overrides(merged, PROJECT)
    assert overrides["new-service"]["image"] == f"{PROJECT}-new-service:throwaway"


# Plan calendar-tweaks §8: the expectations of the Radicale mode agree with the code that the image runs

def _seed_stores():
    from upb_sync_core.events.model import Event
    payload = acceptance.seed_payload()
    return {rel.removeprefix("events/").removesuffix(".json"): tuple(Event.from_json(e) for e in content["events"])
            for rel, content in payload.items() if rel.startswith("events/") and content}, payload["state.json"]


def test_seed_counts_markers_and_busy_agree_with_the_calendar_code():
    from datetime import UTC, datetime
    from upb_sync_core.secret.register import SecretRegister
    from upb_sync_calendar_sync import ical, tasks
    stores, state = _seed_stores()
    names = ical.Names(state["manifest"]["courses"], state["manifest"]["activities"])
    now = datetime.now(UTC)
    found = {i.name: i for key, events in stores.items() for e in events
             for i in ical.items(key, e, names, SecretRegister(), now) or []}
    assert len(found) == acceptance.EXPECTED_ITEMS
    assert {acceptance.marker("begin"), acceptance.marker("end")} <= set(found)
    assert acceptance.marker("begin") == ical.marker_name(acceptance.GENERAL, acceptance.LECTURE, "begin") + ".ics"
    busy = sorted(n for n, i in found.items() if b"TRANSP:OPAQUE" in i.body)
    assert busy == sorted([acceptance.resource(acceptance.KEY, "panda:event:2"),
                           acceptance.resource(acceptance.KEY, "panda:event:17"),
                           acceptance.resource(acceptance.TIMETABLE, acceptance.SESSION)])
    derived = tasks.derive(stores, names, {}, frozenset())
    assert len(derived) == acceptance.EXPECTED_TASKS
    for phase in (acceptance.PHASE_TIMED[0], acceptance.PHASE_DATE[0]):
        task = derived[(acceptance.GENERAL, phase)]
        assert tasks.item(task, names, SecretRegister(), now).name == acceptance.task_resource(acceptance.GENERAL, phase)
        assert [acceptance.utc(a) for a in tasks.alarms(task) if a > now] == acceptance.expected_reminders()[phase]
