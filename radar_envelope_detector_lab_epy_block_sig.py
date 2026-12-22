import numpy as np
from gnuradio import gr

BARKER_13 = np.array([1, 1, 1, 1, 1, -1, -1, 1, 1, -1, 1, -1, 1], dtype=np.float64)

class blk(gr.sync_block):
    """Radar Signal Generator: 0=SingleTone, 1=NarrowbandPulse, 2=WidebandPulse, 3=LFM, 4=NLFM, 5=Barker13."""
    def __init__(self, samp_rate=1e6, sig_type=3, center_freq=1e5, bw_hz=2e5,
                 amp=0.8, phase_deg=0.0, pulse_width_ms=0.25, noise_amp=0.05):
        gr.sync_block.__init__(self, name='Radar Signal Generator', in_sig=None, out_sig=[np.complex64])
        self.samp_rate = float(samp_rate)
        self.sig_type = int(sig_type)
        self.center_freq = float(center_freq)
        self.bw_hz = float(bw_hz)
        self.amp = float(amp)
        self.phase_deg = float(phase_deg)
        self.pulse_width_ms = float(pulse_width_ms)
        self.noise_amp = float(noise_amp)
        self.idx = 0
        self.pri_samps = max(100, int(round(0.002 * self.samp_rate)))  # 2 ms PRI

    def work(self, input_items, output_items):
        out = output_items[0]
        n = len(out)
        fs = self.samp_rate
        pri = self.pri_samps
        pw = max(10, min(pri - 10, int(round(self.pulse_width_ms * 1e-3 * fs))))
        k = (self.idx + np.arange(n, dtype=np.int64)) % pri
        t = k / fs
        tau = pw / fs
        in_pulse = (k < pw)
        phase0 = np.deg2rad(self.phase_deg)

        if self.sig_type == 0:
            # 0: Single Tone CW (always on)
            inst_phase = 2.0 * np.pi * self.center_freq * (self.idx + np.arange(n, dtype=np.float64)) / fs + phase0
            sig = self.amp * np.exp(1j * inst_phase)
        elif self.sig_type == 1:
            # 1: Narrowband CW Pulse
            inst_phase = 2.0 * np.pi * self.center_freq * t + phase0
            sig = np.where(in_pulse, self.amp * np.exp(1j * inst_phase), 0.0 + 0.0j)
        elif self.sig_type == 2:
            # 2: Wideband Pulse (bandlimited complex noise shaped by bw_hz)
            raw = (np.random.randn(n) + 1j * np.random.randn(n)) / np.sqrt(2.0)
            # Simple spectral shaping around center_freq via multi-tone / chirp-spread carrier
            # Use deterministic-envelope wideband noise-like FM inside bw_hz
            rand_f = (np.random.rand(n) - 0.5) * self.bw_hz
            inst_phase = 2.0 * np.pi * np.cumsum(self.center_freq + rand_f) / fs + phase0
            sig = np.where(in_pulse, self.amp * np.exp(1j * inst_phase), 0.0 + 0.0j)
        elif self.sig_type == 3:
            # 3: LFM Chirp Pulse (sweep -BW/2 to +BW/2 around center_freq)
            u = np.clip(t / tau, 0.0, 1.0) - 0.5
            f_inst = self.center_freq + self.bw_hz * u
            phi = 2.0 * np.pi * (self.center_freq * t + 0.5 * (self.bw_hz / tau) * (t - 0.5 * tau) ** 2) + phase0
            sig = np.where(in_pulse, self.amp * np.exp(1j * phi), 0.0 + 0.0j)
        elif self.sig_type == 4:
            # 4: NLFM Chirp Pulse (tangent / S-curve sweep for lower sidelobes)
            u = np.clip(t / tau, 0.0, 1.0) - 0.5
            # Smooth S-curve phase integral via cubic + linear blend
            phi_nl = 2.0 * np.pi * (self.center_freq * t + self.bw_hz * tau * (0.25 * u**2 + 1.5 * u**4)) + phase0
            sig = np.where(in_pulse, self.amp * np.exp(1j * phi_nl), 0.0 + 0.0j)
        else:
            # 5: Barker-13 Phase-Coded Pulse
            chip_idx = np.clip((k * 13) // pw, 0, 12)
            code = BARKER_13[chip_idx]
            inst_phase = 2.0 * np.pi * self.center_freq * t + phase0
            sig = np.where(in_pulse, self.amp * code * np.exp(1j * inst_phase), 0.0 + 0.0j)

        if self.noise_amp > 0.0:
            noise = self.noise_amp * (np.random.randn(n) + 1j * np.random.randn(n)) / np.sqrt(2.0)
            sig = sig + noise

        out[:] = sig.astype(np.complex64)
        self.idx = (self.idx + n) % (pri * 1000)
        return n
