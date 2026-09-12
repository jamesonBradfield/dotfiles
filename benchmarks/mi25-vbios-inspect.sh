#!/bin/bash
# MI25 VBIOS: INSPECT + BACKUP ONLY (no writes to the card). Run: sudo bash ~/benchmarks/mi25-vbios-inspect.sh
# Step 2 (the actual flash) is deliberately NOT in this script - it needs the adapter index
# confirmed from the output below, plus a verified ROM source and a recovery plan.
set -u
DEV=/sys/class/drm/card1/device
OUT=/mnt/newvolume/mi25-firmware
STAMP=$(date +%Y%m%d-%H%M)
mkdir -p "$OUT"
PCI=$(basename "$(readlink -f $DEV)" 2>/dev/null)

echo "=============================================================="
echo " 1) ADAPTER LIST  (identify the MI25 index HERE, before any write)"
echo "=============================================================="
amdvbflash -i 2>&1 | tee "$OUT/adapters-$STAMP.txt"
echo
echo "   ^ Confirm: the MI25 is 1002:6860 / 'Vega 10 [Instinct MI25]'."
echo "     WRITE DOWN its index. Do NOT assume 0 - the 7700XT is in this box too."
echo "     Note whether the 7700XT appears: if it does, a wrong index bricks the good card."

echo
echo "=============================================================="
echo " 2) BACKUP via sysfs (independent of the tool's index numbering)"
echo "=============================================================="
echo "pci=$PCI  rom-attr-size=$(stat -c%s $DEV/rom 2>/dev/null) bytes"
echo "identity: $(lspci -nn -s 06:00.0 2>/dev/null | sed 's/^[^ ]* //')"
echo 1 > "$DEV/rom" || { echo "cannot map ROM (driver may need unbinding)"; exit 1; }
if cat "$DEV/rom" > "$OUT/mi25-stock-$STAMP.rom"; then
    echo 0 > "$DEV/rom"
    SZ=$(stat -c%s "$OUT/mi25-stock-$STAMP.rom")
    echo "dumped: $OUT/mi25-stock-$STAMP.rom  ($SZ bytes, $((SZ/1024)) KB)"
else
    echo 0 > "$DEV/rom"; echo "DUMP FAILED"; exit 1
fi
sha256sum "$OUT/mi25-stock-$STAMP.rom" | tee "$OUT/mi25-stock-$STAMP.sha256"

echo
echo "--- header sanity (expect '55aa' at 0x00 and 'PCIR' around 0x30-0x80)"
xxd -l 16 "$OUT/mi25-stock-$STAMP.rom"
xxd -l 160 "$OUT/mi25-stock-$STAMP.rom" | grep -i pcir || echo "  (PCIR not in first 160B - normal for some images; size+hash matter most)"
strings -n 6 "$OUT/mi25-stock-$STAMP.rom" | grep -iE 'vega|mi25|instinct|amd' | head -4

echo
echo "--- cross-check: also save via the tool (needs the index from step 1)"
echo "    sudo amdvbflash -s <MI25_INDEX> $OUT/mi25-stock-tool-$STAMP.rom"
echo "    then: sha256sum both files - if they differ, investigate BEFORE flashing."

echo
echo "=============================================================="
echo " NEXT (do not run yet):"
echo "   flash:  sudo amdvbflash -f -p <MI25_INDEX> <verified-rom>"
echo "   prereq: ROM source decided (prefer power-table-only edit of THIS rom),"
echo "           copy of the backup on a USB stick,"
echo "           and a CH341A + SOP-8 clip on hand for recovery."
echo "   note:   the 7700XT drives the display - a bricked MI25 does NOT kill the PC."
echo "=============================================================="
