#!/usr/bin/env bash
# ==============================================================================
# Antigravity Full Backup Creation Tool
# Captures: Agent data (Chats, Brain, Knowledge), IDE Config, and Extensions
# ==============================================================================

set -e

DATE_STR=$(date +%Y-%m-%d_%H%M%S)
BACKUP_BASE_DIR="${1:-$HOME/MyAV/antigravity_backup_${DATE_STR}}"

echo "=========================================================="
echo "          Antigravity Full Backup Tool                   "
echo "=========================================================="
echo "Destination: ${BACKUP_BASE_DIR}"
echo ""

mkdir -p "${BACKUP_BASE_DIR}/gemini_antigravity"
mkdir -p "${BACKUP_BASE_DIR}/config_Antigravity"
mkdir -p "${BACKUP_BASE_DIR}/dot_antigravity"

# 1. Backup Gemini Agent State (Brain, Chats, Knowledge, Settings)
echo "[1/3] Backing up Gemini Antigravity Agent state..."
if [ -d "$HOME/.gemini/antigravity-ide" ]; then
    rsync -av --update "$HOME/.gemini/antigravity-ide/" "${BACKUP_BASE_DIR}/gemini_antigravity/"
fi
if [ -d "$HOME/.gemini/antigravity" ]; then
    rsync -av --update "$HOME/.gemini/antigravity/" "${BACKUP_BASE_DIR}/gemini_antigravity/"
fi

# 2. Backup IDE Configuration (User settings, keybindings, workspace storage)
echo "[2/3] Backing up Antigravity IDE configuration..."
if [ -d "$HOME/.config/Antigravity IDE" ]; then
    rsync -av --update "$HOME/.config/Antigravity IDE/" "${BACKUP_BASE_DIR}/config_Antigravity/"
fi
if [ -d "$HOME/.config/Antigravity" ]; then
    rsync -av --update "$HOME/.config/Antigravity/" "${BACKUP_BASE_DIR}/config_Antigravity/"
fi

# 3. Backup Extensions & argv.json
echo "[3/3] Backing up Antigravity extensions & plugins..."
if [ -d "$HOME/.antigravity-ide" ]; then
    rsync -av --update "$HOME/.antigravity-ide/" "${BACKUP_BASE_DIR}/dot_antigravity/"
fi
if [ -d "$HOME/.antigravity" ]; then
    rsync -av --update "$HOME/.antigravity/" "${BACKUP_BASE_DIR}/dot_antigravity/"
fi

# Copy restore.sh into backup directory
if [ -f "$HOME/MyAV/antigravity_backup_2026-09-01/restore.sh" ]; then
    cp "$HOME/MyAV/antigravity_backup_2026-09-01/restore.sh" "${BACKUP_BASE_DIR}/restore.sh"
    chmod +x "${BACKUP_BASE_DIR}/restore.sh"
fi

# Create tar.gz archive
TAR_FILE="${BACKUP_BASE_DIR}.tar.gz"
echo ""
echo "Creating compressed archive: ${TAR_FILE}..."
tar -czf "${TAR_FILE}" -C "${BACKUP_BASE_DIR}" .

echo ""
echo "✅ Backup completed successfully!"
echo " • Backup directory : ${BACKUP_BASE_DIR} ($(du -sh "${BACKUP_BASE_DIR}" | cut -f1))"
echo " • Compressed tarball: ${TAR_FILE} ($(du -sh "${TAR_FILE}" | cut -f1))"
