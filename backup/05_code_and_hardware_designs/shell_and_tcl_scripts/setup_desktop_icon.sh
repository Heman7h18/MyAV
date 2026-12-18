#!/bin/bash
set -e

ICON_SRC="/home/avgarde/miniconda3/envs/sdr_env/share/gnuradio/grc/freedesktop"
ICON_DEST="$HOME/.local/share/icons"
GRC_BIN="/home/avgarde/miniconda3/envs/sdr_env/bin/gnuradio-companion"
CONDA_INIT="/home/avgarde/miniconda3/etc/profile.d/conda.sh"
WRAPPER="/home/avgarde/MyAV/run_grc.sh"
DESKTOP_FILE="$HOME/Desktop/gnuradio-companion.desktop"
LOCAL_APP="$HOME/.local/share/applications/gnuradio-companion.desktop"

# Step 1: Install icons locally (no sudo needed)
echo "[1/4] Installing icons..."
mkdir -p "$ICON_DEST"
cp "$ICON_SRC/grc-icon-256.png" "$ICON_DEST/gnuradio-grc.png"

# Also install to hicolor icon theme directories
for size in 16 24 32 48 64 128 256; do
    dir="$HOME/.local/share/icons/hicolor/${size}x${size}/apps"
    mkdir -p "$dir"
    cp "$ICON_SRC/grc-icon-${size}.png" "$dir/gnuradio-grc.png"
done

# Step 2: Refresh icon cache
echo "[2/4] Refreshing icon cache..."
gtk-update-icon-cache -f "$HOME/.local/share/icons/hicolor" 2>/dev/null || true

# Step 3: Write proper wrapper script that uses the full binary path directly
echo "[3/4] Writing launch wrapper..."
cat > "$WRAPPER" << 'WEOF'
#!/bin/bash
export CONDA_SHLVL=0
source /home/avgarde/miniconda3/etc/profile.d/conda.sh
conda activate sdr_env
exec gnuradio-companion "$@"
WEOF
chmod +x "$WRAPPER"

# Step 4: Write the .desktop file (both on Desktop and in local apps)
echo "[4/4] Writing .desktop files..."

DESKTOP_CONTENT="[Desktop Entry]
Version=1.0
Type=Application
Name=GNU Radio Companion
GenericName=SDR Flowgraph Editor
Comment=GNU Radio Companion 3.10.1.1 with UHD 4.1 support
Exec=/home/avgarde/MyAV/run_grc.sh %F
Icon=/home/avgarde/.local/share/icons/gnuradio-grc.png
Terminal=false
StartupWMClass=gnuradio-companion
Categories=Development;HamRadio;Science;
Keywords=SDR;Radio;GNU;GRC;UHD;USRP;
MimeType=application/gnuradio-grc;"

# Write Desktop shortcut
echo "$DESKTOP_CONTENT" > "$DESKTOP_FILE"
chmod +x "$DESKTOP_FILE"

# Write local applications entry (for app launcher/search)
mkdir -p "$HOME/.local/share/applications"
echo "$DESKTOP_CONTENT" > "$LOCAL_APP"
chmod +x "$LOCAL_APP"

# Mark as trusted by GNOME (so it runs on double-click instead of showing text)
gio set "$DESKTOP_FILE" metadata::trusted true 2>/dev/null || true

echo ""
echo "=== Done! ==="
echo "GNU Radio Companion shortcut is ready on your Desktop."
echo "Double-click the icon to launch it!"
