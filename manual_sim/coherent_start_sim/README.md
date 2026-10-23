# Coherent start: do all 4 chains start on the same clock edge? (2026-10-23)

`tb_coherent_start.v` simulates the **real** RTL, unmodified:

- **Part A, radios (`radio_clk`, 200 MHz):** Ettus UHD-3.15 timing RTL.
  - 2 × `timekeeper`, one per radio core, as in `x300_core.v:705` / `:737`.
  - 4 × `rx_control_gen3`, one per RX channel: ch0/ch1 on radio core 0, ch2/ch3 on radio core 1.
  - One shared ADC sample counter (`adc_n`) feeds all 4 channels, so each output sample carries its own index.
- **Part B, channelizers (`ce_clk`, 214.286 MHz):** 4 × v5 channelizer core `chan_top_2x_gated`, configured as in the image.
  - Each instance is fed the stream its chain started with in Part A.
  - Each instance's input starts on a different clock cycle (skews 0 / 7 / 300 cycles).
  - Instance 3 is started one sample late, as a negative control.
  - The DDC is not simulated; a keep-1-in-8 model stands in for it.

## Result (run `results/20261023_171936`, transcript `run_transcript.txt`): VERDICT PASS, 0 failed checks

(The first PASS run, `20261023_133618`, gave identical numbers. Its `xsim.log` was overwritten by my later debug runs in that folder, so `171936` is the reference. Transcripts are now saved as `run_transcript.txt`: logs are git-ignored and xsim rewrites `xsim.log`.)

| check | result |
|---|---|
| A1: time sync of the two radio cores | one `sync_in` pulse loads both counters with 1000000 on the same edge; equal on all 15,239 compared cycles |
| A2: coherent START (commands stored on 4 different cycles, up to 2018 cycles apart) | all 4 channels: first sample on the same `radio_clk` cycle (4390), same sample (4388), same packet timestamp (1004002) |
| A3: STOP, then RESYNC (commands in reverse order) | all 4 again on the same cycle (8168), same sample (8166), same timestamp (1007780) |
| A4: negative control, untimed start | starts differ (8953 / 9369 / 10253 / 10971): the check sees it |
| A5: negative control, ch3's command after T | ch3 refuses it (`ERR_LATECMD`, code 2) and sends no data; it never starts late |
| A6: negative control, radio core 1 counter 780 ticks off | ch2/ch3 start exactly 780 cycles after ch0/ch1: the check sees it |
| B: channelizers started 0 / 7 / 300 cycles apart | output **bit-identical**, 6000 of 6000 records (375 frames × 16 channels) |
| B: negative control, one sample late | differs from record 32 on (3760 of 6000 records) |

## What this proves and what it does not

- **Proven in RTL simulation:**
  - When both radio cores' counters are synced and every timed command arrives before T, all 4 channels release their first sample on the same 5 ns clock edge, with the same ADC sample.
  - A late command is refused; it never starts late.
  - The channelizers do NOT need to start on the same `ce_clk` edge. Fed the same samples, they produce identical frames whatever the arrival skew.
- **Not covered here:**
  - The DDC and the crossbar.
  - The host side: the host does the time sync at open and sends the timed commands. On hardware the `R` lines check this, with `fc_offset_frames = 0` at 100/200 kS/s for 107 of 107 restarts on 2026-10-16.
  - Gaps inside the stream (CONSTRAINTS C21: every input gap alters one frame).

## Testbench bugs found and fixed during bring-up (not design bugs)

1. **Timestamp read on the first beat.** `start_time` updates on that edge, so the first beat carries the previous packet's value. Now read on the `tlast` beat, which is where `chdr_framer` takes it.
2. **Monitor: one shared loop variable for all 4 channels.** Rewritten as one block per channel.
3. **32-bit overflow in the Part B start skew** (`go_cyc` starts at `32'hFFFFFFFF`). Inputs started during reset.
4. **Blocking write of `go` on the clock edge** raced the DUT, and instance 0 slipped one sample. Now non-blocking.

Runs `20261023_123929`, `125601`, `131450` and `131453` are those bring-up runs and are not results.

## Lesson
`docs/coherent_start_lesson.html` teaches this test from zero: how to read the waveform, and the start edge cycle by cycle from the real dump (`docs/sim_windows.json`).

## Run it

- **Batch:** `bash manual_sim/coherent_start_sim/run_coherent_start.sh`
  - Radio part only: prefix the command with `XSIM_ARGS="-testplusarg PARTA_ONLY"`.
- **Vivado GUI:** in the Tcl console, `source manual_sim/coherent_start_sim/add_coherent_sim.tcl`, then Run Behavioral Simulation.
  - Waveforms: `source manual_sim/coherent_start_sim/wave_coherent.tcl`, then `restart`, `run all`.
