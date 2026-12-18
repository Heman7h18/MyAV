# Comprehensive System Architecture & Engineering Memory (`memory.md`)

**Project Title**: USRP B210 Multiband Burst Transceiver with 4-Topic ZMQ `sc16` Compression, FFT Power Spectrum Engine, and System 2 Dual-Visualizer Dashboards  
**Author / System Engineer**: AVGARDE SYSTEMS (SecureCOM)  
**Date**: August 2026  

---

## 1. Project Objectives & Core Architectural Aims

1. **Full-Duplex Multiband Operation**:
   - Transmit (RF A TX/RX) and Receive (RF B RX2) operating synchronously across 3 selectable RF bands:
     - **Band 1**: 2.4 GHz (2400 MHz)
     - **Band 2**: 5.1 GHz (5100 MHz)
     - **Band 3**: 5.8 GHz (5800 MHz)

2. **Synchronized Master Burst & Retune Timing**:
   - **Active Burst Duration (`burst_dur_s`)**: 1.000 second (1000 ms).
   - **Quiet Retune Gap (`gap_dur_s`)**: 1.000 second (1000 ms) -> 50% Duty Cycle.
   - **Baseband Test Tone (`tone_freq`)**: 10,000 Hz (10 kHz) at 1.0 MSps sample rate.
   - **Cycle Parity**: Exactly 10,000 sine cycles per burst (`num_cycles = tone_freq * burst_dur_s`).

3. **Per-Band Hardware LNA Gain Compensation (Zero Clipping & 1.0V Parity)**:
   - Band 1 (2.4 GHz): **47 dB** RX Gain
   - Band 2 (5.1 GHz): **56 dB** RX Gain
   - Band 3 (5.8 GHz): **58 dB** RX Gain
   - Eliminates physical USRP B210 ADC saturation while maintaining 1.0 V scope amplitude parity across all bands.

4. **Network Optimized ZeroMQ (ZMQ) TCP Stream & Compression**:
   - Single ZMQ TCP Publisher socket on System 1 bound to `tcp://0.0.0.0:5555`.
   - **`sc16` Data Compression**: Converts float32 complex samples ($I, Q$) into 16-bit signed integer pairs ($I_{16}, Q_{16}$), reducing network payload by **50%** (1 MSps drops from 8 MB/s to 4 MB/s).
   - **Orthogonal Topic Streams**: Publishes 8 distinct stream topics (`4 IQ streams` + `4 FFT streams`) without cross-topic interference.

5. **System 2 Standalone Real-Time GUI Plotting Dashboards**:
   - **Window 1 (`system2_zmq_sc16_4channel_visualizer.py`)**: 4-Panel Time-Domain IQ Waveform Visualizer.
   - **Window 2 (`system2_zmq_fft_4channel_visualizer.py`)**: 4-Panel Frequency-Domain FFT Spectrum Visualizer.

---

## 2. In-Depth Breakdown of Code Files & System Workings

### File 1: `securecom_usrp_b210_multiband_burst_transceiver.grc`
- **Role**: Primary GNU Radio Companion flowgraph XML/YAML design definition.
- **Key Parameters**:
  - `samp_rate`: 1.0 MSps (`1.0e6`)
  - `tone_freq`: 10.0 kHz (`10.0e3`)
  - `burst_dur_s`: 1.0 s, `gap_dur_s`: 1.0 s
  - `rx_gain`: 47.0 dB initial
- **Workings**: Wires the Signal Source -> TX Burst Gater (`epy_block_0`) -> Multiband Controller (`epy_block_2`) -> USRP TX Sink (`uhd_usrp_sink_0`), and USRP RX Source (`uhd_usrp_source_0`) -> ZMQ Publisher (`epy_block_4`) & QT Sinks.

### File 2: `securecom_usrp_b210_multiband_burst_transceiver.py`
- **Role**: Generated Python top-block orchestration script.
- **Workings**: Instantiates Qt GUI application, USRP sinks/sources, custom embedded python blocks (`epy_block_0`, `epy_block_2`, `epy_block_4`), connects block ports, and executes the top-block event loop.

