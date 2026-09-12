#!/bin/bash
# MI25 VBIOS backup - run BEFORE any flash attempt. Root required: sudo bash /tmp/mi25-vbios-backup.sh
set -e
DEV=/sys/class/drm/card1/device
OUT=/mnt/newvolume/mi25-firmware
mkdir -p "$OUT"
STAMP=$(date +%Y%m%d-%H%M)

echo "=== current identity"
lspci -nn -s 06:00.0 2>/dev/null || lspci -nn | grep -i '6860\|vega'
echo "power cap: $(cat $DEV/hwmon/hwmon1/power1_cap 2>/dev/null)"

echo "=== dumping live VBIOS via sysfs ($DEV/rom)"
echo 1 > "$DEV/rom"
if cat "$DEV/rom" > "$OUT/mi25-stock-$STAMP.rom"; then
    echo 0 > "$DEV/rom"
else
    echo 0 > "$DEV/rom"; echo "DUMP FAILED"; exit 1
fi
SIZE=$(stat -c%s "$OUT/mi25-stock-$STAMP.rom")
echo "dumped: $OUT/mi25-stock-$STAMP.rom ($SIZE bytes)"
# Vega VBIOS images are commonly 128KB or 256KB; validate by header magic, not size.
if ! xxd -l 2 -p "$OUT/mi25-stock-$STAMP.rom" | grep -qi '^55aa'; then
    echo "WARNING: ROM header does not start with 55AA - dump may be invalid."
fi

sha256sum "$OUT/mi25-stock-$STAMP.rom" | tee "$OUT/mi25-stock-$STAMP.sha256"

echo "=== ROM header sanity (expect 55 AA and PCIR)"
xxd -l 64 "$OUT/mi25-stock-$STAMP.rom" | head -3
strings -n 8 "$OUT/mi25-stock-$STAMP.rom" | grep -iE 'AMD|Vega|MI25|polaris|WX' | head -5

echo
echo "Keep this file OFF the boot-critical disk. If a flash ever bricks the card,"
echo "recovery = restore this ROM with a CH341A SPI programmer on the VBIOS chip."
