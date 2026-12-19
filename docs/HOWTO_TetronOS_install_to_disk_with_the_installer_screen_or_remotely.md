# HOWTO: install TetronOS on a computer

Two ways. With the installer screen you sit in front of the computer and answer a few questions. The remote install does the same over the network, with the answers in a file and nobody at the computer.

**Both erase the whole disk that you choose.** There is no dual boot yet. Make a backup of everything on the computer that you want to keep. A second disk or a USB stick in the computer is not touched.

## 1. What you need

- A 64-bit PC (amd64) with a disk of at least 8 GB. BIOS and UEFI both work.
- **Secure Boot off** (in the BIOS setup). The boot loader is not signed yet.
- The ISO, Server or Desktop: https://github.com/tetronos/tetron-os/releases
- For the installer screen: a USB stick that may be erased, 2 GB or more.

## 2. Write the ISO to a USB stick

On Linux, in the folder of the download:

```sh
sha256sum -c tetronos-*.iso.sha256     # must say OK
lsblk -d -o NAME,SIZE,TRAN,MODEL       # find the stick by its size and model, for example sdb
sudo dd if=NAME_OF_THE.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

Replace `sdX` with the name of the stick. `dd` erases it without asking, so look twice. `conv=fsync` waits until everything is really written.

## 3. With the installer screen

1. Put the stick in and start the computer from it. Most computers show a menu for that with F12, F11, F10, F8 or Esc right after switching on.
2. Choose **Install TetronOS** in the menu. The menu starts the live system after 20 seconds, so be quick, or press a key to stop the clock.
3. **Disk**: Up and Down, then Enter. The stick itself is never in the list.
4. **You**: user name, password twice, and the name of the computer. Enter goes to the next field. The keyboard layout is US English here and on the new system.
5. **Options**: autologin, and the path of a file with a tetron invite. Both can stay as they are.
6. **Check and confirm**: it shows what is on the disk now, for example Windows, and checks the disk and the whole install medium. That can take a minute. Only when everything is right you can type the name of the disk, for example `nvme0n1`, and Enter erases it. Nothing was written until here, Esc goes back.
7. It takes about a minute on an SSD. Press `r`, and take the stick out when the screen goes dark.

If something fails, `t` tries again with your answers, and all messages are in `/run/tetronos-install.log`.

### Try it first, and take the Wi-Fi along

Start the live system instead (first entry of the menu). Log in with `tetronos` / `tetronos`, connect to your Wi-Fi with `nmtui`, and look around. Then open **Install TetronOS**, the icon on the desktop, or Ctrl+Space, Space and type its name. In a terminal it is `sudo tetronos-install-tui`.

The Wi-Fi networks of the live system, with their passwords, are then on the new system as well. With "Install TetronOS" from the boot menu there are none, so set up the Wi-Fi after the first login with `nmtui`.

## 4. The first start

- The desktop is on Ctrl+Alt+F3, a plain login on Ctrl+Alt+F1. Log in with the user you made. There is no default password, and `root` can not log in. `sudo` works with your password.
- Updates: `sudo apt update && sudo apt upgrade`
- SSH is on in the Server edition and off in the Desktop edition. Switch it on: `sudo systemctl enable --now ssh`
- Join a tetron network: `tetron join INVITE`
- From Server to Desktop: `sudo apt install tetronos-desktop`

## 5. Remotely, with nobody at the computer

For computers with Intel AMT (vPro), started by [tetron-amttui](https://tetronos.github.io/tetron-amttui/). Your own computer makes a small ISO, starts the machine from it over the network, and serves the rest.

```sh
sudo apt install tetron-amttui tetron-netboot      # from https://tetronos.github.io/apt/
git clone https://github.com/tetronos/tetronos-install
```

1. Set up AMT on the machine and add it to tetron-amttui, sections 2 to 5 of the [AMT howto](https://tetronos.github.io/tetron-amttui/howto.html).
2. Write the answers into `install.toml`, and `chmod 600 install.toml`. The README of this repository lists all keys:

```toml
version = 1

[machine]
hostname = "lab-nuc"
screen = "auto"                    # a picture without a monitor, for a remote screen

[disk]                             # ERASED. From: lsblk -d -o NAME,MODEL,SERIAL,SIZE
serial = "SERIAL NUMBER"

[user]
name = "alex"
password_hash = "$6$..."           # from: openssl passwd -6
ssh_keys = ["ssh-ed25519 ..."]
```

3. Start it. `NAME` is the name of the machine in tetron-amttui. `--tty` and `--ioport` are the serial port of AMT, see section 7 of the AMT howto.

```sh
tetronos-install/scripts/tetronos-install-remote --iso TETRONOS.iso --config install.toml --amt NAME --tty ttyS4 --ioport 0x30a0
```

It shows which disk will be erased and waits for `yes`. The machine is switched off hard if it is on. If the answers, the disk or the download are wrong, the disk stays as it was. It ends when the new system answers over SSH, after about 12 minutes.

## 6. When something goes wrong

| Problem | What to do |
|---|---|
| The computer does not start from the stick | Secure Boot off; choose the stick in the start menu of the computer; write the stick again |
| "No usable disk found" | The disk is smaller than 8 GB, or the BIOS hides it: set the storage mode from RAID or Intel RST to AHCI. Windows on that disk may not start after that change |
| "The install medium is damaged" | Write the ISO again, better to another stick, and check the download first (section 2). Your disk was not changed |
| The installer comes again after the restart | The computer started from the stick. Take it out and restart |
| The new system does not start | Choose the disk in the start menu of the computer |
| The password is not accepted | It was typed with the US layout |
| Remote: "0 disks match" | Model and serial number must be exactly as `lsblk` shows them. The console of the machine lists the disks that are there |