### File 3: `securecom_usrp_b210_multiband_burst_transceiver_epy_block_0.py` (TX Side Burst Gater)
- **Role**: Transmit side sample gating and stream tagger block.
- **Workings**:
  - Counts written IQ samples to maintain strict 1.0s active burst window followed by 1.0s quiet gap (zero-filled).
  - Emits PMT tags: `packet_len` (1,000,000 samples), `num_cycles` (10,000 cycles), `tx_sob` (Start of Burst), `tx_eob` (End of Burst).

### File 4: `securecom_usrp_b210_multiband_burst_transceiver_epy_block_2.py` (Multiband Auto Retune & Gain Controller)
- **Role**: Real-time frequency sweep & adaptive RX gain controller.
- **Workings**:
  - Tracks cycle period synchronously. When a quiet gap commences (`pos == pkt_len`), advances `idx = (idx + 1) % 3`.
  - Triggers PyQt signal `sig_retune.emit(next_freq, next_gain, name)`.
  - `RetuneHelper.do_retune()` issues USRP stream stop, updates `widget.set_freq(next_freq)` and `widget.uhd_usrp_source_0.set_gain(next_gain, 0)`, and resumes USRP streaming cleanly inside the quiet gap.

### File 5: `securecom_usrp_b210_multiband_burst_transceiver_epy_block_4.py` (RX ZMQ sc16 & FFT Publisher)
- **Role**: Custom ZMQ TCP Publisher sink block (`gr.sync_block` with `out_sig=None`).
- **Workings**:
  - Binds ZMQ PUB socket to `tcp://0.0.0.0:5555` with `LINGER=0` and `REUSEADDR=1`.
  - Converts complex float IQ samples to packed `sc16` bytes ($I_{16} = \text{clip}(I \times 32767), Q_{16} = \text{clip}(Q \times 32767)$).
  - Computes 1024-point Hanning-windowed FFT log power spectrum in dB ($10 \log_{10}(|\text{FFT}|^2 + 10^{-12})$).
  - Sends ZMQ messages with 8-byte explicit orthogonal topic headers:
    - `2.4G_IQ `: 2.4 GHz IQ sc16 burst payload
    - `5.1G_IQ `: 5.1 GHz IQ sc16 burst payload
    - `5.8G_IQ `: 5.8 GHz IQ sc16 burst payload
    - `ALL_IQ  `: All frequencies continuous IQ sc16 payload
    - `2.4G_FFT`: 2.4 GHz 1024-point float32 FFT dB spectrum payload
    - `5.1G_FFT`: 5.1 GHz 1024-point float32 FFT dB spectrum payload
    - `5.8G_FFT`: 5.8 GHz 1024-point float32 FFT dB spectrum payload
    - `ALL_FFT `: All frequencies continuous 1024-point float32 FFT dB spectrum payload

### File 6: `system2_zmq_sc16_4channel_visualizer.py` (Window 1: IQ Waveforms Visualizer)
- **Role**: PyQt5 + Matplotlib 4-Subplot GUI Dashboard for System 2.
- **Workings**:
  - Subscribes ONLY to explicit 8-byte IQ topics (`2.4G_IQ `, `5.1G_IQ `, `5.8G_IQ `, `ALL_IQ  `).
  - Unpacks `sc16` bytes back to float32 IQ samples ($I_{\text{float}} = \frac{I_{16}}{32767.0}, Q_{\text{float}} = \frac{Q_{16}}{32767.0}$).
  - Plots live In-Phase (I) and Quadrature (Q) waveforms for all 4 channels at 30 FPS.

### File 7: `system2_zmq_fft_4channel_visualizer.py` (Window 2: FFT Spectrum Visualizer)
- **Role**: PyQt5 + Matplotlib 4-Subplot GUI Dashboard for System 2.
- **Workings**:
  - Subscribes ONLY to explicit 8-byte FFT topics (`2.4G_FFT`, `5.1G_FFT`, `5.8G_FFT`, `ALL_FFT `).
  - Unpacks 1024 float32 power spectrum dB values.
  - Plots live frequency spectrum graphs (Relative Power in dB from -120 to +10 dB vs Frequency Offset in kHz from -500 to +500 kHz).

