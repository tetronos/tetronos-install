#!/usr/bin/env python3
"""Checks of tetronos-install-unattended that need no machine. usage: tests/test_unattended.py"""
import sys; sys.dont_write_bytecode = True
import http.server, importlib.machinery, importlib.util, json, os, pathlib, subprocess, threading, unittest
S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "tetronos-install-unattended")
l = importlib.machinery.SourceFileLoader("unattended", S); u = importlib.util.module_from_spec(importlib.util.spec_from_loader("unattended", l)); l.exec_module(u)
GOOD = """version = 1
[machine]
hostname = "nuc1"
[disk]
serial = "A1"
[user]
name = "ops"
password_hash = "$6$salt$hash./"
ssh_keys = ["ssh-ed25519 AAAA+/= me@here"]
[rootfs]
sha256 = "%s"
""" % ("a" * 64)

class Config(unittest.TestCase):
    def test_good(self):
        c = u.read_config(GOOD)
        self.assertEqual((c["disk"], c["tetron"]), ({"serial": "A1"}, {}))
        self.assertEqual(u.read_config(GOOD + '[finish]\naction = "halt"\n')["finish"]["action"], "halt")
    def test_mistakes_are_named(self):
        for old, new, say in [("version = 1", "version = 2", "version must be 1"), ("version = 1", "", "version is missing"), ("version = 1", "version = true", "version must be"),
                ("hostname =", "hostnam =", "unknown key machine.hostnam"), ("[disk]", "[disc]", "unknown section [disc]"), ('serial = "A1"', "", "never guessed"),
                ('serial = "A1"', 'serial = ""', "not empty"), ('"ops"', '"ops; rm"', "user name"), ("$6$salt$hash./", "secret", "must be a hash"),
                ("ssh-ed25519 AAAA", "AAAA", "public keys"), ("a" * 64, "a" * 63, "64 hex"), ('"nuc1"', '"nuc_1"', "hostname"), ('"nuc1"', '"nuc1"\nscreen = "a b"', "machine.screen"), ("[rootfs]", "[finish]\naction = \"wipe\"\n[rootfs]", "finish.action"),
                ("[user]", "[user", "install.toml")]:
            self.assertIn(old, GOOD)
            with self.assertRaises(u.Stop) as e: u.read_config(GOOD.replace(old, new, 1))
            self.assertIn(say, str(e.exception))

class Disk(unittest.TestCase):
    D = [dict(path=p, type=t, ro=r, model=m, serial=s) for p, t, r, m, s in [("/dev/nvme0n1", "disk", False, "KINGSTON X ", "A1"), ("/dev/sda", "disk", False, "KINGSTON X", "B2"),
         ("/dev/sdb", "disk", True, "RO", "C3"), ("/dev/loop0", "loop", False, None, None), ("/dev/zram0", "disk", False, None, None)]]
    def pick(self, **want): return u.pick_disk(want, json.dumps({"blockdevices": self.D}))
    def test_exactly_one(self):
        self.assertEqual(self.pick(serial="A1"), "/dev/nvme0n1")
        self.assertEqual(self.pick(serial="B2", model="KINGSTON X"), "/dev/sda")
        for want, n in [(dict(model="KINGSTON X"), 2), (dict(serial="C3"), 0), (dict(serial="A1", model="other"), 0), (dict(serial="A"), 0)]:
            with self.assertRaises(u.Stop) as e: self.pick(**want)
            self.assertIn(f"{n} disks match", str(e.exception)); self.assertIn("B2", str(e.exception))

class Server(unittest.TestCase):
    def test_url(self):
        self.assertEqual(u.server_url("a=b fetch=http://192.0.2.1:8931/x/filesystem.squashfs console=tty0\n"), "http://192.0.2.1:8931/x")
        self.assertRaises(u.Stop, u.server_url, "boot=live")
    def test_permission(self):
        asked = []
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self): asked.append(self.path); self.send_response(200 if len(asked) == 2 else 403); self.send_header("Content-Length", "0"); self.end_headers()
            def log_message(self, *a): pass
        s = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
        u.time.sleep = lambda n: None
        u.wait_for_go(f"http://127.0.0.1:{s.server_port}/x", 5); self.assertEqual(asked, ["/x/go"] * 2)
        self.assertRaises(u.Stop, u.wait_for_go, f"http://127.0.0.1:{s.server_port}/x", 0.2)
        s.shutdown(); s.server_close(); self.assertIsNone(u.get(f"http://127.0.0.1:{s.server_port}/x"))

