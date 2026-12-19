#!/usr/bin/env python3
"""The unattended install from one end to the other in QEMU (UEFI, NVMe disk). Needs kvm, qemu, ovmf, xorriso, and tetron-netboot in the PATH; no sudo.
usage: tests/vm-unattended.py ISO [CASE...]    CASE: good, serial, sha, nogo (default: all, at the same time). ISO: see make-test-iso.sh
  good    installs, starts from the disk, logs in with the ssh key, then does it all once more on the used disk
  serial  no disk has this serial number      sha  another root filesystem is expected      nogo  nobody gives the permission
The last three must leave the disk untouched."""
import json, os, shutil, signal, socket, subprocess, sys, time
H = os.path.dirname(os.path.abspath(__file__)); REMOTE = f"{H}/../scripts/tetronos-install-remote"; W = os.path.abspath(f"{H}/../DO-NOT-COMMIT/work/unattended")
CASES = {"good": 1, "serial": 2, "sha": 3, "nogo": 4}

def qmp(d, *commands):
    s = socket.socket(socket.AF_UNIX); s.connect(f"{d}/qmp.sock"); f = s.makefile("rw"); f.readline()
    for c in ({"execute": "qmp_capabilities"}, *commands): f.write(json.dumps(c) + "\n"); f.flush(); f.readline()
    s.close()

def vm(d, iso, port):
    """The command for --start: a machine with this CD. At SIGTERM the CD goes away and the machine goes on."""
    shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.fd", f"{d}/vars.fd")
    p = subprocess.Popen(["qemu-system-x86_64", "-nodefaults", "-enable-kvm", "-cpu", "host", "-smp", "2", "-m", "2048", "-display", "none",
        "-drive", "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd", "-drive", f"if=pflash,format=raw,file={d}/vars.fd", "-serial", "none",
        "-chardev", f"file,id=c,path={d}/console.log", "-device", "pci-serial,chardev=c", "-qmp", f"unix:{d}/qmp.sock,server,nowait", "-device", "qemu-xhci",
        "-drive", f"if=none,id=d,format=raw,readonly=on,media=cdrom,file={iso}", "-device", "usb-storage,drive=d,id=cd,bootindex=1",
        "-drive", f"if=none,id=hd,format=raw,file={d}/disk.raw", "-device", "nvme,drive=hd,serial=TESTDISK1,bootindex=2",
        "-nic", f"user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:{port}-:22"], start_new_session=True)
    open(f"{d}/pid", "w").write(str(p.pid))
    def end(*_): qmp(d, {"execute": "device_del", "arguments": {"id": "cd"}}); time.sleep(1); os._exit(0)
    signal.signal(signal.SIGTERM, end); p.wait()

def kill(d):
    try: os.kill(int(open(f"{d}/pid").read()), 9); time.sleep(0.5)
    except (OSError, ValueError): pass