### File 8: `system2_zmq_sc16_subscriber_reconstructor.py`
- **Role**: Standalone console subscriber test client for System 2.
- **Workings**: Subscribes to specified IQ topic, reconstructs float32 IQ samples, and prints status updates (packet count, sample count, peak amplitude parity).

---

## 3. Critical Guardrails & Things That MUST NOT Be Changed

> [!CAUTION]
> Modifying any of the following critical architectural principles will break the system or introduce severe runtime errors!

### 1. DO NOT Change ZMQ Topic Header Lengths or Remove Explicit Suffixes (`_IQ ` vs `_FFT`)
- **Reason**: ZeroMQ topic filtering uses **prefix-based matching**. If topic tags are changed back to `2.4G` and `2.4G_FFT`, ZMQ subscriber `2.4G` will match BOTH IQ data AND FFT data! FFT float values (-120 to +10) will contaminate the IQ buffer, resulting in corrupted/erratic "noise" on the visualizer waveform plots.
- **Guardrail**: Keep IQ topics (`2.4G_IQ `, `5.1G_IQ `, `5.8G_IQ `, `ALL_IQ  `) and FFT topics (`2.4G_FFT`, `5.1G_FFT`, `5.8G_FFT`, `ALL_FFT `) strictly 8-byte orthogonal strings.

### 2. DO NOT Re-add Built-in `zeromq.pub_sink` on Port 5555
- **Reason**: Having two publisher blocks trying to bind to `tcp://0.0.0.0:5555` simultaneously causes `zmq.error.ZMQError: Address already in use`.
- **Guardrail**: `epy_block_4.py` MUST remain the sole owner of ZMQ TCP Port 5555.

### 3. DO NOT Change `epy_block_4` `out_sig` From `None`
- **Reason**: `epy_block_4` is a network Sink block. Declaring `out_sig=[np.complex64]` without connecting the output port causes GNU Radio scheduler failure: `RuntimeError: insufficient connected output ports (1 needed, 0 connected)`.
- **Guardrail**: Keep `gr.sync_block.__init__(self, ..., in_sig=[np.complex64], out_sig=None)`.

### 4. DO NOT Change Per-Band RX Gains Away From Calibrated Values (`47 dB`, `56 dB`, `58 dB`)
- **Reason**:
  - Increasing 2.4 GHz gain above 47 dB causes physical USRP B210 ADC saturation and waveform clipping.
  - Decreasing 5.1 GHz or 5.8 GHz gains below 56 dB / 58 dB drops the received peak voltage below 1.0 V parity due to higher RF propagation/cable insertion losses at 5 GHz.
- **Guardrail**: Maintain `self.gains = [47.0, 56.0, 58.0]` in `epy_block_2.py`.

### 5. DO NOT Omit `LINGER = 0` and `REUSEADDR = 1` in ZMQ Sockets
- **Reason**: Without `LINGER = 0`, closing a ZMQ socket leaves the OS port locked in `TIME_WAIT` status, preventing instant restart of System 1.
- **Guardrail**: Ensure `self.pub_socket.setsockopt(zmq.LINGER, 0)` is set during socket initialization.

---

## 4. Verification Checklists & Diagnostic Steps

- **Symptom**: `ZMQError: Address already in use (addr='tcp://0.0.0.0:5555')`
  - **Fix**: Run `fuser -k 5555/tcp` to kill any stale process holding port 5555.
- **Symptom**: `RuntimeError: insufficient connected output ports`
  - **Fix**: Ensure `epy_block_4` has `out_sig=None` in its constructor.
- **Symptom**: IQ Waveform visualizer shows erratic noise or spikes on Subplots 1, 2, or 3
  - **Fix**: Verify System 1 (`epy_block_4.py`) and System 2 (`system2_zmq_sc16_4channel_visualizer.py`) use explicit 8-byte topic tags (`2.4G_IQ ` vs `2.4G_FFT`).
