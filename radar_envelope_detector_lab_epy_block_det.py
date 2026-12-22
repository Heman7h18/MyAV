import numpy as np
from gnuradio import gr

class blk(gr.sync_block):
    """Envelope + Peak Detector Lab:
    env_mode: 0=|x|, 1=|x|^2, 2=MovingAvg(|x|), 3=LogPower(dB scaled 0..1.5)
    det_mode: 0=Fixed, 1=Adaptive CFAR, 2=Schmitt Hysteresis, 3=Peak-Hold + Decay
    Outputs: out0=envelope, out1=threshold_or_peak_hold, out2=pulse_gate(0/1)
    """
    def __init__(self, env_mode=0, det_mode=3, smooth_len=8,
                 thresh_fixed=0.35, cfar_mult=3.0, decay=0.985):
        gr.sync_block.__init__(self, name='Envelope & Peak Detector',
                               in_sig=[np.complex64],
                               out_sig=[np.float32, np.float32, np.float32])
        self.env_mode = int(env_mode)
        self.det_mode = int(det_mode)
        self.smooth_len = int(smooth_len)
        self.thresh_fixed = float(thresh_fixed)
        self.cfar_mult = float(cfar_mult)
        self.decay = float(decay)
        self.peak_state = 0.0
        self.gate_state = 0.0
        self.cfar_avg = 0.05
        self.smooth_buf = np.zeros(64, dtype=np.float64)

    def work(self, input_items, output_items):
        x = input_items[0]
        env_out, ref_out, gate_out = output_items[0], output_items[1], output_items[2]
        n = len(x)
        mag = np.abs(x).astype(np.float64)

        if self.env_mode == 0:
            env = mag
        elif self.env_mode == 1:
            env = mag * mag
        elif self.env_mode == 2:
            k = max(1, min(64, self.smooth_len))
            # Causal moving average across chunk boundary
            full = np.concatenate([self.smooth_buf[-(k-1):] if k > 1 else np.empty(0), mag])
            cs = np.cumsum(np.insert(full, 0, 0.0))
            env = (cs[k:] - cs[:-k]) / float(k)
            if k > 1:
                self.smooth_buf = full[-(k-1):].copy()
        else:
            # Log power mapped cleanly to ~0..1.5 display range (-60..0 dB -> 0..1.5)
            db = 10.0 * np.log10(mag * mag + 1e-12)
            env = np.clip((db + 60.0) / 40.0, 0.0, 1.5)

        ref = np.empty(n, dtype=np.float64)
        gate = np.empty(n, dtype=np.float64)

        if self.det_mode == 0:
            # Fixed threshold
            th = self.thresh_fixed
            ref.fill(th)
            gate[:] = (env > th).astype(np.float64)
        elif self.det_mode == 1:
            # Adaptive CFAR-like (slow background IIR + multiplier)
            alpha = 0.002
            avg = self.cfar_avg
            mult = self.cfar_mult
            for i in range(n):
                th = avg * mult
                ref[i] = th
                is_hit = env[i] > th
                gate[i] = 1.0 if is_hit else 0.0
                # Don't let strong pulse pull background up as fast
                if not is_hit:
                    avg = (1.0 - alpha) * avg + alpha * env[i]
                else:
                    avg = (1.0 - 0.1 * alpha) * avg + (0.1 * alpha) * env[i]
            self.cfar_avg = avg
        elif self.det_mode == 2:
            # Schmitt Hysteresis (High = thresh_fixed, Low = 0.5 * thresh_fixed)
            hi = self.thresh_fixed
            lo = 0.5 * hi
            g = self.gate_state
            for i in range(n):
                if g > 0.5:
                    if env[i] < lo:
                        g = 0.0
                else:
                    if env[i] > hi:
                        g = 1.0
                ref[i] = lo if g > 0.5 else hi
                gate[i] = g
            self.gate_state = g
        else:
            # Peak-Hold + Exponential Decay (diode envelope follower)
            p = self.peak_state
            d = self.decay
            th = self.thresh_fixed
            for i in range(n):
                p = env[i] if env[i] > p else p * d
                ref[i] = p
                gate[i] = 1.0 if p > th else 0.0
            self.peak_state = p

        env_out[:] = env.astype(np.float32)
        ref_out[:] = ref.astype(np.float32)
        gate_out[:] = gate.astype(np.float32)
        return n