def case(iso, name):
    d = f"{W}/{name}"; shutil.rmtree(d, ignore_errors=True); os.makedirs(d); n = CASES[name]; port = 2240 + n; fails = 0
    def check(what, ok, info=""):
        nonlocal fails; fails += not ok; print("PASS" if ok else "FAIL", f"{name}: {what}", f"[{info}]" if info else "", flush=True)
    subprocess.run(["truncate", "-s", "12G", f"{d}/disk.raw"], check=True)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", f"{d}/key", "-C", "test"], check=True)
    hashed = subprocess.check_output(["openssl", "passwd", "-6", "test-only"], text=True).strip()
    open(f"{d}/install.toml", "w").write(f'version = 1\n[machine]\nhostname = "vmtest"\nscreen = "HDMI-A-1"\n[disk]\nserial = "{"OTHER" if name == "serial" else "TESTDISK1"}"\n[user]\nname = "tester"\n'
        f'password_hash = "{hashed}"\nssh_keys = ["{open(f"{d}/key.pub").read().strip()}"]\n' + (f'[rootfs]\nsha256 = "{"0" * 64}"\n' if name == "sha" else ""))
    def ssh(cmd):
        return subprocess.run(["ssh", "-i", f"{d}/key", "-p", str(port), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "tester@127.0.0.1", cmd], capture_output=True, text=True)
    def install(run):
        t = time.time(); start = f"{sys.executable} {H}/vm-unattended.py --vm {d} {{iso}} {port}"
        p = subprocess.Popen([sys.executable, REMOTE, "--iso", iso, "--config", f"{d}/install.toml", "--start", start, "--tty", "ttyS4", "--port", str(8940 + n), "--log", f"{d}/log{run}",
                              "--yes", "--no-ssh"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        out, _ = p.communicate(timeout=240); open(f"{d}/remote{run}.log", "w").write(out); return p.returncode, out, time.time() - t
    env = dict(os.environ)
    # The small ISO with the secrets must be gone afterwards: a runtime folder of our own shows what is left.
    env["XDG_RUNTIME_DIR"] = f"{d}/run"; os.mkdir(f"{d}/run")
    if name == "nogo":
        # A server that never finds its permission: the machine must wait, with the disk as it was.
        os.makedirs(f"{d}/bin"); real = shutil.which("tetron-netboot")
        open(f"{d}/bin/tetron-netboot", "w").write(f'#!/bin/sh\nfor a; do shift; [ "$p" = --gate ] && a=$a.never; p=$a; set -- "$@" "$a"; done\nexec {real} "$@"\n'); os.chmod(f"{d}/bin/tetron-netboot", 0o755)
        env["PATH"] = f"{d}/bin:{env['PATH']}"
    try:
        if name == "nogo":
            p = subprocess.Popen([sys.executable, REMOTE, "--iso", iso, "--config", f"{d}/install.toml", "--start", f"{sys.executable} {H}/vm-unattended.py --vm {d} {{iso}} {port}",
                "--tty", "ttyS4", "--port", str(8940 + n), "--log", f"{d}/log1", "--yes", "--no-ssh"], env=env, stdout=open(f"{d}/remote1.log", "w"), stderr=subprocess.STDOUT)
            time.sleep(60); p.terminate(); p.wait(60)
            log = open(f"{d}/log1/netboot.log").read(); check("the machine asked and got nothing", "asks for permission" in log and "got the permission" not in log)
        elif name in ("serial", "sha"):
            rc, out, t = install(1); con = open(f"{d}/console.log", errors="replace").read()
            check("ends with a failure", rc == 1 and "reports a failure" in out, f"{t:.0f} s"); check("the console says why", ("0 disks match" if name == "serial" else "SHA-256 is wrong") in con)
        if name != "good":
            check("disk untouched", subprocess.run(["cmp", "-s", "-n", str(12 << 30), f"{d}/disk.raw", "/dev/zero"]).returncode == 0); return fails
        ids = []
        for run in (1, 2):
            rc, out, t = install(run); check(f"install {run}", rc == 0, f"{t:.0f} s"); order = out.find("ISO detached"), out.find("machine: installing")
            check(f"ISO detached before the install {run}", 0 <= order[0] < order[1])
            if rc: print(out); return fails
            end = time.time() + 90; r = None; time.sleep(5)
            while time.time() < end:
                r = ssh("hostname; findmnt -no SOURCE /; cat /etc/machine-id; systemctl is-system-running; systemctl is-enabled tetronos-install-unattended")
                if "/dev/nvme0n1p4" in r.stdout: break
                time.sleep(2)
            o = (r.stdout.split() + [""] * 5)[:5]; check(f"new system {run} answers by ssh key, from the disk", o[0] == "vmtest" and o[1] == "/dev/nvme0n1p4", " ".join(o)); ids.append(o[2])
            p = ssh("sudo -n true; stat -c '%a %U' ~/.ssh ~/.ssh/authorized_keys; sudo -S -p '' true <<<test-only && echo password-ok; ls /etc/tetron/pending-invite 2>&1 | tail -1")
            check(f"password hash and key file {run}", "password-ok" in p.stdout and "700 tester\n600 tester" in p.stdout, "")
            check(f"screen option {run}", "video=HDMI-A-1:1024x768@60e" in ssh("cat /proc/cmdline").stdout)
            kill(d)
        check("the second install is a new system", ids[0] != ids[1] and all(len(i) == 32 for i in ids)); return fails
    finally:
        kill(d); left = os.listdir(f"{d}/run"); check("nothing with secrets is left", not left, " ".join(left))
        if left: sys.exit(1)

if __name__ == "__main__":
    if sys.argv[1:2] == ["--vm"]: vm(sys.argv[2], sys.argv[3], sys.argv[4]); sys.exit(0)
    if len(sys.argv) < 2: sys.exit(__doc__)
    if not shutil.which("tetron-netboot"): sys.exit("tetron-netboot is not in the PATH")
    iso, names = os.path.abspath(sys.argv[1]), sys.argv[2:] or list(CASES)
    if len(names) == 1: sys.exit(bool(case(iso, names[0])))
    ps = [subprocess.Popen([sys.executable, __file__, iso, n]) for n in names]; sys.exit(any([p.wait() for p in ps]))
