#!/usr/bin/env python3
"""Install with the screen installer the way a person does: boot menu, keys, restart from the disk, login. In QEMU, with a picture of each step.
usage: tests/vm-tui-install.py ISO OUTDIR [bios|uefi] [--pull-first] [--windows] [--from-desktop]
  The ISO is a USB stick. It is pulled out when the machine restarts, with --pull-first before the restart is asked for.
     needs kvm, qemu, ovmf; no sudo"""
import json, os, shutil, socket, subprocess, sys, time
iso, out, fw = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), next((x for x in sys.argv[3:] if x in ("bios", "uefi")), "uefi")
os.makedirs(out, exist_ok=True); sock, disk = f"{out}/q.sock", f"{out}/disk.raw"
for f in (sock, disk): os.path.exists(f) and os.remove(f)
subprocess.run(["truncate", "-s", "20G", disk], check=True)
if "--windows" in sys.argv:   # a disk that looks like the one of a Windows PC
    subprocess.run(["sfdisk", "-q", disk], input="label: gpt\nsize=100MiB, type=uefi\nsize=16MiB, type=E3C9E316-0B5C-4DB8-817D-F92DF00215AE\nsize=15GiB, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7\nsize=700MiB, type=DE94BBA4-06D1-4D4D-A16A-BFD50179D6AC\n", text=True, check=True)
    for start, size, cmd in ((1, 100, ["mkfs.vfat", "-n", "SYSTEM"]), (117, 15360, ["mkntfs", "-q", "-F", "-Q", "-L", "Windows"]), (15477, 700, ["mkntfs", "-q", "-F", "-Q", "-L", "Recovery"])):
        subprocess.run(["truncate", "-s", f"{size}M", f"{out}/p"], check=True); subprocess.run([*cmd, f"{out}/p"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["dd", f"if={out}/p", f"of={disk}", "bs=1M", f"seek={start}", "conv=notrunc,sparse", "status=none"], check=True); os.remove(f"{out}/p")
a = ["qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-smp", "4", "-m", "4096", "-device", "virtio-vga", "-display", "none", "-serial", f"file:{out}/serial.log",
     "-qmp", f"unix:{sock},server,nowait", "-nic", "user,model=virtio-net-pci", "-drive", f"if=none,id=hd,format=raw,file={disk}", *(["-device", "nvme,drive=hd,serial=TUITEST,bootindex=2"] if fw == "uefi" else ["-device", "ich9-ahci,id=ahci", "-device", "ide-hd,drive=hd,bus=ahci.0,bootindex=2"]),
     "-device", "qemu-xhci", "-drive", f"if=none,id=stick,format=raw,readonly=on,file={iso}", "-device", "usb-storage,drive=stick,id=stick0,bootindex=1"]
if fw == "uefi":
    shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.fd", f"{out}/vars.fd")
    a += ["-drive", "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd", "-drive", f"if=pflash,format=raw,file={out}/vars.fd"]
q = subprocess.Popen(a); time.sleep(1); s = socket.socket(socket.AF_UNIX); s.connect(sock); f = s.makefile("rw"); f.readline()
def c(x, **k):
    f.write(json.dumps({"execute": x, "arguments": k}) + "\n"); f.flush()
    while True:
        r = json.loads(f.readline())
        if "return" in r or "error" in r: return r
SPECIAL = {" ": ["spc"], "-": ["minus"], "\n": ["ret"], "\t": ["tab"], "/": ["slash"], ".": ["dot"]}
def key(*codes): c("send-key", keys=[{"type": "qcode", "data": k} for k in codes]); time.sleep(.12)
def text(t):
    for ch in t: key(*(SPECIAL.get(ch) or (["shift", ch.lower()] if ch.isupper() else [ch])))
n = 0
def shot(name):
    global n; c("screendump", filename=f"{out}/{n:02d}-{name}.png", format="png"); print(time.strftime("%H:%M:%S"), f"{n:02d}-{name}", flush=True); n += 1
serial = lambda: open(f"{out}/serial.log", errors="replace").read()
def wait(what, t, since=0):
    end = time.time() + t
    while time.time() < end:
        if what in serial()[since:]: return True
        time.sleep(1)
    print("NOT SEEN on the serial port:", what, flush=True); return False
try:
    c("qmp_capabilities"); time.sleep(9); shot("boot-menu")
    if "--from-desktop" in sys.argv: key(*(["l"] if fw == "uefi" else ["down"])); time.sleep(.5); fw == "uefi" or key("ret")
    elif fw == "uefi": key("i")
    else: key("down"); time.sleep(.5); key("down"); time.sleep(.5); key("ret")
    wait("login:", 150); time.sleep(12)
    if "--from-desktop" in sys.argv:   # the icon, then the launcher search, in tetron-wm of the live system
        time.sleep(10); shot("live-desktop"); key("ctrl", "spc"); time.sleep(.5); key("spc"); time.sleep(1.5); text("install tetr"); time.sleep(1.5); shot("search"); key("ret"); time.sleep(6)
    shot("disk")
    key("ret"); time.sleep(1); shot("you-empty")
    text("alex\tSecret12\tSecret12\t"); time.sleep(.5); shot("you"); key("ret"); time.sleep(1); shot("options"); key("ret"); time.sleep(1); shot("confirm")
    for k in range(40):   # the checks read the whole stick: wait until the picture has not changed for 10 s
        c("screendump", filename=f"{out}/now.png", format="png"); x = open(f"{out}/now.png", "rb").read(); y = x if k == 0 else y
        calm = 0 if k == 0 or x != y else calm + 1; y = x
        if calm >= 4: break
        time.sleep(2.5)
    shot("checked")
    text("nvme0n1" if fw == "uefi" else "sda"); time.sleep(.5); shot("confirm-typed"); t0 = time.time(); key("ret"); time.sleep(6); shot("installing")
    # The end shows on the screen only: wait until the picture stays the same for 25 s.
    last, same = b"", 0
    while time.time() - t0 < 900 and same < 5:
        time.sleep(5); c("screendump", filename=f"{out}/now.png", format="png"); now = open(f"{out}/now.png", "rb").read(); same = same + 1 if now == last else 0; last = now
    print(f"install ended after about {time.time() - t0 - 25:.0f} s", flush=True); shot("done")
    since = len(serial()); first = "--pull-first" in sys.argv
    if first: print("stick out:", c("device_del", id="stick0")); time.sleep(3)
    key("r")
    if not first: time.sleep(2); print("stick out:", c("device_del", id="stick0"))
    ok = wait("login:", 180, since); time.sleep(15); shot("new-system")
    key("ctrl", "alt", "f3"); time.sleep(6); shot("tty3"); text("alex\n"); time.sleep(2); text("Secret12\n"); time.sleep(12); shot("logged-in")
    print("new system started:", ok)
finally:
    if "--keep" not in sys.argv: q.kill(); q.wait()
