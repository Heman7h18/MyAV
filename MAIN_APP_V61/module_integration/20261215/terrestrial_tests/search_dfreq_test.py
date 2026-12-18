import json, socket, struct, subprocess, threading, time, zmq, os
ctx = zmq.Context(); reqs = []
rep = ctx.socket(zmq.REP); rep.bind("tcp://127.0.0.1:15561")
pub = ctx.socket(zmq.PUB); pub.bind("tcp://127.0.0.1:15560")
def rep_loop():
    rep.recv(); rep.send_string(json.dumps({"bands": [{"key": "dmr", "freq_mhz": 446.118528}, {"key": "p25", "freq_mhz": 450.09375}]}))
threading.Thread(target=rep_loop, daemon=True).start()
srv = socket.create_server(("127.0.0.1", 15811))
def gate():
    c, _ = srv.accept(); b = b""
    while True:
        d = c.recv(65536)
        if not d: return
        b += d
        while len(b) >= 32:
            plen = struct.unpack("<I", b[24:28])[0]
            if len(b) < 32 + plen: break
            reqs.append(round(struct.unpack("<d", b[32:40])[0])); b = b[32 + plen:]
threading.Thread(target=gate, daemon=True).start()
exe = os.path.expanduser("~/MAIN_APP_V61/modules/terrestrial/backend/build/terr_df_request/terr_df_request")
p = subprocess.Popen([exe, "--bands", "dmr", "--bridge", "tcp://127.0.0.1:15560", "--bridge-rep", "tcp://127.0.0.1:15561", "--df", "127.0.0.1:15811",
                      "--core", "127.0.0.1:15310", "--gap", "0"], stdout=open("search_dfreq.log", "w"), stderr=subprocess.STDOUT)
time.sleep(3)
def ev(d): pub.send_multipart([b"terr/scan/decode", json.dumps(d).encode()]); time.sleep(0.3)
ev({"type": "lock", "lock_id": 1, "hit_hz": 446108419.0})
ev({"type": "sync", "lock_id": 1, "protocol": "DMR", "hit_hz": 446108419.0, "freq_hz": 446108495.0})
ev({"type": "sync", "lock_id": 1, "protocol": "DMR", "hit_hz": 446108419.0, "freq_hz": 446108495.0})
ev({"type": "sync", "lock_id": 2, "protocol": "Analog FM", "hit_hz": 446200000.0})
ev({"type": "sync", "lock_id": 3, "protocol": "DMR", "hit_hz": 446156250.0})
ev({"type": "sync", "lock_id": 4, "protocol": "P25 Phase 1", "hit_hz": 450093750.0})
time.sleep(1.5); p.terminate(); p.wait()
print("requests at the gate:", reqs); print("PASS" if reqs == [446108495, 446156250] else "FAIL")
