import io
import pytest
from upb_sync_core.storage.storage import Storage, SecretInOutput
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.output.log import Log
from helpers.hash_oracle import hash_oracle  # noqa: F401  (DP2: digests written equal a fresh read)

pytestmark = pytest.mark.usefixtures("hash_oracle")


@pytest.mark.parametrize(
    "encoding_jobs",
    [
        lambda s: s,
        lambda s: s.hex().encode(),
        lambda s: b"".join(b"%%%02x" % x for x in s),
        lambda s: b"".join(b"&#%d;" % x for x in s),
        lambda s: b"".join(b"\\u%04x" % x for x in s),
    ],
)
def test_resume_checks_complete_decoder_state(tmp_path, encoding_jobs):
    r = SecretRegister()
    secret = b"Resumesecret!"
    r.remember(secret)
    log = Log.open_in(tmp_path / "logs", r, strict=True, stderr=io.StringIO())
    a = Storage(tmp_path, r, log)
    part = tmp_path / "state/parts/x.part"
    payload = encoding_jobs(secret)
    boundary = len(payload) // 2
    from helpers.secret_scan import Scanner, _variants

    with Scanner(tmp_path, _variants(secret.decode())) as scanner:
        a.write_part(part, [payload[:boundary]])
        with pytest.raises(SecretInOutput):
            a.write_part(part, [payload[part.stat().st_size :]], append=True)
    assert scanner.match == []
    assert not part.exists()
    log.close()
