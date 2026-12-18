# Terrestrial offline tests (2026-12-15)

Test input: `recorded_ch4` = real DMR walkie IQ, 25 kS/s complex64 (from `~/MyAV/dmr_test_bundle.tar.gz`). Run from a scratch folder.

| tool | what |
|---|---|
| `mkvec.py SRC OUT OFFSET_HZ [SNR]` | 200 kS/s DMR band view, carrier at OFFSET, + noise |
| `run1.sh VEC OUT [lock 0/1]` + `voice.py OUT` | decoder offline test mode (one band) -> seconds of decoded voice |
| `fakecore.py VEC NOISE LOG` | stand-in core: lane 1 module port :5302 (200 kS/s DMR band, holds logged), feed :5310, DF gate :5811 |
| `fakecore50.py PORT SRC LOG [RF_HZ]` | stand-in lane 1 at 50 MSps for Search: follows holds, DMR at RF_HZ when in the window |
| `devtest.py` | CoreLaneDevice unit test against fakecore50 on :15302 |
| `search_dfreq_test.py` | terr_df_request Search mode against a fake bridge / gate |
| `sublog.py LOG SECONDS` | records every bridge (5560) and hardware-service (5595) message |
