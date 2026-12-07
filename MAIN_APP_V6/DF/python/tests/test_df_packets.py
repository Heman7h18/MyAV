"""Unit tests for python/df_packets.py (mirrors tests/test_packets.cpp)."""
import math
import struct
import unittest

import numpy as np

from sample_set import sample_set
import df_packets as dp


def same_body(a, b):
    if type(a) is not type(b):
        return False
    for k, v in vars(a).items():
        w = getattr(b, k)
        if isinstance(v, np.ndarray):
            if v.shape != w.shape or not np.array_equal(v, w):
                return False
        elif isinstance(v, float) and math.isnan(v):
            if not math.isnan(w):
                return False
        elif v != w:
            return False
    return True


class TestPackets(unittest.TestCase):
    def test_header_layout(self):
        b = dp.encode(dp.P1(cf_hz=1.0, cycles=3), 0x11223344, 0x55667788, 0x0102030405060708)
        self.assertEqual(len(b), 32 + 26)
        self.assertEqual(b[:4], b"DFPK")
        self.assertEqual(b[4:8], bytes([0, 0, 0x11, 0]))
        self.assertEqual(b[8:12], bytes([0x44, 0x33, 0x22, 0x11]))
        self.assertEqual(b[12:16], bytes([0x88, 0x77, 0x66, 0x55]))
        self.assertEqual(b[16:24], bytes(range(8, 0, -1)))
        self.assertEqual(b[24:32], bytes([26, 0, 0, 0, 0, 0, 0, 0]))
        self.assertEqual(b[32 + 20:32 + 22], bytes([3, 0]))

    def test_round_trip(self):
        for name, body, (r, s, t) in sample_set():
            with self.subTest(name):
                data = dp.encode(body, r, s, t)
                p = dp.decode(data)
                self.assertTrue(same_body(body, p.body))
                self.assertEqual((p.hdr.req_id, p.hdr.seq, p.hdr.time_ns), (r, s, t))
                self.assertEqual(p.hdr.payload_len, len(data) - 32)
                self.assertEqual(dp.encode(p.body, r, s, t), data)

    def test_sizes(self):
        sizes = {n: len(dp.encode(b)) - 32 for n, b, _ in sample_set()}
        self.assertEqual(sizes, {"modreq": 13, "p1": 26, "p2": 28 + 120, "p3": 18,
                                 "p3_empty": 10, "p4_null": 37 + 128, "p4_filled": 37,
                                 "modreq_null": 13, "cycle": 6 + 16, "cycle_empty": 6})

    def test_request_velocity(self):
        p = dp.decode(dp.encode(dp.ModuleRequest(2.4e9, dp.SRC_DRONE))).body
        self.assertTrue(dp.is_null(p.velocity))            # default: null
        p = dp.decode(dp.encode(dp.ModuleRequest(2.4e9, dp.SRC_DRONE, 0.0))).body
        self.assertEqual(p.velocity, 0.0)                    # 0 m/s is real, not null
        p = dp.decode(dp.encode(dp.ModuleRequest(2.4e9, dp.SRC_DRONE, -340.25))).body
        self.assertEqual(p.velocity, -340.25)
        b = bytearray(dp.encode(dp.ModuleRequest(2.4e9, dp.SRC_DRONE, 1.0))[:32 + 9])
        b[24] = 9                                            # old request without velocity
        with self.assertRaises(dp.PacketError):
            dp.decode(bytes(b))

    def test_null_az_el(self):
        p = dp.decode(dp.encode(dp.P4())).body
        self.assertTrue(dp.is_null(p.az_deg) and dp.is_null(p.el_deg))
        p = dp.decode(dp.encode(dp.P4(az_deg=0.0))).body
        self.assertEqual(p.az_deg, 0.0)
        self.assertTrue(dp.is_null(p.el_deg))

    def test_errors(self):
        good = bytearray(dp.encode(sample_set()[2][1], 1, 1, 1))   # P2, mask 0b1011
        cases = {
            "magic": (0, ord("X")), "version": (4, 1), "type": (6, 0x16),
            "n_ant": (32 + 11, 4), "mask bit 5": (32 + 10, 0x1B), "n_samples": (32 + 20, 6),
        }
        for what, (off, val) in cases.items():
            with self.subTest(what):
                bad = bytearray(good)
                bad[off] = val
                with self.assertRaises(dp.PacketError):
                    dp.decode(bytes(bad))
        with self.assertRaises(dp.PacketError):
            dp.decode(bytes(good[:20]))
        with self.assertRaises(dp.PacketError):
            dp.decode(bytes(good[:-1]))
        with self.assertRaises(dp.PacketError):
            dp.decode(bytes(good) + b"\0")
        bad = bytearray(good)
        bad[24:28] = struct.pack("<I", 512 * 1024 * 1024)
        with self.assertRaises(dp.PacketError):
            dp.decode_header(bytes(bad))
        b3 = bytearray(dp.encode(dp.P3(0, [1, 2])))
        b3[32 + 8] = 3
        with self.assertRaises(dp.PacketError):
            dp.decode(bytes(b3))
        with self.assertRaises(dp.PacketError):        # 2 IQ rows but mask says 3 antennas
            dp.encode(dp.P2(ant_mask=0b111, iq=np.zeros((2, 4), np.complex64)))
        with self.assertRaises(dp.PacketError):        # antenna 5
            dp.encode(dp.P4(ant_mask=0x10, iq=np.zeros((1, 0), np.complex64)))
        with self.assertRaises(dp.PacketError):        # 1-D IQ
            dp.encode(dp.P2(ant_mask=1, iq=np.zeros(4, np.complex64)))

    def test_forward_compat(self):
        for name, body, hdr in sample_set():
            with self.subTest(name):
                b = bytearray(dp.encode(body, *hdr)) + b"\xAA\xBB\xCC\xDD\xEE\xFF"
                b[24:28] = struct.pack("<I", len(b) - 32)
                self.assertTrue(same_body(dp.decode(bytes(b)).body, body))

    def test_framer(self):
        stream = b"".join(dp.encode(b, *h) for _ in range(3) for _, b, h in sample_set())
        rng = np.random.default_rng(7)
        for step in ("one byte", "random"):
            f, got, pos = dp.Framer(), [], 0
            while pos < len(stream):
                n = 1 if step == "one byte" else int(rng.integers(1, 300))
                f.push(stream[pos:pos + n])
                pos += n
                got.extend(f)
            self.assertEqual(len(got), 3 * len(sample_set()))
            self.assertEqual(f.buffered, 0)
            exp = [b for _ in range(3) for _, b, _ in sample_set()]
            self.assertTrue(all(same_body(g.body, e) for g, e in zip(got, exp)))
        f = dp.Framer()
        f.push(b"JUNK" + bytes(36))
        with self.assertRaises(dp.PacketError):
            f.next()

    def test_socket(self):
        import socket
        a, b = socket.socketpair()
        with a, b:
            for _, body, h in sample_set():
                dp.send_packet(a, body, *h)
            a.shutdown(socket.SHUT_WR)
            got = []
            while (p := dp.recv_packet(b)) is not None:
                got.append(p)
        self.assertEqual(len(got), len(sample_set()))
        self.assertTrue(all(same_body(g.body, s[1]) for g, s in zip(got, sample_set())))

    def test_large_iq(self):
        rng = np.random.default_rng(1)
        iq = (rng.standard_normal((4, 1 << 20)) + 1j * rng.standard_normal((4, 1 << 20))
              ).astype(np.complex64)
        p = dp.decode(dp.encode(dp.P2(ant_mask=0xF, samp_rate_hz=10e6, cycle=1, iq=iq))).body
        self.assertTrue(np.array_equal(p.iq, iq))
        self.assertEqual(p.iq.dtype, np.complex64)


if __name__ == "__main__":
    unittest.main()
