from libspec import Requirement


class InstallEngine(Requirement):
    """tetronos-install copies the running live system to a disk. The
    source is the pristine live squashfs (/run/live/rootfs/filesystem.squashfs,
    or --source DIR), never the live overlay, so no live session state
    (identity, host keys, logs, the live user) reaches the installed
    system. It needs no network. The target is a block device or, with
    --target-image FILE --size SIZE, a sparse image file (loop device),
    which gives installed-system images for VM and CI tests without
    booting an ISO. The installer is POSIX sh, root only, and refuses to
    run on a non live system unless --source is given."""


class InstallLayout(Requirement):
    """The target gets a GPT with four partitions: bios_boot 1 MiB, ESP
    512 MiB (vfat), /boot 1 GiB (ext4), root (ext4, rest of the disk).
    The same layout boots under BIOS and UEFI, so a disk moves between
    machines. /boot is a separate unencrypted partition so encryption
    (v2) only adds a step between partitioning and formatting. fstab uses
    UUIDs. The installer refuses a target that holds the live
    medium or the running root, or is smaller than 8 GiB, and unmounts any
    other mounts of the target, and never touches another disk. It
    prints the target and asks for the word yes before it writes, unless
    --yes is given."""


class InstallNoLiveLeftovers(Requirement):
    """After the copy the installer removes the live packages from the
    target (live-boot, live-boot-initramfs-tools, live-config,
    live-config-systemd, tetronos-live-config) with apt-get purge in a
    chroot, then deletes any remaining live drop-in (tetronos-autologin.conf
    of vtium@tty3 and kmsconvt@tty3, and of tty1 from an older live
    medium, /etc/live) and rebuilds the
    initramfs for every kernel, so the installed system does not boot as a
    live system and does not create the live user.
    The installer also runs the work systemd would do on the first boot of
    a changed /usr (ldconfig, the journal catalog, systemd-update-done, which
    writes /etc/.updated and /var/.updated), so the first boot of the
    installed system skips it."""


class InstallIdentityFresh(Requirement):
    """The installed system gets its own identity: /etc/machine-id is
    emptied (systemd creates it on first boot), /etc/ssh/ssh_host_* are
    regenerated with ssh-keygen -A when openssh-server is installed, and
    no /etc/tetron/secret_key exists (the tetron daemon creates it on
    first start). Hostname is --hostname; without it the engine picks
    tetronos- and four random lowercase hex digits (/dev/urandom), and the
    TUI's Hostname field starts with a name of the same form, which the user
    can change. Every machine gets its own default name because the tetron
    daemon names a mesh peer after the OS hostname, so two installs left at
    one fixed default would look alike in the peer list. The installer
    writes /etc/hosts for it."""


class InstallUser(Requirement):
    """The installer creates --user (required, no default) with
    useradd -m and the supplementary groups of the live user, and sets
    the password from --password-file (one line, plain text, read once and
    never in argv), --password-hash-file (a sha512crypt or yescrypt hash, for
    remote installs: the password never reaches the machine) or an interactive prompt. The live user does not exist
    on the target. An empty password is refused. Root login stays locked.
    Skeleton files come from /etc/skel (the Files app directories)."""


class InstallSshPolicy(Requirement):
    """SSH policy equals the live ISO (USER 2026-11-19): the service state
    of the edition is kept (sshd enabled on the Server edition, off on the
    Desktop edition) and password login is allowed because the installed
    user has a password that is not the public live password. The
    installer adds no ssh option, and no ssh key unless --ssh-keys-file is
    given (then ~/.ssh/authorized_keys of --user, 0600). It removes the live
    drop-in 40-tetronos-live-password.conf together with the live-config
    package."""


class InstallAutologinOption(Requirement):
    """--autologin makes the tetron console on tty3 (tetronos-console 0.15.0-6
    and later; TetronOS TetronosConsoleLayout) log in --user without a password:
    drop-ins /etc/systemd/system/vtium@tty3.service.d/autologin.conf (vtium)
    and kmsconvt@tty3.service.d/autologin.conf (kmscon, its fallback), like the
    live ones, with the installed user. Default off: an installed system shows
    a login prompt. The drop-ins have the name and text `tetron-wm console
    autologin` (tetron-wm WMCON-001) writes for the TetronOS units, so that
    command can show, change and remove them after the install."""


class InstallBootloader(Requirement):
    """GRUB goes on the target for both firmwares: grub-install
    --target=i386-pc on the disk (bios_boot partition) and
    --target=x86_64-efi --removable --no-nvram on the ESP (mounted at
    /boot/efi), so the disk boots on any machine without touching the NVRAM
    of the build host. grub.cfg is made with update-grub in the target
    chroot when grub-mkconfig exists there, else a static grub.cfg is
    written from the kernels in /boot (root=UUID=...). The kernel command
    line is console=tty0 console=ttyS0,115200n8 (no quiet: boot messages stay visible, as on the live system).
    The boot menu uses the live ISO theme (logo splash, green selection):
    the installer copies theme.txt and splash.png from the live medium
    (/boot/grub/live-theme and /boot/grub on /run/live/medium) to
    /boot/grub/themes/tetronos, sets GRUB_THEME and gfxterm output (serial
    stays), and keeps the plain text menu when the medium has no theme."""


