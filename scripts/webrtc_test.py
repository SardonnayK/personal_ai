# /// script
# requires-python = ">=3.11"
# dependencies = ["aiortc==1.17.0", "numpy"]
# ///
"""Real WebRTC handshake against the voice agent, from the host (stands in for the browser).

Does what Pipecat's prebuilt client does: POST /start, take the returned ICE config (TURN,
relay policy), POST the offer to /sessions/<id>/api/offer, send a few seconds of audio, and
wait for the bot's greeting. PASS = ICE connected, peer connection connected, >=1 inbound
audio frame. Prints the selected candidate pair (expected: relay).

Usage: uv run scripts/webrtc_test.py [base_url]    (default http://127.0.0.1:7860)
"""

import asyncio
import json
import sys
import urllib.request
from fractions import Fraction
from urllib.parse import urlsplit, urlunsplit

import numpy as np
from aiortc import (
    MediaStreamTrack,
    RTCConfiguration,
    RTCIceServer,
    RTCPeerConnection,
    RTCSessionDescription,
)
from av import AudioFrame

import logging, os
if os.environ.get("WEBRTC_DEBUG"):
    logging.basicConfig(level=logging.DEBUG)
# aiortc reads its DTLS output with bio_read(1500), which splits any larger datagram (e.g. the
# OpenSSL 4.x post-quantum ClientHello/ServerHello flights) and breaks the handshake. A real
# browser has no such limit, so this stand-in client lifts it too.
import OpenSSL.SSL as _ossl

_bio_read = _ossl.Connection.bio_read
_ossl.Connection.bio_read = lambda self, bufsiz: _bio_read(self, 65535)

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:7860").rstrip("/")
CONNECT_TIMEOUT = 30
GREETING_TIMEOUT = 60
SEND_SECONDS = 4
RATE = 48000
SAMPLES = RATE // 50  # 20 ms frames


def post_json(url: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url, json.dumps(payload).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


class Tone(MediaStreamTrack):
    """440 Hz sine, paced in real time, for SEND_SECONDS then silence."""

    kind = "audio"

    def __init__(self) -> None:
        super().__init__()
        self.n = 0
        self.t0: float | None = None

    async def recv(self) -> AudioFrame:
        loop = asyncio.get_running_loop()
        if self.t0 is None:
            self.t0 = loop.time()
        await asyncio.sleep(max(0.0, self.t0 + self.n * SAMPLES / RATE - loop.time()))
        t = (np.arange(SAMPLES) + self.n * SAMPLES) / RATE
        amp = 8000 if self.n * SAMPLES / RATE < SEND_SECONDS else 0
        pcm = (amp * np.sin(2 * np.pi * 440 * t)).astype(np.int16).reshape(1, -1)
        frame = AudioFrame.from_ndarray(pcm, format="s16", layout="mono")
        frame.sample_rate = RATE
        frame.pts = self.n * SAMPLES
        frame.time_base = Fraction(1, RATE)
        self.n += 1
        return frame


def browser_resolve(url: str) -> str:
    """A browser resolves *.localhost to loopback (RFC 6761); this glibc may give ::1 only."""
    scheme, _, rest = url.partition(":")
    host, sep, tail = rest.partition(":")
    if host.endswith(".localhost"):
        return f"{scheme}:127.0.0.1{sep}{tail}"
    return url


async def main() -> int:
    start = await asyncio.to_thread(
        post_json, f"{BASE}/start", {"enableDefaultIceServers": True, "transport": "webrtc"}
    )
    servers = start["iceConfig"]["iceServers"]
    print("ICE config from /start:", [s["urls"] for s in servers])
    ice = []
    for s in servers:
        urls = [s["urls"]] if isinstance(s["urls"], str) else s["urls"]
        ice.append(
            RTCIceServer(
                urls=[browser_resolve(u) for u in urls],
                username=s.get("username"),
                credential=s.get("credential"),
            )
        )
    assert any(u.startswith("turn") for i in ice for u in i.urls), "no TURN entry returned"

    from aiortc import RTCIceTransportPolicy

    pc = RTCPeerConnection(
        RTCConfiguration(iceServers=ice, iceTransportPolicy=RTCIceTransportPolicy("relay"))
    )
    ice_connected = asyncio.Event()
    pc_connected = asyncio.Event()
    frames = 0
    got_frame = asyncio.Event()

    @pc.on("iceconnectionstatechange")
    async def _ice() -> None:
        print("iceConnectionState:", pc.iceConnectionState)
        if pc.iceConnectionState in ("connected", "completed"):
            ice_connected.set()

    @pc.on("connectionstatechange")
    async def _conn() -> None:
        print("connectionState:", pc.connectionState)
        if pc.connectionState == "connected":
            pc_connected.set()

    async def drain(track: MediaStreamTrack) -> None:
        nonlocal frames
        try:
            while True:
                await track.recv()
                frames += 1
                got_frame.set()
        except Exception:  # track ended
            pass

    drains: list[asyncio.Task] = []

    @pc.on("track")
    def _track(track: MediaStreamTrack) -> None:
        print("inbound track:", track.kind)
        if track.kind == "audio":
            drains.append(asyncio.create_task(drain(track)))

    pc.addTrack(Tone())
    await pc.setLocalDescription(await pc.createOffer())  # aiortc gathers all candidates here
    cands = [ln for ln in pc.localDescription.sdp.splitlines() if ln.startswith("a=candidate")]
    print("local candidates:", [c.split()[7] for c in cands])
    answer = await asyncio.to_thread(
        post_json,
        f"{BASE}/sessions/{start['sessionId']}/api/offer",
        {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type},
    )
    print(
        "remote candidates:",
        [ln.split()[7] for ln in answer["sdp"].splitlines() if ln.startswith("a=candidate")],
    )
    await pc.setRemoteDescription(RTCSessionDescription(answer["sdp"], answer["type"]))

    ok = True
    try:
        await asyncio.wait_for(ice_connected.wait(), CONNECT_TIMEOUT)
        await asyncio.wait_for(pc_connected.wait(), CONNECT_TIMEOUT)
    except asyncio.TimeoutError:
        ok = False
        print(f"FAIL: not connected within {CONNECT_TIMEOUT}s")
        for t in pc.getTransceivers():
            print("dtls state:", t.receiver.transport.state, "ice:", t.receiver.transport.transport.state)
    if ok:
        pair = None
        for t in pc.getTransceivers():
            conn = t.receiver.transport.transport._connection
            pair = conn._nominated.get(1) if hasattr(conn, "_nominated") else None
            if pair:
                break
        if pair:
            print(
                "selected pair: local",
                pair.local_candidate.type,
                pair.local_candidate.host, pair.local_candidate.port,
                "<-> remote",
                pair.remote_candidate.type,
                pair.remote_candidate.host, pair.remote_candidate.port,
            )
        else:
            print("selected pair: (could not read from aioice)")
        try:
            await asyncio.wait_for(got_frame.wait(), GREETING_TIMEOUT)
        except asyncio.TimeoutError:
            ok = False
            print(f"FAIL: no inbound audio frame within {GREETING_TIMEOUT}s")
        else:
            await asyncio.sleep(3)  # let a little more of the greeting arrive
    print(f"inbound audio frames: {frames}")
    await pc.close()
    for d in drains:
        d.cancel()
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


sys.exit(asyncio.run(main()))
