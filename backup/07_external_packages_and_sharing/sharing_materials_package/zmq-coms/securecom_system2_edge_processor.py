#!/usr/bin/env python3
"""
securecom_system2_edge_processor.py
===================================
System 2: High-Speed Edge Computing Processor Node
--------------------------------------------------
Optimized for instant low-latency processing on PC 2 over Ethernet:
 - Uses RCVHWM = 1 and SNDHWM = 1 to prevent queue buildup (100% compatible with multipart ZMQ messages).
 - Fast 10 ms socket polling loop.

Usage:
  python3 securecom_system2_edge_processor.py --pc1_ip 192.168.10.1 --bind_ip 0.0.0.0

Author: Shankar (AVGARDE SYSTEMS SecureCOM)
"""

import sys
import time
import json
import argparse
import threading
import logging
import zmq

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("SYSTEM_2_HIGHSPEED")


class System2HighSpeedEdgeProcessor:
    def __init__(self, pc1_ip: str, bind_ip: str):
        self.context = zmq.Context()
        self.pc1_ip = pc1_ip
        self.bind_ip = bind_ip

        # Publisher Sockets with SNDHWM = 1
        self.pub_sys3_2g4 = self.context.socket(zmq.PUB)
        self.pub_sys3_2g4.setsockopt(zmq.SNDHWM, 1)
        self.pub_sys3_2g4.bind(f"tcp://{bind_ip}:5558")

        self.pub_sys3_5g1 = self.context.socket(zmq.PUB)
        self.pub_sys3_5g1.setsockopt(zmq.SNDHWM, 1)
        self.pub_sys3_5g1.bind(f"tcp://{bind_ip}:5559")

        self.pub_sys3_5g8 = self.context.socket(zmq.PUB)
        self.pub_sys3_5g8.setsockopt(zmq.SNDHWM, 1)
        self.pub_sys3_5g8.bind(f"tcp://{bind_ip}:5560")

        self.running = False

    def start(self):
        self.running = True
        log.info(f"SYSTEM 2 High-Speed Active on PC 2 (Connecting to PC 1 IP: {self.pc1_ip}, Binding IP: {self.bind_ip})")
        log.info(f" -> Sub 1 from PC 1 tcp://{self.pc1_ip}:5555 -> Amp x2, DOA /2 -> Pub tcp://{self.bind_ip}:5558")
        log.info(f" -> Sub 2 from PC 1 tcp://{self.pc1_ip}:5556 -> Amp x3, DOA /2 -> Pub tcp://{self.bind_ip}:5559")
        log.info(f" -> Sub 3 from PC 1 tcp://{self.pc1_ip}:5557 -> Amp x4, DOA /2 -> Pub tcp://{self.bind_ip}:5560")

        threading.Thread(target=self._subscriber_worker, args=(f"tcp://{self.pc1_ip}:5555", 2.0, self.pub_sys3_2g4, "2.4GHz"), daemon=True).start()
        threading.Thread(target=self._subscriber_worker, args=(f"tcp://{self.pc1_ip}:5556", 3.0, self.pub_sys3_5g1, "5.1GHz"), daemon=True).start()
        threading.Thread(target=self._subscriber_worker, args=(f"tcp://{self.pc1_ip}:5557", 4.0, self.pub_sys3_5g8, "5.8GHz"), daemon=True).start()

        while self.running:
            time.sleep(1.0)

    def _subscriber_worker(self, sys1_endpoint: str, amp_multiplier: float, sys3_pub: zmq.Socket, band_name: str):
        sub_sock = self.context.socket(zmq.SUB)
        sub_sock.setsockopt(zmq.RCVHWM, 1)
        sub_sock.connect(sys1_endpoint)
        sub_sock.setsockopt(zmq.SUBSCRIBE, b"")

        poller = zmq.Poller()
        poller.register(sub_sock, zmq.POLLIN)

        while self.running:
            socks = dict(poller.poll(10))
            if sub_sock in socks:
                try:
                    frames = sub_sock.recv_multipart()
                    topic = frames[0].decode('utf-8')
                    payload = json.loads(frames[1].decode('utf-8'))

                    orig_amp = payload.get("amplitude", 1.0)
                    orig_az  = payload.get("azimuth", 0.0)
                    orig_el  = payload.get("elevation", 0.0)

                    payload["amplitude"] = orig_amp * amp_multiplier
                    payload["azimuth"]   = orig_az / 2.0
                    payload["elevation"] = orig_el / 2.0
                    payload["processed_by"] = f"SYSTEM_2_PC2_{self.bind_ip}"

                    out_topic = f"updated.{topic}".encode('utf-8')
                    out_bytes = json.dumps(payload).encode('utf-8')

                    sys3_pub.send_multipart([out_topic, out_bytes])

                except Exception as e:
                    log.error(f"Error in System 2 {band_name} worker: {e}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pc1_ip", type=str, default="127.0.0.1", help="IP address of PC 1 running System 1")
    parser.add_argument("--bind_ip", type=str, default="0.0.0.0", help="IP address to bind ZMQ publisher sockets on PC 2")
    args = parser.parse_args()

    node = System2HighSpeedEdgeProcessor(args.pc1_ip, args.bind_ip)
    try:
        node.start()
    except KeyboardInterrupt:
        node.running = False
