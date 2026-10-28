from panda_sync.medien.mp4info import untersuche


def test_codecs_und_dauer(clips):
    for art in ("aac", "mp3", "still"):
        pfad = clips[art]
        i = untersuche(pfad)
        assert i.video and abs(i.dauer - 3) < 0.1
        assert i.aac == (art == "aac")
        assert i.audio == (art != "still")


def test_kaputt_ist_unbekannt(tmp_path):
    p = tmp_path / "x"
    p.write_bytes(b"\x00\x00\x00\x01moov\xff")
    assert not untersuche(p).video
