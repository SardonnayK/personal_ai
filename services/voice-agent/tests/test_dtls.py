"""DTLS workaround: a real aiortc handshake must complete with every flight under 1500 bytes."""

import asyncio

import OpenSSL.SSL as ossl
import pytest
from aiortc import RTCPeerConnection
from aiortc.rtcdtlstransport import RTCCertificate

from voice_agent import dtls


@pytest.fixture
def flights(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record the size of each flight aiortc's DTLS transport writes (reads whole)."""
    monkeypatch.setattr(RTCCertificate, "_create_ssl_context", RTCCertificate._create_ssl_context)
    original = ossl.Connection.bio_read
    sizes: list[int] = []

    def bio_read(self: ossl.Connection, bufsiz: int) -> bytes:
        data = original(self, 65535)  # unlimited, so an oversized flight is visible
        if data:
            sizes.append(len(data))
        return data

    monkeypatch.setattr(ossl.Connection, "bio_read", bio_read)
    return sizes


async def handshake() -> bool:
    a, b = RTCPeerConnection(), RTCPeerConnection()
    opened = asyncio.Event()
    a.createDataChannel("x").on("open", opened.set)
    try:
        await a.setLocalDescription(await a.createOffer())
        await b.setRemoteDescription(a.localDescription)
        await b.setLocalDescription(await b.createAnswer())
        await a.setRemoteDescription(b.localDescription)
        await asyncio.wait_for(opened.wait(), 10)
        return True
    except TimeoutError:
        return False
    finally:
        await asyncio.gather(a.close(), b.close())


def test_cap_is_idempotent_and_marks_the_hook(flights: list[int]) -> None:
    assert dtls.apply_dtls_version_cap() is True
    hook = RTCCertificate._create_ssl_context
    assert dtls.apply_dtls_version_cap() is True
    assert RTCCertificate._create_ssl_context is hook


def test_cap_skipped_once_upstream_is_fixed(
    flights: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dtls, "FIXED_IN_AIORTC", (0, 0))
    assert dtls.apply_dtls_version_cap() is False


async def test_handshake_flights_fit_in_one_datagram(flights: list[int]) -> None:
    dtls.apply_dtls_version_cap()
    assert await handshake()
    assert flights
    assert max(flights) <= 1500, flights  # DTLS 1.3 + PQ key share would give ~1656 / 2160