class Engine(unittest.TestCase):
    def test_arguments_hold_no_secret(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            u.WORK = d; a = u.engine(u.read_config(GOOD + '[tetron]\ninvite = "INVITE"\n'), "/dev/x")
            self.assertEqual(a[-1], "/dev/x"); self.assertFalse([x for x in a if "$6$" in x or "INVITE" in x])
            self.assertEqual({os.stat(f"{d}/{f}").st_mode & 0o777 for f in os.listdir(d)}, {0o600}); self.assertEqual(len(os.listdir(d)), 3)
    def test_screen_is_passed_on(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            u.WORK = d
            self.assertNotIn("--screen", u.engine(u.read_config(GOOD), "/dev/x"))
            a = u.engine(u.read_config(GOOD.replace('"nuc1"', '"nuc1"\nscreen = "auto"')), "/dev/x"); self.assertEqual(a[a.index("--screen") + 1], "auto")
    def test_screen_option_of_the_engine(self):
        # The real function out of the engine, with a folder that looks like the one of Linux: name, status, data of a monitor.
        import tempfile
        text = pathlib.Path(S).with_name("tetronos-install").read_text(); f = text[text.index("screen_option() {"):]; f = f[:f.index("\n}\n") + 3]
        def run(screen, *outputs):
            with tempfile.TemporaryDirectory() as d:
                for name, status, edid in outputs:
                    os.makedirs(f"{d}/{name}"); pathlib.Path(f"{d}/{name}/status").write_text(status + "\n"); pathlib.Path(f"{d}/{name}/edid").write_text(edid)
                r = subprocess.run(["sh", "-euc", 'say() { echo "$*"; }; SCREEN=$1; ' + f + "screen_option", "x", screen], env={**os.environ, "TETRONOS_DRM": d}, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr); return r.stdout.strip(), r.stderr
        free = [("card0-DP-1", "disconnected", ""), ("card0-HDMI-A-1", "disconnected", ""), ("card0-HDMI-A-2", "disconnected", "")]
        self.assertEqual(run("auto", *free)[0], "video=HDMI-A-1:1024x768@60e")
        self.assertEqual(run("auto", ("card1-DP-2", "disconnected", ""))[0], "video=DP-2:1024x768@60e")
        self.assertEqual(run("auto", ("card0-HDMI-A-1", "connected", ""))[0], "video=HDMI-A-1:1024x768@60e")
        for outputs, say in ((free + [("card0-eDP-1", "connected", "EDID")], "monitor is connected at card0-eDP-1"), ([], "no graphics output")):
            out, err = run("auto", *outputs); self.assertEqual(out, ""); self.assertIn(say, err)
        self.assertEqual(run("DP-3")[0], "video=DP-3:1024x768@60e")
    def test_engine_refuses_what_is_no_hash(self):
        # Runs the real engine up to this check, in a user namespace where we are root. It ends long before any disk.
        e = os.path.join(os.path.dirname(S), "tetronos-install")
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(f"{d}/etc")
            for text, say in [("secret", "not a password hash"), ("$6$a$b;x", "not a password hash"), ("$6$a$b./", "not a block device")]:
                pathlib.Path(f"{d}/h").write_text(text + "\n")
                r = subprocess.run(["unshare", "-r", "sh", e, "--yes", "--user", "t", "--password-hash-file", f"{d}/h", "--no-boot", "--source", d, "/no/disk"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
                self.assertIn(say, r.stderr); self.assertNotEqual(r.returncode, 0)

if __name__ == "__main__": unittest.main()
