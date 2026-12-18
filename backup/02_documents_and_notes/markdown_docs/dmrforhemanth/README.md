# Master DMR446 Polyphase Filter Bank (PFB) 16-Channel Auto Decoder

## Overview

This project provides a complete **Hardware-Stable 16-Channel Polyphase Filter Bank (PFB) Digital Voice Receiver & Decoder** implemented in GNU Radio. It is designed to capture, channelize, demodulate, and decode multi-protocol digital speech signals (**DMR446**, **NXDN96**, and **APCO P25 Phase 1**) in real time using a single RF front-end receiver (USRP B210 / AD9361).

---

## Folder Structure

```
dmr446_pfb_16ch_decoder/
├── flowgraphs/                                       # GNU Radio Companion Source Files (.grc)
│   ├── dmr446_pfb_16ch_auto_decoder.grc             # Master 16-Channel PFB 3-Protocol Receiver
│   ├── dmr446_wideband_16ch_auto_decoder.grc        # Wideband 16-Channel Variant
│   └── dmr446_auto_squelch_decoder.grc              # Single-Channel Auto-Squelch Variant
├── python_scripts/                                   # Executable Python Flowgraphs & Embedded Blocks
│   ├── dmr446_pfb_16ch_auto_decoder.py               # Main Python execution entry point
│   ├── dmr446_pfb_16ch_auto_decoder_burst_frequency_hopper.py # Thread-safe burst frequency hopper
│   ├── dmr446_pfb_16ch_auto_decoder_burst_frequency_hopper_0.py# Frequency hopper helper
│   ├── dmr446_pfb_16ch_auto_decoder_epy_block_0.py   # Embedded Python block helper
│   ├── dmr446_wideband_16ch_auto_decoder.py         # Wideband receiver script
│   └── dmr446_auto_squelch_decoder.py              # Single channel script
├── docs/                                             # Documentation & Architecture Diagrams
│   ├── m1_channelization_plan_dmr_p25_nxdn.png        # Architecture Channelization Diagram
│   └── DSD_CUSTOM_BLOCK_GUIDE.md                     # Deep-dive guide on DSD Custom Block (dsd_block_ff)
├── dmr446_pfb_16ch_auto_decoder.grc                  # Top-level GRC entry point
├── dmr446_pfb_16ch_auto_decoder.py                   # Top-level Python entry point
└── README.md                                         # Main Project Documentation
```

---

## Signal Processing Architecture

```
[ USRP B210 RF Source ] (1.0 MHz @ 446.09375 MHz)
          │
          ▼
[ Rational Resampler ] (1.0 MHz ──> 200 kHz DSP Rate)
          │
          ├──> [ QT GUI Wideband Spectrum Sink ]
          │
          ▼
[ Polyphase Filter Bank (PFB) Channelizer ] (16 Ch x 12.5 kHz spacing)
          │
          ├── Ch 0  (446.00625 MHz) ──┐
          ├── Ch 1  (446.01875 MHz) ──┤
          ├── ...                     ├──> [ Adder / Channel Selector ]
          └── Ch 15 (446.19375 MHz) ──┘
                                             │
                                             ▼
                              [ Resampler IQ (200 kHz ──> 48 kHz) ]
                                             │
                                             ▼
                              [ Low Pass Filter (6.25 kHz cutoff) ]
                                             │
                                             ▼
                              [ Simple Squelch (-50 dB gate) ]
                                             │
                                             ▼
                              [ Quadrature FM Demod (gain=0.2) ]
                                             │
                                             ▼
                              ╔═════════════════════════════╗
                              ║      DSD CUSTOM BLOCK       ║
                              ║  (Frame: Auto, Mod: C4FM)   ║
                              ╚═════════════════════════════╝
                                             │ (8 kHz PCM Audio)
                                             ▼
                              [ Resampler Audio (8 kHz ──> 48 kHz) ]
                                             │
                                             ▼
                              [ Volume Boost ] ──> [ PulseAudio Audio Sink ]
```

---

## Key Components

### 1. Polyphase Filter Bank (PFB) Channelizer (`pfb_channelizer_ccf`)
- **Number of Channels**: 16 channels.
- **Channel Spacing**: 12.5 kHz (DMR446 standard channel raster).
- **Taps**: `firdes.low_pass(16.0, 200000, (200000/16.0)/2.0, 1000)`
- Replaces 16 individual downconverters with a single FFT-based polyphase filter bank, optimizing CPU utilization.

### 2. Thread-Safe Burst Frequency Hopper (`burst_frequency_hopper.py`)
- Automatically retunes the USRP center frequency across three land mobile radio bands:
  1. **DMR446**: `446.09375 MHz` (16 channels)
  2. **NXDN96**: `450.09375 MHz` (16 channels)
  3. **P25 Phase 1**: `451.09375 MHz` (10 channels)
- Uses top block `.lock()` and `.unlock()` calls during retuning to prevent USB buffer overruns and hardware disconnects.

### 3. DSD Custom Block (`dsd_block_ff`)
- Custom GNU Radio Out-of-Tree (OOT) C++ block (`gr-dsd-ext`).
- Integrates `mbelib` for AMBE+2 / IMBE vocoder speech synthesis.
- Auto-detects DMR frame headers and decodes digital voice to 8 kHz PCM audio.
- Detailed parameter reference available in [`docs/DSD_CUSTOM_BLOCK_GUIDE.md`](docs/DSD_CUSTOM_BLOCK_GUIDE.md).

---

## Quick Start & Execution

### Prerequisites
- **GNU Radio**: Version 3.8 / 3.10
- **UHD (USRP Hardware Driver)**: Installed and configured for Ettus USRP B210 / AD9361.
- **gr-dsd-ext**: Out-Of-Tree block built and installed (`sudo ldconfig`).

### Running the Decoder

#### Option A: Running from Terminal (Python)
```bash
cd /home/shankar/Downloads/tutorials/dmr446_pfb_16ch_decoder
python3 python_scripts/dmr446_pfb_16ch_auto_decoder.py
```

#### Option B: Opening in GNU Radio Companion (GUI)
```bash
cd /home/shankar/Downloads/tutorials/dmr446_pfb_16ch_decoder
gnuradio-companion flowgraphs/dmr446_pfb_16ch_auto_decoder.grc
```

---

## Verification & Output
- **Spectrum Display**: Interactive QT GUI showing 1.0 MHz wideband spectrum centered at 446.09375 MHz.
- **Audio Output**: Decoded clear voice played directly to 3.5mm wired headphone jack / PulseAudio mixer.
- **Console Log**: DSD frame sync log output printing BER and slot metadata.
