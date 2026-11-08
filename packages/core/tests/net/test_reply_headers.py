"""Plan field-fixes-2 §1: reply headers keep their raw bytes; every httpx error of a body read is a network error."""

import gzip

import httpx
import pytest

from upb_sync_core.net.response import NetError, Reply, net_class


def _reply(headers, body=b'%PDF-1.5', diagnosis=None):
    response = httpx.Response(206, headers=headers, stream=httpx.ByteStream(body))
    return Reply(response, method='GET', url='https://panda.uni-paderborn.de/x', rule='P7', chain='P7',
                 provenance=None, diagnosis=diagnosis)


def test_non_ascii_header_value_is_kept_as_received():
    raw = 'inline; filename="Übung – Lösung.pdf"'.encode()
    reply = _reply([(b'Content-Disposition', raw), (b'Set-Cookie', b'SyntheticCookie=syntheticcookievalue'),
                    (b'Content-Range', b'bytes 0-7/8')])
    assert reply.head.raw == [(b'Content-Disposition', raw), (b'Content-Range', b'bytes 0-7/8')]
    assert reply.head['content-disposition'] == 'inline; filename="Übung – Lösung.pdf"'
    assert 'set-cookie' not in reply.head


@pytest.mark.parametrize('body', [b'%PDF-1.5 no gzip', gzip.compress(b'%PDF-1.5')[:-12] + b'xxxxxxxxxxxx'])
def test_decoding_error_of_the_body_is_a_network_error(body):
    seen = []
    reply = _reply([(b'Content-Encoding', b'gzip')], body, diagnosis=seen.append)
    with pytest.raises(NetError) as caught:
        reply.content(1 << 20)
    assert caught.value.kind == 'net' and seen == ['decoding_error']
    assert net_class(httpx.DecodingError('x')) == 'decoding_error'
