import zmq, json, sys, time
# log every bridge (5560) and hardware-service (5595) message for DUR s; IQ / audio payloads are summarised
ctx = zmq.Context(); out = open(sys.argv[1], "w"); dur = float(sys.argv[2]); socks = []
for a in ("tcp://127.0.0.1:5560", "tcp://127.0.0.1:5595"):
    s = ctx.socket(zmq.SUB); s.connect(a); s.setsockopt(zmq.SUBSCRIBE, b""); socks.append((a[-4:], s))
p = zmq.Poller(); [p.register(s, zmq.POLLIN) for _, s in socks]; end = time.time() + dur
while time.time() < end:
    for s, _ in p.poll(200):
        tag = [t for t, x in socks if x is s][0]; fr = s.recv_multipart()
        topic = fr[0].decode(errors="replace")
        if topic.startswith("terr/audio") or topic.startswith("iq"): continue
        out.write("%.2f %s %s %s\n" % (time.time(), tag, topic, fr[1][:400].decode(errors="replace") if len(fr) > 1 else "")); out.flush()
