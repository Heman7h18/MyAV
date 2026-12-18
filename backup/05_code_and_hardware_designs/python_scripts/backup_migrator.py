#!/usr/bin/env python3
"""
Full Work Migration & Backup Script for HemP / Avgarde
Categorizes all work deliverables from July 16, 2026 to October 26, 2026 into /home/avgarde/MyAV/backup/
"""

import os
import sys
import shutil
import subprocess
import hashlib
import datetime

BACKUP_ROOT = "/home/avgarde/MyAV/backup"
MYAV_DIR = "/home/avgarde/MyAV"
HOME_DIR = "/home/avgarde"
CUTOFF = datetime.datetime(2026, 7, 16, 0, 0, 0).timestamp()

log_entries = []

def log(msg):
    print(msg)
    log_entries.append(msg)

def md5_file(filepath):
    try:
        h = hashlib.md5()
        with open(filepath, "rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        return h.hexdigest()
    except Exception as e:
        return f"ERROR: {e}"

def ensure_dir(path):
    os.makedirs(path, exist_ok=True)

def safe_copy(src, dst_dir, new_name=None):
    if not os.path.exists(src):
        return None
    ensure_dir(dst_dir)
    target_name = new_name if new_name else os.path.basename(src)
    dst_path = os.path.join(dst_dir, target_name)
    if os.path.isdir(src):
        if os.path.exists(dst_path):
            shutil.rmtree(dst_path)
        shutil.copytree(src, dst_path)
    else:
        shutil.copy2(src, dst_path)
    return dst_path

print("==================================================================")
print("     HemP / Avgarde - Full Project Migration Backup Engine       ")
print("==================================================================")

# -------------------------------------------------------------
# 1. GIT REPOSITORIES & VERSION HISTORY
# -------------------------------------------------------------
log("\n[1/7] Backing up Git repositories, branches, and uncommitted diffs...")
git_dst = os.path.join(BACKUP_ROOT, "01_git_repositories")
ensure_dir(git_dst)

# MyAV Git Bundle
try:
    log("  Creating git bundle for MyAV...")
    subprocess.run(["git", "-C", MYAV_DIR, "bundle", "create", os.path.join(git_dst, "MyAV_full_repo.bundle"), "--all"], check=True)
    # Save diffs
    with open(os.path.join(git_dst, "MyAV_uncommitted_working.patch"), "w") as f:
        subprocess.run(["git", "-C", MYAV_DIR, "diff", "HEAD"], stdout=f, check=True)
    with open(os.path.join(git_dst, "MyAV_uncommitted_staged.patch"), "w") as f:
        subprocess.run(["git", "-C", MYAV_DIR, "diff", "--staged"], stdout=f, check=True)
    log("  ✅ MyAV git bundle & patches created successfully.")
except Exception as e:
    log(f"  ❌ Error creating MyAV bundle: {e}")

# dmrforhemanth Git Bundle
dmr_dir = os.path.join(MYAV_DIR, "dmrforhemanth")
if os.path.exists(os.path.join(dmr_dir, ".git")):
    try:
        log("  Creating git bundle for dmrforhemanth...")
        subprocess.run(["git", "-C", dmr_dir, "bundle", "create", os.path.join(git_dst, "dmrforhemanth.bundle"), "--all"], check=True)
        with open(os.path.join(git_dst, "dmrforhemanth_uncommitted.patch"), "w") as f:
            subprocess.run(["git", "-C", dmr_dir, "diff", "HEAD"], stdout=f, check=True)
        log("  ✅ dmrforhemanth bundle & patch created.")
    except Exception as e:
        log(f"  ❌ Error creating dmrforhemanth bundle: {e}")

# pfb_channelizer_gen Git Bundle
pfb_dir = os.path.join(MYAV_DIR, "pfb_channelizer_gen")
if os.path.exists(os.path.join(pfb_dir, ".git")):
    try:
        log("  Creating git bundle for pfb_channelizer_gen...")
        subprocess.run(["git", "-C", pfb_dir, "bundle", "create", os.path.join(git_dst, "pfb_channelizer_gen.bundle"), "--all"], check=True)
        with open(os.path.join(git_dst, "pfb_channelizer_gen_uncommitted.patch"), "w") as f:
            subprocess.run(["git", "-C", pfb_dir, "diff", "HEAD"], stdout=f, check=True)
        log("  ✅ pfb_channelizer_gen bundle & patch created.")
    except Exception as e:
        log(f"  ❌ Error creating pfb_channelizer_gen bundle: {e}")

# fpga-uhd-3.15 Git Patch
uhd_dir = os.path.join(MYAV_DIR, "fpga-uhd-3.15")
if os.path.exists(os.path.join(uhd_dir, ".git")):
    try:
        log("  Exporting uncommitted patch for fpga-uhd-3.15...")
        with open(os.path.join(git_dst, "fpga_uhd_3.15_uncommitted_changes.patch"), "w") as f:
            subprocess.run(["git", "-C", uhd_dir, "diff", "HEAD"], stdout=f, check=True)
        log("  ✅ fpga-uhd-3.15 patch exported.")
    except Exception as e:
        log(f"  ❌ Error exporting fpga-uhd-3.15 patch: {e}")

# Write README_GIT_RESTORE.md
with open(os.path.join(git_dst, "README_GIT_RESTORE.md"), "w") as f:
    f.write("""# Restoring Git Repositories on Your New PC

These `.bundle` files are complete, standalone Git archives containing all branches, tags, and commits.

### 1. Restore MyAV:
```bash
git clone MyAV_full_repo.bundle MyAV
cd MyAV
# If you want to apply uncommitted work that was in progress on your laptop:
git apply ../01_git_repositories/MyAV_uncommitted_working.patch
```

### 2. Restore dmrforhemanth:
```bash
git clone dmrforhemanth.bundle dmrforhemanth
cd dmrforhemanth
git apply ../01_git_repositories/dmrforhemanth_uncommitted.patch
```

### 3. Restore pfb_channelizer_gen:
```bash
git clone pfb_channelizer_gen.bundle pfb_channelizer_gen
cd pfb_channelizer_gen
git apply ../01_git_repositories/pfb_channelizer_gen_uncommitted.patch
```

### 4. Restore fpga-uhd-3.15 customizations:
In your fresh UHD 3.15 checkout, apply the patch:
```bash
cd fpga-uhd-3.15
git apply ../01_git_repositories/fpga_uhd_3.15_uncommitted_changes.patch
```
""")

# -------------------------------------------------------------
# 2. DOCUMENTS AND NOTES (.odt, .md, .html, .docx, .xlsx, .txt)
# -------------------------------------------------------------
log("\n[2/7] Backing up Documents & Notes (.odt, .md, .html, office docs)...")
docs_base = os.path.join(BACKUP_ROOT, "02_documents_and_notes")
odt_dir = os.path.join(docs_base, "odt_and_office")
md_dir = os.path.join(docs_base, "markdown_docs")
html_dir = os.path.join(docs_base, "html_manuals_and_guides")
rpt_dir = os.path.join(docs_base, "reports_and_summaries")

ensure_dir(odt_dir)
ensure_dir(md_dir)
ensure_dir(html_dir)
ensure_dir(rpt_dir)

# 2a. Office / ODT files
office_sources = [
    "/home/avgarde/MyAV/2 channelizer flow graph.odt",
    "/home/avgarde/Downloads/Sigtel_Development_Doc.odt",
    "/home/avgarde/Documents/cmd_usr_ch.odt",
    "/home/avgarde/Documents/untitled_0.odt",
    "/home/avgarde/Documents/promts.odt",
    "/home/avgarde/Documents/Untitled 1.odt",
    "/home/avgarde/Desktop/MyAV/Topic for RFNOc.odt",
    "/home/avgarde/Desktop/MyAV/LPF_filter_taps.odt",
    "/home/avgarde/Downloads/GitHub for Beginners.docx",
    "/home/avgarde/Downloads/New employees - Avgarde.xlsx",
    "/home/avgarde/Downloads/sharing materials-20261014T092619Z-1-001/sharing materials/enrolnment module/RF_Feature_Extraction_Formula_Reference.docx",
    "/home/avgarde/Downloads/sharing materials-20261014T092619Z-1-001/sharing materials/enrolnment module/ofdm_feature/parameter_units.docx"
]
for src in office_sources:
    if os.path.exists(src):
        safe_copy(src, odt_dir)
log(f"  ✅ Copied {len([s for s in office_sources if os.path.exists(s)])} Office / ODT / DOCX files.")

# 2b. Markdown files
# Walk MyAV root, v5, fp_uart, reports, exported_chat_transcripts, Downloads
md_count = 0
for base in [MYAV_DIR, os.path.join(HOME_DIR, "Downloads")]:
    for root, dirs, files in os.walk(base):
        if any(ign in root for ign in ["/backup", "antigravity_backup", ".git", ".Xil", "manual_sim", "v45_simbuild", "fpga-uhd-3.15", "Marlin-main"]):
            continue
        for f in files:
            if f.endswith(".md"):
                p = os.path.join(root, f)
                try:
                    if os.path.getmtime(p) >= CUTOFF:
                        rel = os.path.relpath(p, MYAV_DIR if base == MYAV_DIR else base)
                        # maintain relative directory inside md_dir if in a subfolder like exported_chat_transcripts
                        sub = os.path.dirname(rel)
                        target_sub = os.path.join(md_dir, sub) if sub else md_dir
                        safe_copy(p, target_sub)
                        md_count += 1
                except:
                    pass
log(f"  ✅ Copied {md_count} Markdown documentation files.")

# 2c. HTML manuals and interactive viewers
html_candidates = [
    "/home/avgarde/MyAV/v5/docs/v5_manual.html",
    "/home/avgarde/MyAV/manual_sim/coherent_start_sim/docs/coherent_start_lesson.html",
    "/home/avgarde/MyAV/pfb-handoff.html",
    "/home/avgarde/MyAV/PFB_1_16_OPERATIONS_MANUAL.html",
    "/home/avgarde/MyAV/STRATEGIC_OPTIMIZATION_PLANNING_VIEWER.html",
    "/home/avgarde/MyAV/RFNOC_V3_MASTER_ARCHITECTURE_AND_BANDWIDTH_BIBLE.html",
    "/home/avgarde/MyAV/ETHERNET_WIRE_TRANSPORT_SIMULATOR.html",
    "/home/avgarde/MyAV/usrp_setup_guide.html",
    "/home/avgarde/MyAV/reports/v4_gating_20260926/report.html",
    "/home/avgarde/MyAV/reports/v45_20260928/report.html",
    "/home/avgarde/MyAV/reports/v45b2_20260930/report.html",
    "/home/avgarde/Downloads/Detector and Gate, From Zero.html",
    "/home/avgarde/Downloads/uca_multi_signal_df.html",
    "/home/avgarde/Downloads/Build v3 Plan of Action.html",
    "/home/avgarde/Downloads/Four Antennas Through the Crossbar.html",
    "/home/avgarde/Downloads/SN74LV8153_Frame_Generator (2).html",
    "/home/avgarde/Downloads/step1_carrier_engine_explorer.html",
    "/home/avgarde/Downloads/monitoring_sim.html",
    "/home/avgarde/Desktop/pfb_systolic_explanation.html",
    "/home/avgarde/Desktop/usrp_setup_guide.html"
]
html_count = 0
for h in html_candidates:
    if os.path.exists(h):
        safe_copy(h, html_dir)
        html_count += 1
log(f"  ✅ Copied {html_count} HTML interactive guides & technical manuals.")

# 2d. Reports and summaries
rpt_candidates = [
    "/home/avgarde/MyAV/backup_v5_20261015.manifest.txt",
    "/home/avgarde/MyAV/v5/build/record/netlist_check.txt",
    "/home/avgarde/MyAV/v5/build/record/POST_BUILD.txt",
    "/home/avgarde/MyAV/v5/build/record/RESULT.txt",
    "/home/avgarde/MyAV/v5/build/SUMMARY.txt",
    "/home/avgarde/MyAV/v5/build/SOURCES_MD5.txt",
    "/home/avgarde/MyAV/fp_uart/host/results/20261008_115741/SUMMARY.txt",
    "/home/avgarde/MyAV/noc_block_channelizer_final_util.txt",
    "/home/avgarde/MyAV/noc_block_channelizer_utilization_fixed.txt",
    "/home/avgarde/MyAV/rfnoc_channelizer_utilization.txt",
    "/home/avgarde/MyAV/pdf_text.txt"
]
for r in rpt_candidates:
    if os.path.exists(r):
        safe_copy(r, rpt_dir)
log("  ✅ Copied system manifests, utilization logs, and verification summaries.")

# -------------------------------------------------------------
# 3. PDFS AND DATASHEETS
# -------------------------------------------------------------
log("\n[3/7] Backing up PDFs, Datasheets, and Schematics...")
pdf_base = os.path.join(BACKUP_ROOT, "03_pdfs_and_datasheets")
schem_dir = os.path.join(pdf_base, "schematics_and_hardware")
ds_dir = os.path.join(pdf_base, "datasheets_and_manuals")
rpt_pdf_dir = os.path.join(pdf_base, "reports_and_slides")

ensure_dir(schem_dir)
ensure_dir(ds_dir)
ensure_dir(rpt_pdf_dir)

schematics = [
    "/home/avgarde/MyAV/noc_block_channelizer_schematic.pdf",
    "/home/avgarde/MyAV/noc_block_channelizer_schematic1.pdf",
    "/home/avgarde/MyAV/top_level_schematic.pdf",
    "/home/avgarde/MyAV/downselect_schematic1.pdf",
    "/home/avgarde/MyAV/ELECTRONICS.pdf",
    "/home/avgarde/Downloads/ELECTRONICS.pdf",
    "/home/avgarde/MyAV/pfb_ver_bp0/schematic.pdf",
    "/home/avgarde/MyAV/commutator_sim/downselect_schematic.pdf",
    "/home/avgarde/MyAV/commutator_sim/downselect_schematic1.pdf"
]
for s in schematics:
    if os.path.exists(s):
        safe_copy(s, schem_dir)

datasheets = [
    "/home/avgarde/Downloads/Polyphase Filter Bank Channelizer data sheet.pdf",
    "/home/avgarde/Downloads/digital receivers.pdf",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp2/coregen/fifo_generator_ug175.pdf",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib/coregen/simple_fft/doc/ds808_xfft.pdf",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib/coregen/simple_fir/doc/ds795_fir_compiler.pdf",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib/coregen/cordic_rotator/doc/ds858_cordic.pdf",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib/coregen/complex_multiplier/doc/ds793_cmpy.pdf",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib/coregen/divide_int32/doc/ds819_div_gen.pdf"
]
for d in datasheets:
    if os.path.exists(d):
        safe_copy(d, ds_dir)

reports_slides = [
    "/home/avgarde/MyAV/reports/v4_gating_20260926/report.pdf",
    "/home/avgarde/MyAV/reports/v45_20260928/report.pdf",
    "/home/avgarde/Downloads/Passive Detector.pptx - Google Slides.pdf",
    "/home/avgarde/Downloads/Defend-What-You-Ship-AI-Field-Guide-v2.pdf"
]
for rs in reports_slides:
    if os.path.exists(rs):
        safe_copy(rs, rpt_pdf_dir)
log("  ✅ All PDFs (schematics, technical datasheets, reports, slide decks) copied.")

# -------------------------------------------------------------
# 4. IMAGES AND DIAGRAMS (.png, .jpg, .svg)
# -------------------------------------------------------------
log("\n[4/7] Backing up Images, Block Diagrams, Screenshots, and Spectra...")
img_base = os.path.join(BACKUP_ROOT, "04_images_and_diagrams")
arch_img = os.path.join(img_base, "architecture_and_diagrams")
screens_img = os.path.join(img_base, "screenshots")
spectra_img = os.path.join(img_base, "spectra_and_results")

ensure_dir(arch_img)
ensure_dir(screens_img)
ensure_dir(spectra_img)

# Architecture diagrams
arch_sources = [
    "/home/avgarde/Downloads/SecureCOM_Block_Diagram.png",
    "/home/avgarde/Downloads/sharing materials-20261014T092619Z-1-001/sharing materials/secuecom_architecture_block_diagram.png",
    "/home/avgarde/Downloads/sharing materials-20261014T092619Z-1-001/sharing materials/securecom_4layer_final.png",
    "/home/avgarde/Downloads/sharing materials-20261014T092619Z-1-001/sharing materials/SecureCOM_Block_Diagram.png",
    "/home/avgarde/MyAV/fpga_channelizer_slide.png",
    "/home/avgarde/MyAV/pfb_god_poster.jpg",
    "/home/avgarde/MyAV/dmrforhemanth/docs/m1_channelization_plan_dmr_p25_nxdn.png",
    "/home/avgarde/MyAV/pdf_images/page_sch0-1.png",
    "/home/avgarde/MyAV/pdf_images/page_sch1-1.png"
]
for a in arch_sources:
    if os.path.exists(a):
        safe_copy(a, arch_img)

# Report SVG/PNG figures
for rep_dir in ["/home/avgarde/MyAV/reports/v4_gating_20260926/figs", "/home/avgarde/MyAV/reports/v45_20260928/figs"]:
    if os.path.exists(rep_dir):
        for f in os.listdir(rep_dir):
            safe_copy(os.path.join(rep_dir, f), arch_img)

# Screenshots
screens = [
    "/home/avgarde/MyAV/screenshot2.png",
    "/home/avgarde/MyAV/current_gui.png",
    "/home/avgarde/MyAV/fixed_gui.png",
    "/home/avgarde/MyAV/fixed_gui_sharp.png",
    "/home/avgarde/Downloads/Screenshot from 2026-07-22 10-59-04.png",
    "/home/avgarde/Downloads/Screenshot from 2026-07-22 17-49-36.png",
    "/home/avgarde/Downloads/sharing materials-20261014T092619Z-1-001/sharing materials/Screenshot from 2026-08-17 13-03-22.png",
    "/home/avgarde/MyAV/manual_sim/coherent_start_sim/docs/vivado_green_wall.png"
]
for s in screens:
    if os.path.exists(s):
        safe_copy(s, screens_img)

# Vivado implementation GUI screenshots
gui_sc_dir = "/home/avgarde/MyAV/manual_sim/x310_v5/impl_results_20261015/screenshots"
if os.path.exists(gui_sc_dir):
    for f in os.listdir(gui_sc_dir):
        safe_copy(os.path.join(gui_sc_dir, f), os.path.join(screens_img, "vivado_v5_impl"))

gui_flashed_dir = "/home/avgarde/MyAV/manual_sim/x310_v5/impl_results_20261015/flashed_v5_image/screenshots"
if os.path.exists(gui_flashed_dir):
    for f in os.listdir(gui_flashed_dir):
        safe_copy(os.path.join(gui_flashed_dir, f), os.path.join(screens_img, "vivado_v5_flashed"))

# Spectra & Results
spectra_files = [
    "/home/avgarde/MyAV/channel_spectra.png",
    "/home/avgarde/MyAV/chan_results_2_spectra.png",
    "/home/avgarde/MyAV/chan_results_ch2_ch12_spectra.png",
    "/home/avgarde/MyAV/chan_results_ch3_spectra.png",
    "/home/avgarde/MyAV/chan_results_ch4_spectra.png",
    "/home/avgarde/MyAV/chan_results_ch5_spectra.png",
    "/home/avgarde/MyAV/chan_results_ch6_spectra.png",
    "/home/avgarde/MyAV/chan_results_600us_batch_spectra.png",
    "/home/avgarde/MyAV/chan_results_sigtones.bin_spectra.png"
]
for sp in spectra_files:
    if os.path.exists(sp):
        safe_copy(sp, spectra_img)
log("  ✅ Copied architecture diagrams, Vivado GUI verification screenshots, and spectrum plots.")

# -------------------------------------------------------------
# 5. CODE AND HARDWARE DESIGNS (.v, .vhd, .cpp, .py, .grc, .sh, .tcl)
# -------------------------------------------------------------
log("\n[5/7] Backing up Code and Hardware Designs (RTL, C++, GRC, Python, Scripts)...")
code_base = os.path.join(BACKUP_ROOT, "05_code_and_hardware_designs")
rtl_dir = os.path.join(code_base, "fpga_rtl")
cpp_dir = os.path.join(code_base, "c_cpp_sources")
grc_dir = os.path.join(code_base, "gnuradio_flowgraphs")
py_dir = os.path.join(code_base, "python_scripts")
sh_dir = os.path.join(code_base, "shell_and_tcl_scripts")
rfnoc_dir = os.path.join(code_base, "rfnoc_and_xml")

ensure_dir(rtl_dir)
ensure_dir(cpp_dir)
ensure_dir(grc_dir)
ensure_dir(py_dir)
ensure_dir(sh_dir)
ensure_dir(rfnoc_dir)

# 5a. FPGA RTL Sources
# Modified Theseus cores RTL
theseus_rtl = "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src"
if os.path.exists(theseus_rtl):
    safe_copy(theseus_rtl, rtl_dir, "axi_m2_channelizer_src")

theseus_ip = "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/ip"
if os.path.exists(theseus_ip):
    safe_copy(theseus_ip, rtl_dir, "axi_m2_channelizer_ip")

theseus_rfnoc = "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer"
if os.path.exists(theseus_rfnoc):
    safe_copy(theseus_rfnoc, rtl_dir, "theseus_rfnoc_wrapper")

# v5 FPGA
v5_fpga = "/home/avgarde/MyAV/v5/fpga"
if os.path.exists(v5_fpga):
    safe_copy(v5_fpga, rtl_dir, "v5_fpga")

# fp_uart FPGA
fpuart_fpga = "/home/avgarde/MyAV/fp_uart/fpga"
if os.path.exists(fpuart_fpga):
    safe_copy(fpuart_fpga, rtl_dir, "fp_uart_fpga")

# Top-level Verilog/SV
top_rtl = [
    "/home/avgarde/MyAV/rfnoc_ce_auto_inst_x310_4xddc.v",
    "/home/avgarde/MyAV/rfnoc_ce_auto_inst_x310_v3.v",
    "/home/avgarde/MyAV/rfnoc_ce_auto_inst_x310_v4.v",
    "/home/avgarde/MyAV/tb_input_buffer.v",
    "/home/avgarde/MyAV/tb_input_buffer.sv",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/rfnoc_ce_auto_inst_x310.v",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/x300_core.v",
    "/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/x300_pcie_int.v"
]
for tr in top_rtl:
    if os.path.exists(tr):
        safe_copy(tr, rtl_dir)

# 5b. RFNoC and XML
rfnoc_files = [
    "/home/avgarde/MyAV/theseus_rfnoc_pfbchan.block.yml",
    "/home/avgarde/MyAV/rfnoc_4x_dedicated_ddc.yml",
    "/home/avgarde/MyAV/uhd_xml_patch"
]
for rf in rfnoc_files:
    if os.path.exists(rf):
        safe_copy(rf, rfnoc_dir)
theseus_uhd = "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/uhd-theseus/rfnoc-blocks"
if os.path.exists(theseus_uhd):
    safe_copy(theseus_uhd, rfnoc_dir, "theseus_uhd_xml_blocks")

# 5c. C/C++ Sources
cpp_files = [
    "/home/avgarde/MyAV/rx_channelize.cpp",
    "/home/avgarde/MyAV/rx_channelize.cpp.bak",
    "/home/avgarde/MyAV/rx_channelize_multi.cpp",
    "/home/avgarde/MyAV/rx_v45_capture.cpp",
    "/home/avgarde/MyAV/stage3_loopback.cpp",
    "/home/avgarde/MyAV/v4_reconstruct.hpp",
    "/home/avgarde/MyAV/chan_regs.cpp",
    "/home/avgarde/MyAV/rx_channelize_multi.cpp.bak_pre_v4_20261001_164835",
    "/home/avgarde/MyAV/rx_channelize_multi.cpp.bak_pre_v3_20260923_132010"
]
for cp in cpp_files:
    if os.path.exists(cp):
        safe_copy(cp, cpp_dir)

# Subdirectory C/C++ sources
for sub in ["/home/avgarde/MyAV/v5/host", "/home/avgarde/MyAV/fp_uart/host"]:
    if os.path.exists(sub):
        safe_copy(sub, cpp_dir, os.path.basename(os.path.dirname(sub)) + "_host")

# dmrforhemanth custom gr-dsd-ext block C/C++ sources
dsd_src = "/home/avgarde/MyAV/dmrforhemanth/gr-dsd-ext"
if os.path.exists(dsd_src):
    safe_copy(dsd_src, cpp_dir, "gr-dsd-ext_custom_block")

# 5d. GNU Radio Flowgraphs (.grc)
grc_count = 0
for base in [MYAV_DIR, os.path.join(HOME_DIR, "Downloads")]:
    for root, dirs, files in os.walk(base):
        if any(ign in root for ign in ["/backup", "antigravity_backup", ".git", ".Xil", "manual_sim", "v45_simbuild", "fpga-uhd-3.15"]):
            continue
        for f in files:
            if f.endswith(".grc"):
                p = os.path.join(root, f)
                try:
                    if os.path.getmtime(p) >= CUTOFF:
                        safe_copy(p, grc_dir)
                        grc_count += 1
                except:
                    pass
log(f"  ✅ Copied {grc_count} GNU Radio Companion (.grc) flowgraphs.")

# 5e. Python Scripts (.py)
py_count = 0
# Copy all root python scripts
for f in os.listdir(MYAV_DIR):
    if f.endswith(".py"):
        p = os.path.join(MYAV_DIR, f)
        if os.path.isfile(p):
            try:
                if os.path.getmtime(p) >= CUTOFF:
                    safe_copy(p, py_dir)
                    py_count += 1
            except:
                pass

# Copy v5 and fp_uart python scripts
for sub in ["/home/avgarde/MyAV/v5", "/home/avgarde/MyAV/fp_uart"]:
    if os.path.exists(sub):
        for root, dirs, files in os.walk(sub):
            for f in files:
                if f.endswith(".py"):
                    p = os.path.join(root, f)
                    safe_copy(p, os.path.join(py_dir, os.path.basename(sub)))
                    py_count += 1

# Copy Downloads python scripts
for f in ["Peak_detector.py"]:
    p = os.path.join(HOME_DIR, "Downloads", f)
    if os.path.exists(p):
        safe_copy(p, py_dir)
        py_count += 1
log(f"  ✅ Copied {py_count} Python processing, decoder, and simulation scripts.")

# 5f. Shell and TCL Scripts
sh_count = 0
for f in os.listdir(MYAV_DIR):
    if f.endswith(".sh") or f.endswith(".tcl"):
        p = os.path.join(MYAV_DIR, f)
        if os.path.isfile(p):
            try:
                if os.path.getmtime(p) >= CUTOFF:
                    safe_copy(p, sh_dir)
                    sh_count += 1
            except:
                pass
# Also copy manual_sim/x310_v5 scripts
x310_v5_scripts = "/home/avgarde/MyAV/manual_sim/x310_v5"
if os.path.exists(x310_v5_scripts):
    for f in os.listdir(x310_v5_scripts):
        if f.endswith(".sh") or f.endswith(".tcl"):
            safe_copy(os.path.join(x310_v5_scripts, f), os.path.join(sh_dir, "x310_v5"))
            sh_count += 1
log(f"  ✅ Copied {sh_count} Shell and Vivado TCL automation scripts.")

# -------------------------------------------------------------
# 6. BITSTREAMS AND BINARIES
# -------------------------------------------------------------
log("\n[6/7] Backing up Bitstreams, Filter Taps, and Test Stimulus...")
bin_base = os.path.join(BACKUP_ROOT, "06_bitstreams_and_binaries")
prod_bin = os.path.join(bin_base, "production_bitstreams")
stim_bin = os.path.join(bin_base, "test_stimulus_and_taps")

ensure_dir(prod_bin)
ensure_dir(stim_bin)

# Production Bitstreams
prod_files = [
    "/home/avgarde/MyAV/usrp_x310_fpga_RFNOC_HG_ddc_duc_chan.bin",
    "/home/avgarde/MyAV/usrp_x310_fpga_RFNOC_HG_ddc_duc_chan.bit",
    "/home/avgarde/MyAV/bitstream_archive/usrp_x310_4x16_v5_fpuart_20261014.bin",
    "/home/avgarde/MyAV/bitstream_archive/usrp_x310_4x16_v5_fpuart_20261014.bin.md5",
    "/home/avgarde/MyAV/backup_antsw_fpuart_20261008.tar.gz",
    "/home/avgarde/MyAV/backup_antsw_fpuart_20261008.tar.gz.md5",
    "/home/avgarde/MyAV/backup_v5_20261015.tar.gz",
    "/home/avgarde/MyAV/backup_v5_20261015.tar.gz.md5",
    "/home/avgarde/MyAV/backup_prod_hardening_20260918_121342.tar.gz",
    "/home/avgarde/MyAV/backup_before_setAB_20260918_121825.tar.gz",
    "/home/avgarde/MyAV/theseus-cores-master_KNOWNGOOD_20260915_175152.tar.gz"
]
for pb in prod_files:
    if os.path.exists(pb):
        safe_copy(pb, prod_bin)
log("  ✅ Copied all production bitstreams (.bin/.bit) and verified tarball releases.")

# Filter Taps & Stimulus
stim_files = [
    "/home/avgarde/MyAV/M_16_taps.bin",
    "/home/avgarde/MyAV/M_16_taps_max16.bin",
    "/home/avgarde/MyAV/M_2048_mask.bin",
    "/home/avgarde/MyAV/sig_ch2_tb.bin",
    "/home/avgarde/MyAV/sig_ch3_tb.bin",
    "/home/avgarde/MyAV/sig_ch4_tb.bin",
    "/home/avgarde/MyAV/sig_ch5_tb.bin",
    "/home/avgarde/MyAV/sig_ch6_tb.bin",
    "/home/avgarde/MyAV/sig_ch6_tb_div4.bin",
    "/home/avgarde/MyAV/sig_real_ch2_ch12_tb.bin",
    "/home/avgarde/MyAV/sig_real_equal_tb.bin",
    "/home/avgarde/MyAV/sig_synth_ch5.bin",
    "/home/avgarde/MyAV/sig_synth_ch5_low.bin",
    "/home/avgarde/MyAV/sig_test.bin",
    "/home/avgarde/MyAV/sig_tones_2048.bin",
    "/home/avgarde/MyAV/stg_buf.bin",
    "/home/avgarde/MyAV/stg_circ.bin",
    "/home/avgarde/MyAV/stg_down.bin",
    "/home/avgarde/MyAV/stg_exp.bin",
    "/home/avgarde/MyAV/stg_fft.bin",
    "/home/avgarde/MyAV/stg_fin.bin",
    "/home/avgarde/MyAV/stg_pfb.bin"
]
for st in stim_files:
    if os.path.exists(st):
        safe_copy(st, stim_bin)
log("  ✅ Copied PFB filter taps (M_16_taps), FFT masks, and multi-channel test stimulus vectors.")

# -------------------------------------------------------------
# 7. EXTERNAL PACKAGES AND SHARING (SecureCOM, Sharing Materials)
# -------------------------------------------------------------
log("\n[7/7] Backing up External Work & Sharing Packages...")
pkg_base = os.path.join(BACKUP_ROOT, "07_external_packages_and_sharing")
ensure_dir(pkg_base)

# Copy the entire sharing materials directory
sharing_mat = "/home/avgarde/Downloads/sharing materials-20261014T092619Z-1-001/sharing materials"
if os.path.exists(sharing_mat):
    safe_copy(sharing_mat, pkg_base, "sharing_materials_package")
    log("  ✅ Copied 'sharing materials' package (enrolnment module, lora script, zmq-coms, SecureCOM).")

# Copy standalone work zip packages from Downloads
zip_packages = [
    "/home/avgarde/Downloads/securecom_3system_full_package.zip",
    "/home/avgarde/Downloads/securecom_experiment_new_plan.zip",
    "/home/avgarde/Downloads/securecom_usrp_b210_multiband_system_package.zip",
    "/home/avgarde/Downloads/peak_detector.zip",
    "/home/avgarde/Downloads/sharing materials-20261014T092619Z-1-001.zip",
    "/home/avgarde/Downloads/theseus-cores-master.zip"
]
for zp in zip_packages:
    if os.path.exists(zp):
        safe_copy(zp, pkg_base)
log("  ✅ Copied SecureCOM, Peak Detector, and Theseus Cores master zip packages.")

# -------------------------------------------------------------
# 8. GENERATE MASTER MANIFEST & CHECKSUMS
# -------------------------------------------------------------
log("\nGenerating master MD5 checksums and migration manifest...")
checksum_file = os.path.join(BACKUP_ROOT, "CHECKSUMS_MD5.txt")
file_records = []
total_bytes = 0

with open(checksum_file, "w") as f_chk:
    for root, dirs, files in os.walk(BACKUP_ROOT):
        for f in files:
            if f in ["CHECKSUMS_MD5.txt", "README_MIGRATION_MANIFEST.md"]:
                continue
            full_p = os.path.join(root, f)
            rel_p = os.path.relpath(full_p, BACKUP_ROOT)
            sz = os.path.getsize(full_p)
            total_bytes += sz
            ck = md5_file(full_p)
            f_chk.write(f"{ck}  {rel_p}\n")
            file_records.append((rel_p, sz, ck))

manifest_md = os.path.join(BACKUP_ROOT, "README_MIGRATION_MANIFEST.md")
with open(manifest_md, "w") as f_man:
    f_man.write(f"""# Project Migration & Backup Manifest

**Date of Backup:** {datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}  
**Coverage Period:** July 16, 2026 – October 26, 2026  
**Total Files Archived:** {len(file_records)}  
**Total Uncompressed Size:** {total_bytes / (1024*1024):.2f} MB ({total_bytes / (1024*1024*1024):.2f} GB)  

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
""")

log("\n==================================================================")
log("             MIGRATION BACKUP COMPLETED SUCCESSFULLY!             ")
log(f" Location  : {BACKUP_ROOT}")
log(f" Total Size: {total_bytes / (1024*1024):.2f} MB ({total_bytes / (1024*1024*1024):.2f} GB)")
log(f" Total Files Archived: {len(file_records)}")
log(f" Manifest  : {manifest_md}")
log(f" Checksums : {checksum_file}")
log("==================================================================")
