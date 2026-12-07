"""df_packets.py - DF packet library, structure v0 (Python side, for the AoA team and tools).

Byte-for-byte the same wire format as include/df_packets.hpp (see DF_design/packets_v0.md):
    32-byte common header + payload, little-endian, packed, no padding.
    Frequencies f64 Hz, gain/threshold f32 dB, IQ complex64 (I, Q float32),
    antenna by antenna. "Null" AZ/EL/velocity = NaN.

Needs numpy (IQ is a numpy complex64 array of shape (n_ant, n_samples)).

    from df_packets import P4, encode, decode, Framer
    data = encode(P4(...), req_id=7, seq=1, time_ns=...)
    pkt = decode(data)              # -> Packet(hdr=Header, body=P4)
    framer = Framer()               # for TCP streams
    framer.push(sock.recv(65536))
    for pkt in framer: ...
"""
from __future__ import annotations

import math
import socket
import struct
from dataclasses import dataclass, field
from typing import Iterator, List, Optional, Union

import numpy as np

MAGIC = b"DFPK"
VERSION = 0
HEADER_SIZE = 32
MAX_PAYLOAD = 256 * 1024 * 1024   # same guard as the C++ side
MAX_ANTENNAS = 4                  # ant_mask bits 0..3 = antenna 1..4

TYPE_MODULE_REQUEST = 0x01
TYPE_P1 = 0x11
TYPE_P2 = 0x12
TYPE_P3 = 0x13
TYPE_P4 = 0x14
TYPE_CYCLE_START = 0x15
TYPE_NAMES = {TYPE_MODULE_REQUEST: "ModuleRequest", TYPE_P1: "P1", TYPE_P2: "P2",
              TYPE_P3: "P3", TYPE_P4: "P4", TYPE_CYCLE_START: "CycleStart"}

SRC_SCHEDULER, SRC_GNSS, SRC_TERRESTRIAL, SRC_AIRMARIN, SRC_DRONE = 0, 1, 2, 3, 4
SRC_RA, SRC_RADAR, SRC_IMSI, SRC_SATCOM = 5, 6, 7, 8
SRC_NAMES = ["scheduler", "gnss", "terrestrial", "AIRMARIN", "DRONE", "RA", "RADAR",
             "IMSI", "SATCOM"]

NULL = float("nan")

_HDR = struct.Struct("<4sHHIIQII")          # 32 bytes
_MODREQ = struct.Struct("<dBf")             # 13
_P1 = struct.Struct("<ddfHf")               # 26
_P2 = struct.Struct("<dBBBBdIf")            # 28 (+ IQ)
_P3 = struct.Struct("<dH")                  # 10 (+ 2 per source)
_P4 = struct.Struct("<dBHBBdIfff")          # 37 (+ IQ)
_CYC = struct.Struct("<IH")                 # 6 (+ 8 per frequency)
assert (_HDR.size, _MODREQ.size, _P1.size, _P2.size, _P3.size, _P4.size) == (32, 13, 26, 28, 10, 37)
assert _CYC.size == 6


class PacketError(ValueError):
    pass


def src_name(s: int) -> str:
    return SRC_NAMES[s] if 0 <= s < len(SRC_NAMES) else "unknown"


def is_null(v: float) -> bool:
    return math.isnan(v)


# ------------------------------------------------------------------ packets
@dataclass
class Header:
    version: int = VERSION
    type: int = TYPE_MODULE_REQUEST
    req_id: int = 0
    seq: int = 0
    time_ns: int = 0
    payload_len: int = 0
    reserved: int = 0


@dataclass
class ModuleRequest:
    """0x01 module -> Freq Scheduler. velocity = target velocity in m/s, NULL (NaN) if unknown."""
    cf_hz: float = 0.0
    src: int = 0
    velocity: float = NULL


@dataclass
class P1:
    """0x11 Freq Scheduler -> radio control."""
    cf_hz: float = 0.0
    bw_hz: float = 0.0
    gain_db: float = 0.0
    cycles: int = 0
    threshold_db: float = 0.0


def _empty_iq() -> np.ndarray:
    return np.zeros((0, 0), dtype=np.complex64)


@dataclass
class P2:
    """0x12 Freq Scheduler -> AoA, scanning period, one per cycle.
    iq: complex64 array, shape (n_ant, n_samples), rows in ant_mask order."""
    cf_hz: float = 0.0
    src: int = 0
    cycle: int = 0
    ant_mask: int = 0
    samp_rate_hz: float = 0.0
    velocity: float = NULL   # target velocity m/s from the module request; NaN = null
    iq: np.ndarray = field(default_factory=_empty_iq)

    @property
    def n_ant(self) -> int:
        return int(self.iq.shape[0])

    @property
    def n_samples(self) -> int:
        return int(self.iq.shape[1])


@dataclass
class P3:
    """0x13 AoA -> Freq Scheduler, end of the scanning period."""
    cf_hz: float = 0.0
    source_no: List[int] = field(default_factory=list)

    @property
    def n_sources(self) -> int:
        return len(self.source_no)


