#!/usr/bin/env bash
set -e

DOWNLOAD_DIR="/home/avgarde/Downloads"
EXTRACT_DIR="/home/avgarde/vivado_installer_2018_3"
INSTALL_DEST="/tools/Xilinx"
PASSWORD="avgarde"

echo "========================================================"
echo "Vivado 2018.3 Automated 7-Series Installer"
echo "========================================================"

# Step 1: Wait for download to finish
echo "Monitoring Downloads folder..."
while true; do
    CRFILE=$(ls "$DOWNLOAD_DIR"/*.crdownload 2>/dev/null | head -n 1 || true)
    PARTFILE=$(ls "$DOWNLOAD_DIR"/*.part 2>/dev/null | head -n 1 || true)
    TARBALL=$(ls "$DOWNLOAD_DIR"/Xilinx_Vivado_SDK_2018.3*.tar.gz 2>/dev/null | head -n 1 || true)

    if [ -n "$CRFILE" ] || [ -n "$PARTFILE" ]; then
        ACTIVE_FILE="${CRFILE:-$PARTFILE}"
        CURR_SIZE=$(numfmt --to=iec-i --suffix=B $(stat -c %s "$ACTIVE_FILE"))
        echo "[$(date +%T)] Download in progress: $CURR_SIZE of ~21 GiB..."
        sleep 15
    elif [ -n "$TARBALL" ]; then
        echo "Found completed archive: $TARBALL"
        SIZE1=$(stat -c %s "$TARBALL")
        sleep 3
        SIZE2=$(stat -c %s "$TARBALL")
        if [ "$SIZE1" -eq "$SIZE2" ] && [ "$SIZE1" -gt 10000000000 ]; then
            echo "Download fully verified! Final size: $(numfmt --to=iec-i --suffix=B $SIZE1)"
            break
        else
            echo "[$(date +%T)] File settling: $(numfmt --to=iec-i --suffix=B $SIZE1)..."
            sleep 5
        fi
    else
        echo "[$(date +%T)] Waiting for download activity..."
        sleep 10
    fi
done

# Step 2: Extract installer
echo ""
echo "========================================================"
echo "Extracting Vivado 2018.3 installer to $EXTRACT_DIR..."
echo "========================================================"
mkdir -p "$EXTRACT_DIR"
tar -xzf "$TARBALL" -C "$EXTRACT_DIR" --strip-components=1

# Step 3: Generate headless config for 7-Series only
CONFIG_FILE="$EXTRACT_DIR/install_config.txt"
echo "Generating 7-Series only installation configuration..."

cat << 'EOF' > "$CONFIG_FILE"
Edition=Vivado HL Design Edition
Product=Vivado
Destination=/tools/Xilinx
CreateProgramGroupShortcuts=0
ProgramGroupFolder=Xilinx Design Tools
InstallOptions=
## Devices - Only 7-series enabled, all UltraScale/UltraScale+/Kria disabled:
Modules=DocNav:0,Kintex-7:1,Artix-7:1,Zynq-7000:1,Spartan-7:1,Kintex UltraScale:0,Kintex UltraScale+:0,Artix UltraScale+:0,Virtex UltraScale+:0,Zynq UltraScale+ MPSoC:0,Engineering Sample Devices:0,Install Devices for Kria SOMs and Starter Kits:0,Model Composer:0,System Generator for DSP:0
EOF

# Step 4: Run unattended installation with sudo
echo ""
echo "========================================================"
echo "Running unattended installation to $INSTALL_DEST/Vivado/2018.3..."
echo "========================================================"
echo "$PASSWORD" | sudo -S mkdir -p "$INSTALL_DEST"
cd "$EXTRACT_DIR"
echo "$PASSWORD" | sudo -S ./xsetup --agree XilinxEULA,3rdPartyEULA,WebTalkTerms --batch Install --config "$CONFIG_FILE"

# Step 5: Setup license
echo ""
echo "========================================================"
echo "Configuring license..."
echo "========================================================"
mkdir -p /home/avgarde/.Xilinx
if [ -f "/home/avgarde/Downloads/Xilinx.lic" ]; then
    cp "/home/avgarde/Downloads/Xilinx.lic" "/home/avgarde/.Xilinx/Xilinx.lic"
    echo "License copied to ~/.Xilinx/Xilinx.lic"
fi

# Step 6: Verify installation and Kintex-7 support
echo ""
echo "========================================================"
echo "Verifying Vivado 2018.3 installation..."
echo "========================================================"
source /tools/Xilinx/Vivado/2018.3/settings64.sh
vivado -version
echo "Testing Kintex-7 xc7k410t device support..."
vivado -mode batch -nolog -nojournal -eval "if {[llength [get_parts xc7k410tffg900-2]] > 0} { puts \"SUCCESS: xc7k410t part recognized!\" } else { puts \"ERROR: part missing\"; exit 1 }; exit"

echo ""
echo "Cleaning up extracted installer files to reclaim disk space..."
rm -rf "$EXTRACT_DIR"

echo "========================================================"
echo "Vivado 2018.3 installation & verification COMPLETE!"
echo "========================================================"
