"""
data_models.py
==============
Shared topic constants and dataclasses used across all pipeline nodes.
All payloads are serialized as JSON over ZMQ.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any, List, Optional

# ── ZMQ Topic Strings ────────────────────────────────────────────────────────
# Core 4 topics (CE1 -> CE2, and CE2 -> Console)
TOPIC_IQ_RAW = "IQ_RAW"
TOPIC_FREQ = "FREQ"
TOPIC_FFT = "FFT"
TOPIC_AOA = "AOA"

# Additional decoded/auxiliary topics
TOPIC_TR_DECODED = "TR_DECODED"
TOPIC_ADSB_AIS = "ADSB_AIS"
TOPIC_GNSS = "GNSS"
TOPIC_ENROLLMENT = "ENROLLMENT"
TOPIC_AI_RESULT = "AI_RESULT"
TOPIC_DRONE = "DRONE"

# Config topics (CE2 -> CE1 via DEALER/ROUTER)
TOPIC_HW_CONFIG = "HW_CONFIG"
TOPIC_AOA_REG_TRDE = "AOA_REG_TRDE"
TOPIC_AOA_REG_GNSS = "AOA_REG_GNSS"
TOPIC_AOA_SOFT_THRESHOLD = "AOA_SOFT_THRESHOLD"

# Config topics (Console -> CE2 via DEALER/ROUTER)
TOPIC_SW_THRESHOLD = "SW_THRESHOLD"
TOPIC_RECONFIG = "RECONFIG"

# ACK
TOPIC_ACK = "ACK"


# ── Channel Definitions ──────────────────────────────────────────────────────
CHANNELS_SPEC = {
    1: {
        "channel_id": 1,
        "name": "CH1-2.4G",
        "center_freq_hz": 2.4e9,       # 2.4 GHz
        "sinetone_hz": 1.0e3,          # 1 kHz
        "initial_azimuth": 20.0,       # 20 deg
        "initial_elevation": 30.0,     # 30 deg
        "freq_multiplier": 5.0,        # x5 in CE2 -> 12.0 GHz
        "spatial_shift_az": -5.0,      # -5 deg in CE2
        "spatial_shift_el": -5.0,      # -5 deg in CE2
    },
    2: {
        "channel_id": 2,
        "name": "CH2-5.1G",
        "center_freq_hz": 5.1e9,       # 5.1 GHz
        "sinetone_hz": 10.0e3,         # 10 kHz
        "initial_azimuth": 40.0,       # 40 deg
        "initial_elevation": 50.0,     # 50 deg
        "freq_multiplier": 10.0,       # x10 in CE2 -> 51.0 GHz
        "spatial_shift_az": -10.0,     # -10 deg in CE2
        "spatial_shift_el": -10.0,     # -10 deg in CE2
    },
    3: {
        "channel_id": 3,
        "name": "CH3-5.8G",
        "center_freq_hz": 5.8e9,       # 5.8 GHz
        "sinetone_hz": 100.0e3,        # 100 kHz
        "initial_azimuth": 50.0,       # 50 deg
        "initial_elevation": 70.0,     # 70 deg
        "freq_multiplier": 20.0,       # x20 in CE2 -> 116.0 GHz
        "spatial_shift_az": -20.0,     # -20 deg in CE2
        "spatial_shift_el": -20.0,     # -20 deg in CE2
    },
}


# ── Core 4 Dataclasses ───────────────────────────────────────────────────────

@dataclass
class IQSample:
    """1024-point complex baseband IQ sample burst with tone."""
    timestamp: float = field(default_factory=time.time)
    channel_id: int = 1
    freq_hz: float = 2.4e9
    tone_hz: float = 1e3
    sample_rate: int = 1_000_000
    i_data: List[float] = field(default_factory=list)  # 1024 points
    q_data: List[float] = field(default_factory=list)  # 1024 points


@dataclass
class FreqInfo:
    """Frequency and sinetone metadata."""
    timestamp: float = field(default_factory=time.time)
    channel_id: int = 1
    freq_hz: float = 2.4e9
    tone_hz: float = 1e3
    label: str = "2.4 GHz + 1 kHz tone"
    # CE2 populated fields
    multiplied_freq_hz: Optional[float] = None
    freq_multiplier: Optional[float] = None


@dataclass
class FFTResult:
    """1024-point FFT magnitude spectrum."""
    timestamp: float = field(default_factory=time.time)
    channel_id: int = 1
    freq_hz: float = 2.4e9
    tone_hz: float = 1e3
    magnitudes: List[float] = field(default_factory=list)  # 1024 points
    bin_width_hz: float = 976.56
    peak_bin: int = 0
    peak_freq_hz: float = 1000.0


@dataclass
class AOAResult:
    """Angle-of-arrival (Spatial: Azimuth and Elevation)."""
    timestamp: float = field(default_factory=time.time)
    channel_id: int = 1
    freq_hz: float = 2.4e9
    azimuth_deg: float = 20.0
    elevation_deg: float = 30.0
    confidence: float = 1.0
    # CE2 populated shifted fields
    shifted_azimuth_deg: Optional[float] = None
    shifted_elevation_deg: Optional[float] = None
    spatial_shift: Optional[float] = None


# ── Serialisation Helpers ────────────────────────────────────────────────────

def encode_message(topic: str, payload) -> List[bytes]:
    """Encode a topic + dataclass payload into a ZMQ multipart message."""
    data = asdict(payload) if hasattr(payload, "__dataclass_fields__") else payload
    return [topic.encode("utf-8"), json.dumps(data).encode("utf-8")]


def decode_message(frames: List[bytes]) -> tuple[str, dict]:
    """Decode a ZMQ multipart message into (topic, payload_dict)."""
    topic = frames[0].decode("utf-8")
    payload = json.loads(frames[1].decode("utf-8"))
    return topic, payload
