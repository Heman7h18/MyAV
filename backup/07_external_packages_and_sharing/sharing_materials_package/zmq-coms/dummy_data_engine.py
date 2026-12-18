"""
dummy_data_engine.py
====================
Multi-channel Hardware Simulator and DSP Engine for:
  - 3 Frequency Channels: 2.4 GHz, 5.1 GHz, 5.8 GHz
  - Sinetone baseband offsets: 1 kHz, 10 kHz, 100 kHz
  - 1024-point FFT calculation
  - Spatial coordinates: initial (20, 30), (40, 50), (50, 70) with dynamic transitions
"""

from __future__ import annotations

import math
import random
import time
from typing import Dict, List, Tuple

import numpy as np

from data_models import AOAResult, CHANNELS_SPEC, FFTResult, FreqInfo, IQSample


class ChannelSimulator:
    """Simulates a single RF frequency channel with a baseband sinetone & spatial trajectory."""

    def __init__(
        self,
        channel_id: int,
        center_freq_hz: float,
        tone_hz: float,
        initial_az: float,
        initial_el: float,
        sample_rate: int = 1_000_000,
        fft_size: int = 1024,
    ):
        self.channel_id = channel_id
        self.center_freq_hz = center_freq_hz
        self.tone_hz = tone_hz
        self.sample_rate = sample_rate
        self.fft_size = fft_size

        # Spatial angles
        self.azimuth_deg = float(initial_az)
        self.elevation_deg = float(initial_el)
        self.base_az = float(initial_az)
        self.base_el = float(initial_el)

        # Continuous phase accumulator
        self._phase = 0.0
        self._step_count = 0

    def step_spatial(self):
        """Simulate dynamic transitions around the spatial path."""
        self._step_count += 1
        # Smooth cyclical drift + minor Gaussian jitter
        drift_az = 3.0 * math.sin(self._step_count * 0.05 + self.channel_id) + random.gauss(0, 0.2)
        drift_el = 2.0 * math.cos(self._step_count * 0.05 + self.channel_id) + random.gauss(0, 0.2)
        
        self.azimuth_deg = (self.base_az + drift_az) % 360.0
        self.elevation_deg = max(0.0, min(90.0, self.base_el + drift_el))

    def generate_iq(self) -> IQSample:
        """Generate 1024 complex baseband IQ samples containing sinetone + noise."""
        dt = 1.0 / self.sample_rate
        t = np.arange(self.fft_size) * dt
        
        # Pure complex sine tone: exp(j * (2*pi*f_tone*t + phase))
        angles = 2.0 * np.pi * self.tone_hz * t + self._phase
        tone_i = np.cos(angles)
        tone_q = np.sin(angles)
        
        # Advance phase for phase continuity
        self._phase = (self._phase + 2.0 * np.pi * self.tone_hz * self.fft_size * dt) % (2.0 * np.pi)

        # Gaussian white noise
        noise_i = np.random.normal(0, 0.08, self.fft_size)
        noise_q = np.random.normal(0, 0.08, self.fft_size)

        i_samples = tone_i + noise_i
        q_samples = tone_q + noise_q

        return IQSample(
            timestamp=time.time(),
            channel_id=self.channel_id,
            freq_hz=self.center_freq_hz,
            tone_hz=self.tone_hz,
            sample_rate=self.sample_rate,
            i_data=[round(float(v), 5) for v in i_samples],
            q_data=[round(float(v), 5) for v in q_samples],
        )

    def compute_fft(self, iq: IQSample) -> FFTResult:
        """Compute 1024-point FFT magnitude spectrum."""
        i_arr = np.array(iq.i_data, dtype=np.float32)
        q_arr = np.array(iq.q_data, dtype=np.float32)
        complex_iq = i_arr + 1j * q_arr

        # Apply Hanning window for smooth spectral leakage control
        window = np.hanning(self.fft_size)
        windowed_iq = complex_iq * window

        # 1024-point FFT
        fft_vals = np.fft.fft(windowed_iq, n=self.fft_size)
        magnitudes = np.abs(fft_vals) / self.fft_size

        # Find peak
        peak_idx = int(np.argmax(magnitudes[: self.fft_size // 2]))
        bin_width = self.sample_rate / self.fft_size
        peak_freq = peak_idx * bin_width

        return FFTResult(
            timestamp=iq.timestamp,
            channel_id=self.channel_id,
            freq_hz=self.center_freq_hz,
            tone_hz=self.tone_hz,
            magnitudes=[round(float(m), 5) for m in magnitudes],
            bin_width_hz=round(bin_width, 2),
            peak_bin=peak_idx,
            peak_freq_hz=round(peak_freq, 2),
        )

    def get_freq_info(self) -> FreqInfo:
        freq_ghz = self.center_freq_hz / 1e9
        tone_khz = self.tone_hz / 1e3
        label = f"{freq_ghz:.1f} GHz + {tone_khz:.0f} kHz tone"
        return FreqInfo(
            timestamp=time.time(),
            channel_id=self.channel_id,
            freq_hz=self.center_freq_hz,
            tone_hz=self.tone_hz,
            label=label,
        )

    def get_aoa(self) -> AOAResult:
        return AOAResult(
            timestamp=time.time(),
            channel_id=self.channel_id,
            freq_hz=self.center_freq_hz,
            azimuth_deg=round(self.azimuth_deg, 2),
            elevation_deg=round(self.elevation_deg, 2),
            confidence=0.98,
        )


class MultiChannelScheduler:
    """
    Orchestrates the 3 channels (2.4 GHz, 5.1 GHz, 5.8 GHz) at a given tick rate.
    """

    def __init__(self, hz: float = 10.0):
        self.interval = 1.0 / hz
        self.channels: Dict[int, ChannelSimulator] = {}

        for ch_id, spec in CHANNELS_SPEC.items():
            self.channels[ch_id] = ChannelSimulator(
                channel_id=ch_id,
                center_freq_hz=spec["center_freq_hz"],
                tone_hz=spec["sinetone_hz"],
                initial_az=spec["initial_azimuth"],
                initial_el=spec["initial_elevation"],
                sample_rate=1_000_000,
                fft_size=1024,
            )

    def tick_channel(self, channel_id: int) -> Tuple[IQSample, FreqInfo, FFTResult, AOAResult]:
        sim = self.channels[channel_id]
        sim.step_spatial()
        iq = sim.generate_iq()
        freq_info = sim.get_freq_info()
        fft_res = sim.compute_fft(iq)
        aoa = sim.get_aoa()
        return iq, freq_info, fft_res, aoa

    def tick_all(self) -> List[Tuple[int, IQSample, FreqInfo, FFTResult, AOAResult]]:
        results = []
        for ch_id in sorted(self.channels.keys()):
            iq, freq_info, fft_res, aoa = self.tick_channel(ch_id)
            results.append((ch_id, iq, freq_info, fft_res, aoa))
        return results
