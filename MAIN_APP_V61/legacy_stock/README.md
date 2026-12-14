# legacy_stock (MAIN_APP_V6, 2026-12-02)

Programs of the received MAIN_APP that open the USRP themselves with UHD 3.15 (stock FPGA image, multi_usrp). In
MAIN_APP_V6 the USRP is owned by `rx_channelize_v6 --mainapp` (MyAV/v6/host) only, so none of these is built or run:
a second USRP owner would fight it for the device.

| file | what it was |
|---|---|
| cpp_tools/gnss_test_tx.cpp | B210 GNSS test transmitter (lab only) |
| DF_src/df_x310_radio.* | standalone DF radio (multi_usrp, shared TwinRX LO) |
| DF_tools/df_radio_check.cpp, DF_tools/df_scheduler.cpp | standalone DF hardware check / DF program on that radio |
| code_guru_mon_scan/ | the old Python-era scan engine and UHD test scripts (not tracked in git) |

Removed outright (in git history, commit "MAIN_APP as received"): cpp/src/sched/uhd_radio.* (the multi_usrp driver),
cpp/src/common/detector.* (the core's energy detector), cpp/tests/test_detector_golden.cpp + golden/detector.txt.
