"""The same fixed packets as tests/sample_set.hpp (C++). Bytes must match exactly."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from df_packets import CycleStart, ModuleRequest, P1, P2, P3, P4, SRC_DRONE, SRC_TERRESTRIAL  # noqa: E402


def sample_set():
    """[(name, body, (req_id, seq, time_ns))]"""
    p2_iq = np.array([[complex(a * 100 + k, -(a * 100 + k) - 0.5) for k in range(5)]
                      for a in range(3)], dtype=np.complex64)
    p4_iq = np.array([[complex(a * 10 + k, k) for k in range(4)] for a in range(4)],
                     dtype=np.complex64)
    return [
        ("modreq", ModuleRequest(2.437e9, SRC_DRONE, 27.5), (0, 1, 1000)),
        ("p1", P1(2.437e9, 5e6, 30.5, 3, 10.25), (42, 2, 2000)),
        ("p2", P2(2.437e9, SRC_DRONE, 2, 0b1011, 6.25e6, 12.5, p2_iq),
         (42, 3, 1234567890123456789)),
        ("p3", P3(2.437e9, [1, 2, 3, 7]), (42, 4, 4000)),
        ("p3_empty", P3(915e6, []), (43, 5, 4500)),
        ("p4_null", P4(2.437e9, SRC_DRONE, 2, 0xF, 6.25e6, -3.75, iq=p4_iq), (42, 6, 5000)),
        ("p4_filled", P4(2.437e9, SRC_DRONE, 2, 0xF, 6.25e6, -3.75, 123.5, 7.25,
                         np.zeros((4, 0), np.complex64)), (42, 7, 6000)),
        ("modreq_null", ModuleRequest(915e6, SRC_TERRESTRIAL), (0, 8, 7000)),   # velocity null
        ("cycle", CycleStart(7, [3.1e9, 4.1e9]), (0, 9, 8000)),
        ("cycle_empty", CycleStart(), (0, 10, 9000)),
    ]
