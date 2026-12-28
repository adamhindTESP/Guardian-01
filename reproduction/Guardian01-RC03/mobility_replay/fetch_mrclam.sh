#!/usr/bin/env bash
# Fetch UTIAS MR.CLAM Dataset 6 (iRobot Create, 4 MB zip) directly from upstream.
# We do NOT redistribute raw UTIAS rows because the upstream page lists no
# redistribution license (citation only: Leung et al., IJRR 2011).
set -euo pipefail

DEST="${1:-./mrclam_data}"
mkdir -p "$DEST"

echo "Downloading UTIAS MR.CLAM Dataset 6 from upstream FTP..."
wget -q --show-progress -O "$DEST/MRCLAM_Dataset6.zip" \
  "ftp://asrl3.utias.utoronto.ca/MRCLAM/MRCLAM_Dataset6.zip"

unzip -o -q "$DEST/MRCLAM_Dataset6.zip" -d "$DEST"
echo "Extracted to $DEST. Run replay with:"
echo "  python3 mobility_replay/replay.py --out out --mrclam-dir \"$DEST/MRCLAM_Dataset6\""
