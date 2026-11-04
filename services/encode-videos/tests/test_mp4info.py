from upb_sync_encode_videos.mp4info import inspect


def test_codecs_and_duration(clips):
    for kind in ("aac", "mp3", "still"):
        path = clips[kind]
        i = inspect(path)
        assert i.video and abs(i.duration - 3) < 0.1
        assert i.aac == (kind == "aac")
        assert i.audio == (kind != "still")


def test_broken_is_unknown(tmp_path):
    p = tmp_path / "x"
    p.write_bytes(b"\x00\x00\x00\x01moov\xff")
    assert not inspect(p).video