@dataclass
class P4:
    """0x14 tracking period. From the scheduler az/el are NaN (null); AoA fills them.
    iq: complex64 array, shape (n_ant, n_samples); n_samples may be 0 (no IQ)."""
    cf_hz: float = 0.0
    src: int = 0
    source_no: int = 0
    ant_mask: int = 0
    samp_rate_hz: float = 0.0
    velocity: float = NULL   # target velocity m/s from the module request; NaN = null
    az_deg: float = NULL
    el_deg: float = NULL
    iq: np.ndarray = field(default_factory=_empty_iq)

    @property
    def n_ant(self) -> int:
        return int(self.iq.shape[0])

    @property
    def n_samples(self) -> int:
        return int(self.iq.shape[1])


@dataclass
class CycleStart:
    """0x15 Freq Scheduler -> AoA before the first P2 of every cycle: the AoA starts fresh
    (IDs and frame counters cleared). cf_hz = the frequencies of this cycle, in scan order."""
    cycle_no: int = 0
    cf_hz: List[float] = field(default_factory=list)


Body = Union[ModuleRequest, P1, P2, P3, P4, CycleStart]


@dataclass
class Packet:
    hdr: Header
    body: Body


# ------------------------------------------------------------------ helpers
def _ant_count(mask: int) -> int:
    return bin(mask & 0xFF).count("1")


def _check_antennas(mask: int, n_ant: int, name: str) -> None:
    if mask >> MAX_ANTENNAS:
        raise PacketError(f"{name}: ant_mask uses bits above antenna 4")
    if _ant_count(mask) != n_ant:
        raise PacketError(f"{name}: n_ant does not match the bits set in ant_mask")


def _iq_bytes(iq: np.ndarray, mask: int, name: str) -> bytes:
    iq = np.asarray(iq)
    if iq.ndim != 2:
        raise PacketError(f"{name}: iq must be 2-D (n_ant, n_samples)")
    _check_antennas(mask, iq.shape[0], name)
    if iq.shape[0] * iq.shape[1] * 8 > MAX_PAYLOAD:
        raise PacketError(f"{name}: IQ larger than MAX_PAYLOAD")
    return np.ascontiguousarray(iq, dtype="<c8").tobytes()


def _header(ptype: int, payload: bytes, req_id: int, seq: int, time_ns: int) -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise PacketError("payload larger than MAX_PAYLOAD")
    return _HDR.pack(MAGIC, VERSION, ptype, req_id, seq, time_ns, len(payload), 0)


# ------------------------------------------------------------------ encode
def encode(body: Body, req_id: int = 0, seq: int = 0, time_ns: int = 0) -> bytes:
    """Packet -> bytes. Raises PacketError if the packet is not self-consistent."""
    if isinstance(body, ModuleRequest):
        t, payload = TYPE_MODULE_REQUEST, _MODREQ.pack(body.cf_hz, body.src, body.velocity)
    elif isinstance(body, P1):
        t, payload = TYPE_P1, _P1.pack(body.cf_hz, body.bw_hz, body.gain_db, body.cycles,
                                       body.threshold_db)
    elif isinstance(body, P2):
        iq = _iq_bytes(body.iq, body.ant_mask, "P2")
        t = TYPE_P2
        payload = _P2.pack(body.cf_hz, body.src, body.cycle, body.ant_mask, body.n_ant,
                           body.samp_rate_hz, body.n_samples, body.velocity) + iq
    elif isinstance(body, P3):
        if len(body.source_no) > 0xFFFF:
            raise PacketError("P3: more than 65535 sources")
        t = TYPE_P3
        payload = _P3.pack(body.cf_hz, len(body.source_no)) + \
            struct.pack(f"<{len(body.source_no)}H", *body.source_no)
    elif isinstance(body, P4):
        iq = _iq_bytes(body.iq, body.ant_mask, "P4")
        t = TYPE_P4
        payload = _P4.pack(body.cf_hz, body.src, body.source_no, body.ant_mask, body.n_ant,
                           body.samp_rate_hz, body.n_samples, body.velocity,
                           body.az_deg, body.el_deg) + iq
    elif isinstance(body, CycleStart):
        if len(body.cf_hz) > 0xFFFF:
            raise PacketError("CycleStart: more than 65535 frequencies")
        t = TYPE_CYCLE_START
        payload = _CYC.pack(body.cycle_no, len(body.cf_hz)) + struct.pack(f"<{len(body.cf_hz)}d", *body.cf_hz)
    else:
        raise PacketError(f"not a DF packet: {type(body).__name__}")
    return _header(t, payload, req_id, seq, time_ns) + payload


# ------------------------------------------------------------------ decode
def decode_header(data: bytes) -> Header:
    if len(data) < HEADER_SIZE:
        raise PacketError("buffer shorter than the 32-byte header")
    magic, ver, t, req_id, seq, time_ns, plen, res = _HDR.unpack_from(data, 0)
    if magic != MAGIC:
        raise PacketError('bad magic (expected "DFPK")')
    if ver != VERSION:
        raise PacketError(f"unsupported version {ver} (this library reads version {VERSION})")
    if t not in TYPE_NAMES:
        raise PacketError(f"unknown packet type {t}")
    if plen > MAX_PAYLOAD:
        raise PacketError("payload_len larger than MAX_PAYLOAD")
    return Header(ver, t, req_id, seq, time_ns, plen, res)


