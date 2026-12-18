import os, sys, time, numpy as np
os.environ["SECURECOM_CORE_BUFFER_ADDR"] = "127.0.0.1:15302"; os.environ["SECURECOM_HW_DEVICE"] = "core"
sys.path.insert(0, os.path.expanduser("~/MAIN_APP_V61/modules/terrestrial/backend/hw"))
import securecom_hw as hw
d = hw.CoreLaneDevice(); print("mboard:", d.mboard()); print("scan_setup:", d.scan_setup(50))
def peak(x, cf):
    k = len(x) // 32768; w = np.hanning(32768)
    X = sum(np.abs(np.fft.fftshift(np.fft.fft(x[i * 32768:(i + 1) * 32768] * w))) ** 2 for i in range(k))   # averaged over the whole capture
    f = (np.arange(32768) - 16384) * 50e6 / 32768; k = np.argmax(X); fl = np.median(X)
    return "peak %+.4f MHz (= %.4f MHz) %.1f dB over the floor" % (f[k] / 1e6, (cf + f[k]) / 1e6, 10 * np.log10(X[k] / fl))
for cf in (434e6, 155e6):
    buf = np.zeros((1, 1_600_000), np.complex64); t = time.time(); d.tune_look(cf); st = d.burst(buf, 0.002)
    print("look %.0f MHz: burst %s in %.2f s, rms %.4f, %s" % (cf / 1e6, st, time.time() - t, np.sqrt(np.mean(np.abs(buf) ** 2)), peak(buf[0, 400000:], cf)))
print("wide_start:", d.wide_start(434e6, 50))
ring = np.zeros((1, 1 << 20), np.uint32); w = 0; t = time.time(); stats = {}
while w < ring.shape[1]:
    n, s = d.wide_recv(ring[:, w:w + (1 << 18)]); stats[s] = stats.get(s, 0) + 1; w += n
iq = ring.view(np.int16).reshape(-1, 2).astype(np.float32) / 32768.0; x = iq[:, 0] + 1j * iq[:, 1]
print("wide: %d samples in %.2f s, statuses %s, int16 peak %d, %s" % (w, time.time() - t, stats, np.abs(ring.view(np.int16)).max(), peak(x[200000:], 434e6)))
d.close(); print("closed")
