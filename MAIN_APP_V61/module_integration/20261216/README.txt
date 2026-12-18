2026-12-16 terrestrial module = Terrestrial_Search_RadioID_2026-12-16.zip (sha256 32b7ff32...bcc1bb) + MAIN_APP integration.
Rebuild on a fresh zip: copy terrestrial/ to modules/terrestrial, then in modules/terrestrial: patch -p3 < terrestrial_vs_zip_20261216.patch,
modules/tools/ctl: patch < module_ctl_zmq_input_20261216.patch (or apply by hand), then ./build_this_pc.sh. Details: terrestrial_ORIGIN.txt.
What it adds to the zip: CoreLaneDevice (USRP-2945 lane 1 through the core, no B210), the lane 1 cycle (10 Search passes -> air-maritime
visit AIS 200 kHz 1 s + ADS-B 2 MHz 1 s, never while locked), Receive mode through the core (live lane BW), carrier lock, terr_df_request,
buffer input for the ingest, B210 texts in the window.
