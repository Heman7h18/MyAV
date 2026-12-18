# Project Migration & Backup Manifest

**Date of Backup:** 2026-10-26 11:45:45  
**Coverage Period:** July 16, 2026 – October 26, 2026  
**Total Files Archived:** 1920  
**Total Uncompressed Size:** 895.77 MB (0.87 GB)  

---

## Folder Organization

### `01_git_repositories/`
Contains 100% complete Git bundles and patches so **no version, branch, or commit history is lost**:
- `MyAV_full_repo.bundle`: Complete Git repository of the MyAV project (all 46 commits, tags, and history).
- `dmrforhemanth.bundle`: Complete Git repository for the DMR decoder & custom block.
- `pfb_channelizer_gen.bundle`: Complete Git repository for the PFB channelizer generator.
- `*.patch`: Exact diffs of uncommitted working-tree modifications.
- `README_GIT_RESTORE.md`: Instant commands to restore/clone on your new PC.

### `02_documents_and_notes/`
- `odt_and_office/`: All `.odt`, `.docx`, `.xlsx` notes (`2 channelizer flow graph.odt`, `Sigtel_Development_Doc.odt`, `cmd_usr_ch.odt`, `Topic for RFNOc.odt`, `GitHub for Beginners.docx`, `RF_Feature_Extraction_Formula_Reference.docx`, etc.).
- `markdown_docs/`: Technical guides, handoffs, roadmaps, operations manuals, constraints, and exported chat transcripts.
- `html_manuals_and_guides/`: Interactive HTML guides, viewers, and manuals (`v5_manual.html`, `coherent_start_lesson.html`, `pfb-handoff.html`, `PFB_1_16_OPERATIONS_MANUAL.html`, `Four Antennas Through the Crossbar.html`, `Build v3 Plan of Action.html`, etc.).
- `reports_and_summaries/`: Utilization reports, post-build logs, and status manifests.

### `03_pdfs_and_datasheets/`
- `schematics_and_hardware/`: All hardware schematics (`noc_block_channelizer_schematic*.pdf`, `top_level_schematic.pdf`, `downselect_schematic1.pdf`, `ELECTRONICS.pdf`).
- `datasheets_and_manuals/`: Polyphase Filter Bank Channelizer datasheet, digital receivers guide, Xilinx IP datasheets (xfft, fir compiler, cordic, cmpy, div).
- `reports_and_slides/`: Formal technical reports (`v4_gating`, `v45`), slide decks (`Passive Detector.pptx`), and AI field guides.

### `04_images_and_diagrams/`
- `architecture_and_diagrams/`: High-resolution architecture diagrams, SecureCOM 4-layer and block diagrams, PFB god poster.
- `screenshots/`: GUI verification runs, Vivado routed device view, timing summary screens, completed dialogs.
- `spectra_and_results/`: Channel spectra plots, RF isolation tests, 16-channel test results.

### `05_code_and_hardware_designs/`
- `fpga_rtl/`: Modified AXI M2 channelizer Verilog/VHDL, IP cores, RFNoC wrappers, v5 FPGA sources, and front-panel UART antenna switcher RTL.
- `rfnoc_and_xml/`: RFNoC block YAML definitions and UHD XML patches.
- `c_cpp_sources/`: High-performance host multi-stream channelizers (`rx_channelize_multi.cpp`), decoders, custom C++ DSD blocks, and header files.
- `gnuradio_flowgraphs/`: All `.grc` flowgraphs for 16-channel reception, voice decoding, antenna selection, and loopback testing.
- `python_scripts/`: Signal processing, spectrum monitors, automated tests, and simulation drivers.
- `shell_and_tcl_scripts/`: Shell automation and Vivado synthesis/implementation TCL scripts.

### `06_bitstreams_and_binaries/`
- `production_bitstreams/`: Flashed USRP X310 bitstreams (`usrp_x310_fpga_RFNOC_HG_ddc_duc_chan.bin/.bit`, `usrp_x310_4x16_v5_fpuart_20261014.bin`) and verified releases.
- `test_stimulus_and_taps/`: Filter coefficient files (`M_16_taps.bin`, `M_2048_mask.bin`) and binary RF test stimulus vectors.

### `07_external_packages_and_sharing/`
- `sharing_materials_package/`: Complete shared folder (enrolnment module, LoRa scripts, zmq-coms).
- `*.zip`: Standalone packages for SecureCOM 3-system, multi-band USRP B210, and Peak Detector.

---

## How to Verify File Integrity
Run the following in the `backup` directory:
```bash
md5sum -c CHECKSUMS_MD5.txt
```
All files will report `OK`.
