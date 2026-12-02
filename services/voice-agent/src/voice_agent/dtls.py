"""Work around aiortc's DTLS handshake failure on OpenSSL 4.1 (cryptography >= 51).

Root cause: cryptography 51 bundles OpenSSL 4.1.1, which negotiates DTLS 1.3 and offers the
post-quantum X25519MLKEM768 key share. The first flight (ClientHello) is ~1650 bytes, but
aiortc's ``RTCDtlsTransport._write_ssl`` reads OpenSSL's output with ``bio_read(1500)`` and
sends that as one datagram, cutting a record in two. The handshake then hangs in
``connecting`` and the peer connection times out. Upstream: aiortc/aiortc#1525 (report) and
#1524 (fix: send whole records); the maintainer also saw DTLS 1.3 handshakes fail against
Firefox and floated capping to DTLS 1.2.

Fix: cap every aiortc DTLS context at DTLS 1.2. Browsers all speak it, it has no post-quantum
key share (the ClientHello is ~170 bytes, the largest flight ~780 bytes, well under 1500), and
inbound datagrams are untouched. aiortc's cipher list is already DTLS 1.2-only (ECDHE with
AES-GCM/ChaCha20), so nothing it offers is weakened; SRTP keys are exported the same way.

Remove this module (and its call in ``__main__``) once aiortc ships #1524 and ``pyproject.toml``
requires that release. The guard below already stops applying it from aiortc 1.18.
"""

from __future__ import annotations

from importlib.metadata import version

from aiortc.rtcdtlstransport import RTCCertificate
from loguru import logger

DTLS_1_2_VERSION = 0xFEFD  # pyOpenSSL has no named constant for it
FIXED_IN_AIORTC = (1, 18)  # first release assumed to contain the upstream fix (revisit)

_MARKER = "_voice_agent_dtls12_cap"


def _aiortc_version() -> tuple[int, ...]:
    parts = version("aiortc").split(".")
    return tuple(int(p) for p in parts[:2] if p.isdigit())


def apply_dtls_version_cap() -> bool:
    """Cap aiortc's DTLS contexts at 1.2. Idempotent; returns whether the cap is active."""
    original = RTCCertificate._create_ssl_context
    if getattr(original, _MARKER, False):
        return True
    if _aiortc_version() >= FIXED_IN_AIORTC:
        return False

    def create_ssl_context(self: RTCCertificate, *args, **kwargs):  # type: ignore[no-untyped-def]
        ctx = original(self, *args, **kwargs)
        ctx.set_max_proto_version(DTLS_1_2_VERSION)
        return ctx

    setattr(create_ssl_context, _MARKER, True)
    RTCCertificate._create_ssl_context = create_ssl_context  # type: ignore[method-assign]
    logger.info("aiortc DTLS capped at 1.2 (workaround for aiortc#1525)")
    return True
