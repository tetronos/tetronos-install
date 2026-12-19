#!/bin/sh
# Put the scripts and units of this checkout into a released TetronOS ISO, for tests without a release. Only the output file is written.
# usage: sudo tests/make-test-iso.sh IN.iso OUT.iso      needs squashfs-tools, xorriso, about 2 GB next to OUT.iso
set -eu
here=$(cd "$(dirname "$0")/.." && pwd); in=$1; out=$2
[ ! -e "$out" ] || { echo "$out exists" >&2; exit 1; }
w=$(mktemp -d "$(dirname "$out")/make-test-iso.XXXXXX"); trap 'rm -rf "$w"' EXIT
xorriso -osirrox on -indev "$in" -extract /live/filesystem.squashfs "$w/in.sq" 2>/dev/null
unsquashfs -q -n -d "$w/root" "$w/in.sq"
install -m 0755 "$here/scripts/tetronos-install" "$here/scripts/tetronos-install-unattended" "$w/root/usr/sbin/"
tui="$here/target/x86_64-unknown-linux-musl/release/tetronos-install-tui"
[ ! -x "$tui" ] || install -m 0755 "$tui" "$w/root/usr/sbin/"
install -m 0644 "$here/packaging/files/tetronos-install-unattended.service" "$here/packaging/files/tetronos-install-tui.service" "$w/root/usr/lib/systemd/system/"
# what `systemctl enable` does; the image build does it for the other units of the installer
mkdir -p "$w/root/etc/systemd/system/graphical.target.wants"
ln -sf /usr/lib/systemd/system/tetronos-install-unattended.service "$w/root/etc/systemd/system/graphical.target.wants/"
mksquashfs "$w/root" "$w/filesystem.squashfs" -quiet -no-progress -comp zstd -Xcompression-level 6
xorriso -indev "$in" -outdev "$out" -map "$w/filesystem.squashfs" /live/filesystem.squashfs -boot_image any replay 2>&1 | grep -E 'FAILURE|completed successfully'
[ -z "${SUDO_UID:-}" ] || chown "$SUDO_UID:$SUDO_GID" "$out"
