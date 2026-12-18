# DSD Custom Block (`dsd_block_ff`) Comprehensive Technical Documentation

## 1. Overview & Architecture

The **DSD Block** (`dsd_block_ff`) is a custom GNU Radio Out-Of-Tree (OOT) block from `gr-dsd` (`gr-dsd-ext`). It encapsulates the **Digital Speech Decoder (DSD)** engine along with **mbelib** to perform real-time digital voice decoding directly inside GNU Radio flowgraphs.

### Key Capabilities
- **Multi-Protocol Voice Decoding**: Automatically detects and decodes **DMR (Digital Mobile Radio / MOTOTRBO)**, **APCO P25 Phase 1**, **NXDN96 (12.5 kHz)**, **NXDN48 (6.25 kHz / IDAS)**, **D-STAR**, **EDACS ProVoice**, and **X2-TDMA**.
- **Software Voice Synthesis**: Integrates `mbelib` to decode **AMBE+2** (used in DMR and NXDN) and **IMBE** (used in P25 Phase 1) vocoder frames into raw PCM audio.
- **Zero-CPU Idle Gating**: Detects silence/zero-input frames to skip processing cycles when no digital radio bursts are present.

---

## 2. Block Interface & Signal Flow

### Input / Output Specifications

| Port | Domain | Type | Sample Rate | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Input 0** | Stream | Float32 (`float`) | **48,000 Hz** | FM Demodulated / Discriminator Audio. Amplitude between `-1.0` and `+1.0`. Must have zero DC offset. |
| **Output 0** | Stream | Float32 (`float`) | **8,000 Hz** (or resampled to 48,000 Hz) | Decoded mono PCM speech audio samples. |

### Signal Chain Placement in `dmr446_pfb_16ch_auto_decoder`

```
 [ USRP B210 (1 MHz) ]
          │
          ▼
 [ Rational Resampler ] (1000 kHz ──> 200 kHz)
          │
          ▼
 [ PFB Channelizer ] ── (16 channels x 12.5 kHz spacing)
          │
          ▼
 [ Channel Adder / Selector ] ──> [ Rational Resampler (200 kHz ──> 48 kHz IQ) ]
                                                │
                                                ▼
                                    [ Low Pass Filter (6.25 kHz) ]
                                                │
                                                ▼
                                    [ Simple Squelch (-50 dB) ]
                                                │
                                                ▼
                                    [ Quadrature Demod (gain=0.2) ]
                                                │
                                                ▼ (48 kHz Discriminator Float)
                                    ╔═════════════════════════════╗
                                    ║    DSD CUSTOM BLOCK         ║
                                    ║   (dsd_block_ff: C4FM/Auto) ║
                                    ╚═════════════════════════════╝
                                                │
                                                ▼ (8 kHz PCM Audio Stream)
                                    [ Rational Resampler (8 kHz ──> 48 kHz) ]
                                                │
                                                ▼
                                    [ Volume Multiplier ] ──> [ Audio Sink (3.5mm Jack) ]
```

---

## 3. Parameter Reference

```yaml
Block ID: dsd_block_ff
Label: DSD Block
Category: [DSD]
Import: import dsd
Constructor: dsd.dsd_block_ff(frame, mod, uvquality, errorbars, verbosity)
```

| Parameter | GRC ID | Data Type | Options / Allowed Values | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Frame Type** | `frame` | Enum (`int`) | `dsd.dsd_FRAME_AUTO_DETECT`<br>`dsd.dsd_FRAME_DMR_MOTOTRBO`<br>`dsd.dsd_FRAME_P25_PHASE_1`<br>`dsd.dsd_FRAME_NXDN96`<br>`dsd.dsd_FRAME_NXDN48_IDAS`<br>`dsd.dsd_FRAME_DSTAR`<br>`dsd.dsd_FRAME_PROVOICE`<br>`dsd.dsd_FRAME_X2_TDMA` | Selects standard frame header filter or automatic protocol detection mode. |
| **Modulation** | `mod` | Enum (`int`) | `dsd.dsd_MOD_AUTO_SELECT`<br>`dsd.dsd_MOD_C4FM`<br>`dsd.dsd_MOD_GFSK`<br>`dsd.dsd_MOD_QPSK` | Modulation optimizations (C4FM is optimal for DMR446 and P25 Phase 1). |
| **Unvoiced Quality** | `uvquality` | Integer | `1` to `6` (Default: `1` in DMR446 flowgraph) | Quality scaling factor for synthesized unvoiced audio segments. |
| **Error Bars** | `errorbars` | Boolean | `True` / `False` | Enables bit error rate visualization bars in standard stdout console. |
| **Verbosity** | `verbosity` | Enum (`int`) | `0` (Low), `1` (Medium), `2` (High), `3` (Extra High) | Console output logging detail level. |

---

## 4. OOT Custom Block Source Code & Installation

The source code for `gr-dsd` is located at:
`/home/shankar/Downloads/tutorials/secuecom/decoder_framework/gr-dsd-ext/`

### System Dependencies
Ensure the following Linux packages are installed:
```bash
sudo apt-get update
sudo apt-get install -y gnuradio-dev libsndfile1-dev libboost-all-dev libcppunit-dev libitpp-dev liblog4cpp5-dev swig cmake g++
```

### Build & Re-Install Instructions
```bash
cd /home/shankar/Downloads/tutorials/secuecom/decoder_framework/gr-dsd-ext
mkdir -p build && cd build
cmake ..
make -j$(nproc)
sudo make install
sudo ldconfig
```

After building, the `dsd_block_ff` will appear under `[DSD]` in GNU Radio Companion.

---

## 5. Flowgraph Usage Tips

1. **FM Quadrature Demodulator Gain**:
   - For **DMR / P25 / NXDN**, a Quadrature Demod gain of `0.2` or `1.6` is recommended.
   - Ensure the demodulated signal level stays within `[-1.0, +1.0]`.

2. **Simple Squelch Integration**:
   - Always place `analog_simple_squelch_cc` before the FM demodulator.
   - Squelch threshold around `-50 dB` stops static noise from overloading DSD frame synchronization routines.

3. **Audio Resampling**:
   - Input to DSD Block MUST be **48,000 Hz**.
   - Output from DSD Block is **8,000 Hz**. Use `rational_resampler_xxx` (interp=6, decim=1) to upsample to **48,000 Hz** for system soundcards.
