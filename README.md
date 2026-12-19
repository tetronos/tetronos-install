# tetronos-install

The installer of [TetronOS](https://github.com/tetronos/tetron-os): copies the running live system to a disk. GPT with bios_boot, ESP, /boot and root (ext4), the user, GRUB for BIOS and UEFI (the TetronOS logo menu, white on black when the logo can not draw), the ssh policy of the live ISO. USB and removable targets get a flash profile (noatime, fewer syncs). No network needed.

- `scripts/tetronos-install`: the engine (POSIX sh). `tetronos-install --help`.
- `tetronos-install-tui`: the full screen front end (Rust, ratatui), static musl. The boot menu entry "Install TetronOS" starts it on tty1 (`packaging/files/tetronos-install-tui.service`); when it ends, the screen shows the tetron console on tty3.

- `scripts/tetronos-install-unattended`: installs with nobody in front of the machine, from a small ISO made by [tetron-netboot](https://github.com/tetronos/tetron-netboot). Runs only with `tetronos.unattended` on the kernel line.
- `scripts/tetronos-install-remote`: the command on your own computer that does all of it, for example over Intel AMT with [tetron-amttui](https://github.com/tetronos/tetron-amttui). `--help` explains the steps.

**How to use it:** [HOWTO: install TetronOS on a computer](docs/HOWTO_TetronOS_install_to_disk_with_the_installer_screen_or_remotely.md)

## Unattended install

```sh
tetronos-install-remote --iso TETRONOS.iso --config install.toml --amt NAME --tty ttyS4 --ioport 0x30a0
```

```toml
version = 1

[machine]
hostname = "nuc1"                  # optional
screen = "auto"                    # optional: a picture without a monitor, for a remote screen. Or a name such as "HDMI-A-1"

[disk]                             # ERASED. Exactly one disk must match. One of the two is enough
model = "DISK MODEL"
serial = "SERIAL NUMBER"

[user]
name = "ops"
password_hash = "$6$..."           # from: openssl passwd -6
ssh_keys = ["ssh-ed25519 ..."]     # optional

[tetron]
invite = "..."                     # optional, joins this network at the first start

[finish]
action = "reboot"                  # optional: reboot, poweroff or halt
```

The ISO is detached before the disk is erased, and the permission to erase is given once. If the answers, the disk or the download are wrong, the disk stays as it was.

## Install

TetronOS live ISOs carry it. The `.deb` (amd64) is attached to each release and is in the [tetronos apt repository](https://tetronos.github.io/apt/) as `tetronos-install`.

## Build and test

```sh
cargo build --release --target x86_64-unknown-linux-musl
cargo test
tests/test_unattended.py              # checks of the unattended install, no machine needed
tests/vm-unattended.py ISO            # the whole unattended install in a VM, and its failures
tests/vm-install.py ISO bios|uefi     # install from a live ISO in a VM onto a second disk, then boot it
```

A release is a version bump in `Cargo.toml` merged to main (or a `v*` tag): the workflow builds the static binary and the `.deb` with [tetron-packaging](https://github.com/tetronos/tetron-packaging).

## License

MPL-2.0, see `LICENSE`.