class InstallCheckBeforeErase(Requirement):
    """USER 2026-12-19: the erase is gated by a verify step. step_check runs
    before anything is written, for the screen, the command line and the
    unattended install: all tools are there, the disk is a whole disk, big
    enough for this system, writable, readable at its start and end, not the
    live medium, and with --disk-serial still the same disk. The install
    medium is read completely and compared with sha256sum.txt of the ISO, so
    that a damaged stick is found while the old system is still there. On
    battery there is a warning. --check runs only this. The Confirm screen
    shows what is on the disk (partitions, Windows, BitLocker, labels) and
    takes the name of the disk only after all checks have passed."""


class InstallKeepsNetworks(Requirement):
    """The NetworkManager connections of the running live system (Wi-Fi with its
    password) are copied to the installed system, 0600 root. Not with
    --source, because they belong to another system then."""


class InstallScreenOption(Requirement):
    """--screen auto|NAME (machine.screen in install.toml) keeps a graphics
    output on without a monitor, so that a remote screen (KVM of Intel AMT) is
    not black. The kernel option video=NAME:1024x768@60e goes into
    /etc/default/grub.d/remote-screen.cfg, the file that tetron-amttui writes
    and removes too. auto takes the first output that is free (HDMI, DVI, DP,
    eDP) and does nothing when a monitor with EDID data is connected, or when
    there is no output. It never makes an install fail. Default off."""


class InstallUnattended(Requirement):
    """tetronos-install-unattended (python3, stdlib only) installs with nobody
    in front of the machine. Its unit runs only with tetronos.unattended on
    the kernel line, which only a small boot ISO of tetron-netboot has. It
    reads /extra/install.toml from that ISO into memory and unmounts the ISO.
    Unknown keys are errors. The disk is named by model or serial number and
    exactly one disk must match. The SHA-256 of the root filesystem must be
    right. It then reports the step ready and asks the HTTP server for
    permission. Without it nothing is written, and it ends after 10 minutes.
    Any failure is reported and shown on the console, and it never restarts
    the machine after a failure. tetronos-install-remote runs on the computer
    of the user: it checks the answers with the same code, makes the small
    ISO, starts the machine, detaches the ISO before it gives the permission,
    once, and waits for the new system. Secrets stay out of argv, logs and the
    kernel line. tests/vm-unattended.py runs the whole chain and its failures."""


class InstallToolsInImage( Requirement):
    """The installer ships as the deb tetronos-install, in tetronos-core or
    tetronos-suite (decided with the ISO manifest). Depends: grub-pc-bin,
    grub-efi-amd64-bin, grub-common, dosfstools, e2fsprogs, util-linux
    (sfdisk, losetup), rsync, coreutils. The installed system keeps
    grub-common so update-grub works after kernel updates."""


class InstallFirstBoot(Requirement):
    """The installer enables tetronos-firstboot.service on the target (the
    package never enables itself) and, with --invite-file FILE, copies the
    invite to /etc/tetron/pending-invite (root, 0600). The invite never
    appears in argv or in the installer log."""


class InstallTest(Requirement):
    """tests/test-install.sh ISO builds an installed image with
    --target-image from the ISO squashfs, then checks in a chroot and in
    QEMU: BIOS boot and UEFI boot of the image reach the login prompt;
    the user exists, the live user and live packages do not; the machine
    id is empty before first boot and set after; no tetron secret_key;
    ssh host keys differ between two installs; autologin off by default.
    Nothing writes to a real disk. Results go to out/."""


class InstallEncryptionLater(Requirement):
    """v1 has no encryption. The steps partition, format, mount, copy,
    chroot setup and bootloader are separate functions so a v2 encryption
    step (/home or full disk, LUKS2, cryptsetup-initramfs) is added
    between partition and format without restructuring."""


class InstallTui(Requirement):
    """tetronos-install-tui is the front end of M7: a ratatui full screen
    program (keyboard only, 16 colors, so it works on a serial console and
    under vtium or kmscon) that collects the answers and runs the engine
    (/usr/sbin/tetronos-install) as a child process. It contains no install
    logic. Screens: Disk, You (username, password twice, hostname),
    Options (autologin, optional invite file), Confirm (the user types the
    disk name), Install (step list and log), Done (r reboots, q quits).
    Disk lists every whole disk of at least 8 GiB (USB attached
    included, mounted or not) except the one holding the live medium or the
    running root, which is never offered. The engine unmounts the chosen
    disk's other mounts before writing. Messages of systemd and the kernel are
    switched off while it runs, and every screen is drawn from nothing. After a
    failure t goes back to the disk with the answers kept; all messages are in
    /run/tetronos-install.log. r restarts also when the medium is out already:
    the program is locked in memory and uses /proc/sysrq-trigger when the
    normal restart does not happen. The password reaches
    the engine only through a 0600 file in /run that is removed when the
    engine exits, never through argv. --image FILE --size SIZE skips the
    Disk screen and installs to an image file (tests). The engine path is
    TETRONOS_INSTALL_BIN or tetronos-install from PATH."""


class InstallFlashProfile(Requirement):
    """A removable or USB target gets the flash profile (USER 2026-11-21: the
    installed system was unusably slow on a USB stick). Every synced write costs tens of
    milliseconds on a flash stick, and dpkg flushes once per unpacked file
    (measured 2026-11-21: 2970 flush requests for one small install,
    668 with force-unsafe-io). The engine detects the target through
    /sys/block/DISK/removable or a USB parent, or TETRONOS_FLASH=on|off. The profile is
    noatime on the root mount in /etc/fstab and
    /etc/dpkg/dpkg.cfg.d/90-tetronos-flash with force-unsafe-io (a power cut
    during an apt run can leave a package half written). A fixed internal
    disk keeps the stock settings."""
