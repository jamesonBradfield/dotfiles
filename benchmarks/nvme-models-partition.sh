#!/bin/bash
# Create a fast NVMe partition for models in the existing 93 GiB unallocated gap.
# Nothing existing is resized, moved, or reformatted: p1-p6 are untouched. GPT, 128 slots.
#   sudo bash ~/benchmarks/nvme-models-partition.sh
set -euo pipefail
DEV=/dev/nvme0n1
START=781574144          # sectors; exactly where p6 ends (400.165 GB), 1 MiB aligned
MNT=/mnt/nvme
PART=${DEV}p7
LABEL=fastmodels

echo "=== 0) sanity: verify the gap is still there and nothing has changed"
read -r s6 n6 < <(cat /sys/block/nvme0n1/nvme0n1p6/start /sys/block/nvme0n1/nvme0n1p6/size)
END6=$(( s6 + n6 ))
DISK=$(cat /sys/block/nvme0n1/size)
echo "  p6 ends at sector $END6  ($(( END6 / 2048 )) MiB)"
echo "  disk size     sector $DISK  ->  free $(( (DISK - END6) / 2097152 )) GiB after p6"
echo "  new partition starts at $START"
[ "$START" -ge "$END6" ] || { echo "ABORT: start would overlap existing partitions"; exit 1; }
[ ! -e "$PART" ] || { echo "ABORT: $PART already exists - nothing done"; exit 1; }
mountpoint -q "$MNT" && { echo "ABORT: $MNT is already a mountpoint"; exit 1; }

echo "=== 1) create partition p7"
parted -s "$DEV" unit s mkpart primary ext4 "$START" 100%
partprobe "$DEV" 2>/dev/null || true
sleep 2
lsblk "$DEV" | tail -4

echo "=== 2) format ext4 (label $LABEL, 1% reserved)"
mkfs.ext4 -q -L "$LABEL" -m 1 "$PART"
blkid "$PART"

echo "=== 3) mount at $MNT + persist in fstab"
mkdir -p "$MNT"
UUID=$(blkid -s UUID -o value "$PART")
if ! grep -q "$UUID" /etc/fstab; then
  cp /etc/fstab "/etc/fstab.bak-$(date +%Y%m%d-%H%M)"
  echo "UUID=$UUID  $MNT  ext4  defaults,noatime  0 2" >> /etc/fstab
  echo "  fstab updated (backup: /etc/fstab.bak-*)"
fi
mount -a
chown jamesontb:jamesontb "$MNT"
chmod 755 "$MNT"

echo "=== 4) result"
df -h "$MNT" | tail -1
findmnt "$MNT"
echo
echo "NEXT: move the models (no sudo needed, runs as you) - I'll do this:"
echo "  mkdir -p $MNT/models/dirk-9b"
echo "  mv /mnt/ai/models/gguf/dirk-9b/release/*.gguf $MNT/models/dirk-9b/"
echo "  mv ~/Downloads/Tiel-Coder-35B-A3B-MTP-UD-IQ3_XXS.gguf $MNT/models/"
echo "  then update llama-swap paths and re-measure the cold load (target: seconds, was >180 s)"