def _need(payload: memoryview, off: int, n: int, what: str) -> None:
    if len(payload) - off < n:
        raise PacketError(f"truncated packet while reading {what}")


def _read_iq(payload: memoryview, off: int, n_ant: int, n_samples: int, name: str) -> np.ndarray:
    if n_ant * n_samples * 8 > MAX_PAYLOAD:
        raise PacketError(f"{name}: IQ larger than MAX_PAYLOAD")
    _need(payload, off, n_ant * n_samples * 8, "IQ samples")
    iq = np.frombuffer(payload, dtype="<c8", count=n_ant * n_samples, offset=off)
    return iq.astype(np.complex64).reshape(n_ant, n_samples)   # own copy, native order


def decode(data: bytes) -> Packet:
    """bytes (exactly one packet) -> Packet. Bytes after the known fields are skipped."""
    hdr = decode_header(data)
    if len(data) != HEADER_SIZE + hdr.payload_len:
        raise PacketError(f"buffer size {len(data)} != 32 + payload_len {hdr.payload_len}")
    pl = memoryview(data)[HEADER_SIZE:]
    t = hdr.type
    if t == TYPE_MODULE_REQUEST:
        _need(pl, 0, _MODREQ.size, "ModuleRequest")
        body: Body = ModuleRequest(*_MODREQ.unpack_from(pl, 0))
    elif t == TYPE_P1:
        _need(pl, 0, _P1.size, "P1")
        body = P1(*_P1.unpack_from(pl, 0))
    elif t == TYPE_P2:
        _need(pl, 0, _P2.size, "P2")
        cf, src, cyc, mask, n_ant, sr, ns, vel = _P2.unpack_from(pl, 0)
        _check_antennas(mask, n_ant, "P2")
        body = P2(cf, src, cyc, mask, sr, vel, _read_iq(pl, _P2.size, n_ant, ns, "P2"))
    elif t == TYPE_P3:
        _need(pl, 0, _P3.size, "P3")
        cf, n = _P3.unpack_from(pl, 0)
        _need(pl, _P3.size, 2 * n, "P3 source numbers")
        body = P3(cf, list(struct.unpack_from(f"<{n}H", pl, _P3.size)))
    elif t == TYPE_P4:
        _need(pl, 0, _P4.size, "P4")
        cf, src, sno, mask, n_ant, sr, ns, vel, az, el = _P4.unpack_from(pl, 0)
        _check_antennas(mask, n_ant, "P4")
        body = P4(cf, src, sno, mask, sr, vel, az, el, _read_iq(pl, _P4.size, n_ant, ns, "P4"))
    else:  # TYPE_CYCLE_START
        _need(pl, 0, _CYC.size, "CycleStart")
        cno, nf = _CYC.unpack_from(pl, 0)
        _need(pl, _CYC.size, 8 * nf, "CycleStart frequencies")
        body = CycleStart(cno, list(struct.unpack_from(f"<{nf}d", pl, _CYC.size)))
    return Packet(hdr, body)


# ------------------------------------------------------------------ stream framing
class Framer:
    """TCP gives a byte stream: push() what recv() returned, iterate for complete packets.
    A corrupt header raises PacketError - close the connection (no safe resync)."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def push(self, data: bytes) -> None:
        self._buf += data

    def next(self) -> Optional[Packet]:
        if len(self._buf) < HEADER_SIZE:
            return None
        hdr = decode_header(bytes(self._buf[:HEADER_SIZE]))
        total = HEADER_SIZE + hdr.payload_len
        if len(self._buf) < total:
            return None
        pkt = decode(bytes(self._buf[:total]))
        del self._buf[:total]
        return pkt

    def __iter__(self) -> Iterator[Packet]:
        while True:
            pkt = self.next()
            if pkt is None:
                return
            yield pkt

    @property
    def buffered(self) -> int:
        return len(self._buf)


def recv_packet(sock: socket.socket) -> Optional[Packet]:
    """Blocking read of exactly one packet from a socket. None if the peer closed cleanly."""
    def read_exact(n: int) -> Optional[bytes]:
        buf = bytearray()
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                if buf:
                    raise PacketError("connection closed in the middle of a packet")
                return None
            buf += chunk
        return bytes(buf)

    head = read_exact(HEADER_SIZE)
    if head is None:
        return None
    hdr = decode_header(head)
    rest = read_exact(hdr.payload_len) if hdr.payload_len else b""
    if rest is None:
        raise PacketError("connection closed in the middle of a packet")
    return decode(head + rest)


def send_packet(sock: socket.socket, body: Body, req_id: int = 0, seq: int = 0,
                time_ns: int = 0) -> None:
    sock.sendall(encode(body, req_id, seq, time_ns))
