"""OC21 (plan operator-config §5a.4; D217 (8)): the calendar service reads a state with a flat activity."""

from calendar_fixtures import World, event_json


def test_state_with_a_flat_activity_reads_like_without_oc21(tmp_path):
    activity = {"course": 72243, "section": 869334, "position": 1, "name": "Folie", "module": "resource",
                "url": "https://panda.uni-paderborn.de/mod/resource/view.php?id=3516727",
                "path": "data/WS2026-27/Krypto/01 Teil/01 Folie.pdf"}
    snapshots = []
    for flat in (False, True):
        world = World(tmp_path / str(flat))
        world.manifest["activities"]["3516727"] = {**activity, **({"file": True} if flat else {})}
        world.write_state()
        world.set_inventory("course-72243", [event_json("panda:event:930001", course=72243, activity=3516727)])
        snapshots.append(world.snapshot())
        world.close()
    plain, flat = snapshots
    assert flat.names == plain.names and flat.inventories == plain.inventories
    assert flat.digest == plain.digest and flat.invalid == plain.invalid == []
