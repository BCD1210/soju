"""Nexon Plug & NGM: URL protocol bridge (ngm://, ngmj://, nexonplug://), installer guards, offline service repair, and library scan."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


nexon_url = _load("nexon_url", "scripts/nexon-url.py")
install_nexon = _load("install_nexon", "scripts/install-nexon.py")
game_library = _load("game_library", "scripts/game-library.py")
nexon_trace = _load("nexon_trace", "scripts/nexon-trace.py")


class NexonTests(unittest.TestCase):
    def test_trace_correlates_process_and_exception_without_arguments(self):
        trace = nexon_trace.TraceContext()
        loaded = trace.event('00f0:00f4:trace:loaddll:build_module Loaded L"C:\\FC\\fclauncher.exe"')
        self.assertIn("fclauncher.exe", loaded)
        exc = trace.event('00f0:00f4:trace:seh:dispatch_exception code=c0000005 addr=0000000140305546')
        self.assertEqual(exc[-3:], ("pid=00f0", "tid=00f4", "fclauncher.exe"))
        trace.event('00f0:00f4:trace:seh:calling handler at 1234 code=c0000005 flags=0')
        ret = trace.event('00f0:00f4:trace:seh:handler at 1234 returned ffffffff')
        self.assertEqual(ret[:4], ("seh-handler-return", "vectored", "c0000005", "ffffffff"))
        command = trace.event('00a0:00a4:trace:process:CreateProcessInternalW app fclauncher.exe cmdline -gamecode:123 -launchgame -token:PRIVATE_TOKEN')
        self.assertEqual(command[:3], ("process-command", "fclauncher.exe", "launchgame,gamecode,token"))
        self.assertNotIn("PRIVATE_TOKEN", repr(command))
        nexon_command = trace.event('00a0:00a4:trace:process:CreateProcessInternalW app fclauncher.exe cmdline /nexonpassport:PRIVATE_TOKEN /sessionid:PRIVATE_ID')
        self.assertEqual(nexon_command[:3], ("process-command", "fclauncher.exe", "nexonpassport,sessionid"))
        self.assertNotIn("PRIVATE_", repr(nexon_command))

    def test_trace_only_records_structured_fields(self):
        secret = "passport=PRIVATE_TOKEN"
        line = '0024:trace:seh:dispatch_exception code=c0000005 flags=0 addr=0000000140001234 ' + secret
        self.assertEqual(nexon_trace.diagnostic_event(line),
                         ("exception", "c0000005", "0000000140001234"))
        self.assertIsNone(nexon_trace.diagnostic_event(secret))
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/nexon-trace.py")],
                input=(line + "\n") * 100, text=True, capture_output=True, check=True,
                env={**os.environ, "SOJU_BASE": tmp})
            logs = list((Path(tmp) / "logs").glob("nexon-runtime-trace-*.log"))
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0].stat().st_mode & 0o777, 0o600)
            self.assertNotIn("PRIVATE_TOKEN", logs[0].read_text() + result.stderr)
            self.assertEqual(len(logs[0].read_text().splitlines()), nexon_trace.MAX_REPEATS)
    def test_direct_ngm_and_ngmj_urls_route_to_ngm64(self):
        for scheme in ("ngm", "ngmj"):
            raw = f"{scheme}://launch/ -mode%3Alaunch%20-game%3A%27106566%27"
            exe, arg = nexon_url.translate_nexon_url(raw)
            self.assertEqual(exe, nexon_url.NGM_EXE)
            self.assertEqual(arg, raw)

    def test_macos_nexonplug_game_url_translates_to_windows_ngm(self):
        # Nexon's npf_ngm.js emits nexonplug://?game=... on macOS browsers (e.g. fconline.nexon.com = 106566).
        raw = "nexonplug://?game=106566&passarg=testarg&insignToken=tok123&passport=NP_ABC"
        exe, arg = nexon_url.translate_nexon_url(raw)
        self.assertEqual(exe, nexon_url.NGM_EXE)
        self.assertTrue(arg.startswith("ngm://launch/ "))
        decoded = unquote(arg[len("ngm://launch/ "):])
        self.assertIn("-mode:launch", decoded)
        self.assertIn("-game:'106566'", decoded)
        self.assertIn("-passarg:'testarg'", decoded)
        self.assertIn("-token:'NP_ABC'", decoded)
        self.assertIn("-insign_token:'tok123'", decoded)

    def test_macos_nexonplug_windows_args_strips_onmac_prefix(self):
        raw = "nexonplug://?game=589825&windowsArgs=-onMac%20-mode%3Alaunch%20-game%3A%27589825%27"
        exe, arg = nexon_url.translate_nexon_url(raw)
        self.assertEqual(exe, nexon_url.NGM_EXE)
        decoded = unquote(arg[len("ngm://launch/ "):])
        self.assertTrue(decoded.startswith("-mode:launch -game:'589825'"))
        self.assertNotIn("-onMac", decoded)

    def test_bare_nexonplug_url_opens_plug_client(self):
        exe, arg = nexon_url.translate_nexon_url("nexonplug://open")
        self.assertEqual(exe, nexon_url.PLUG_EXE)
        self.assertEqual(arg, "nexonplug://open")

    def test_invalid_or_unsafe_urls_are_rejected(self):
        for bad in ("", "https://nexon.com", "javascript:alert(1)", "ngm://launch/\ninjected",
                    "nexonplug://?game=106566;rm%20-rf"):
            with self.assertRaises(ValueError, msg=bad):
                nexon_url.translate_nexon_url(bad)

    def test_installer_guards_offline_service_repair_and_webview2_policies(self):
        self.assertEqual(install_nexon._https_url("http://platform.nexon.com/NGM/Bin/NGM64.exe"),
                         "https://platform.nexon.com/NGM/Bin/NGM64.exe")
        self.assertEqual(install_nexon._https_url(install_nexon.WV2_BOOTSTRAP_URL, allow_microsoft=True),
                         install_nexon.WV2_BOOTSTRAP_URL)
        with self.assertRaises(ValueError):
            install_nexon._https_url(install_nexon.WV2_BOOTSTRAP_URL, allow_microsoft=False)
        with self.assertRaises(ValueError):
            install_nexon._https_url("https://evil.example.com/NGM64.exe", allow_microsoft=True)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                install_nexon._safe_join(root, "../outside.dll")
            prefix = root / "nexon-bottle"
            (prefix / "drive_c").mkdir(parents=True)
            (prefix / "dosdevices").mkdir(parents=True)
            (prefix / "dosdevices/c:").symlink_to("../drive_c")
            stale_wv = prefix / "drive_c/ProgramData/Nexon/NGM/webview_x64"
            stale_wv.mkdir(parents=True)
            (stale_wv / "msedgewebview2.exe").write_bytes(b"v143")
            (prefix / "drive_c/ProgramData/Nexon/NGM/webview.zip").write_bytes(b"zip")
            # Simulate Wine's default HTTP Start=3 and NGM's Nexon Launcher Start=4/2 without DependOnService
            (prefix / "system.reg").write_text(
                '[System\\\\ControlSet001\\\\Services\\\\HTTP] 1700000000\n'
                '"Start"=dword:00000003\n\n'
                '[System\\\\ControlSet001\\\\Services\\\\Nexon Launcher] 1700000000\n'
                '"ErrorControl"=dword:00000001\n'
                '"Start"=dword:00000004\n\n'
                '[System\\\\CurrentControlSet\\\\Services\\\\edgeupdate] 1700000000\n'
                '"Start"=dword:00000002\n',
                encoding="utf-8",
            )
            (prefix / "user.reg").write_text('[Software\\\\Wine]\n"Version"="win10"\n', encoding="utf-8")

            install_nexon.prepare_nexon_prefix_offline(prefix)
            self.assertEqual(os.readlink(prefix / "dosdevices/c:"), str((prefix / "drive_c").resolve()))
            self.assertFalse(stale_wv.exists())
            self.assertFalse((prefix / "drive_c/ProgramData/Nexon/NGM/webview.zip").exists())
            sys_reg = (prefix / "system.reg").read_text(encoding="utf-8")
            self.assertIn('"Start"=dword:00000001', sys_reg)
            self.assertIn('"Start"=dword:00000002', sys_reg)
            self.assertIn('"DependOnService"=str(7):"HTTP\\0"', sys_reg)
            self.assertEqual(sys_reg.count('"Start"=dword:00000004'), 1)
            self.assertIn('"DefaultConnectionSettings"=hex:46,00', (prefix / "user.reg").read_text(encoding="utf-8"))

            # Incomplete v1/v2 prefix must report not ready so in-place upgrade runs
            self.assertFalse(install_nexon.is_nexon_ready(prefix))

        self.assertIn("[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\HTTP]\n\"Start\"=dword:00000001",
                      install_nexon.REGISTRY_CONTENT)
        self.assertIn("[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\Nexon Launcher]",
                      install_nexon.REGISTRY_CONTENT)
        self.assertIn('"ImagePath"="\\"C:\\\\ProgramData\\\\Nexon\\\\NexonLauncher\\\\x64\\\\NexonLauncher64.exe\\""',
                      install_nexon.REGISTRY_CONTENT)
        self.assertIn('"Start"=dword:00000002', install_nexon.REGISTRY_CONTENT)
        self.assertIn("[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment]",
                      install_nexon.REGISTRY_CONTENT)
        self.assertIn("WebView2\\AdditionalBrowserArguments", install_nexon.REGISTRY_CONTENT)
        self.assertIn('"SIG.exe"=', install_nexon.REGISTRY_CONTENT)
        self.assertIn("--in-process-gpu", install_nexon.REGISTRY_CONTENT)
        self.assertIn("fczf.exe\\DllOverrides", install_nexon.REGISTRY_CONTENT)

    def test_offline_repair_replaces_malformed_http_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "system.reg"
            reg.write_text(
                r"[System\\CurrentControlSet\\Services\\Nexon Launcher]" + "\n"
                + r'"DependOnService"=str(7):"H\0T\0T\0P\0\0\0\0"' + "\n"
                + '"Start"=dword:00000002\n',
                encoding="utf-8",
            )
            self.assertTrue(install_nexon.disable_services_offline(reg))
            repaired = reg.read_text(encoding="utf-8")
            self.assertIn(r'"DependOnService"=str(7):"HTTP\0"', repaired)
            self.assertNotIn(r'H\0T\0T\0P', repaired)
            self.assertFalse(install_nexon.disable_services_offline(reg))
            self.assertNotIn('"DependOnService"=hex(7)', install_nexon.REGISTRY_CONTENT)

    def test_library_discovers_installed_nexon_games_and_passes_gamecode(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            prefix = base / "nexon-bottle"
            plug = prefix / "drive_c/Nexon/NexonPlug/NexonPlug.exe"
            plug.parent.mkdir(parents=True)
            plug.write_bytes(b"plug")
            fc_dir = prefix / "drive_c/Nexon/EA SPORTS(TM) FC ONLINE"
            (fc_dir / "BlackCipher").mkdir(parents=True)
            (fc_dir / "BlackCipher/BlackCipher64.aes").write_bytes(b"ngs")
            (fc_dir / "fczf.exe").write_bytes(b"MZ" + b"\0" * 128)

            other_dir = prefix / "drive_c/Nexon/CustomNexonGame"
            other_dir.mkdir(parents=True)
            (other_dir / "game.exe").write_bytes(b"MZ" + b"\0" * 128)
            (prefix / "system.reg").write_text(
                '[Software\\\\Wow6432Node\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\abc123] 1700000000\n'
                '"DisplayName"="Custom Nexon Title"\n'
                '"InstallLocation"="C:\\\\Nexon\\\\CustomNexonGame"\n'
                '"UninstallString"="\\"C:\\\\Nexon\\\\CustomNexonGame\\\\NGM64.exe\\" -mode:uninstall -game:999888 -service:0"\n',
                encoding="utf-8",
            )

            lib = game_library.Library(base)
            result = lib.scan()
            games = {g["id"]: g for g in result["games"]}
            self.assertEqual(len(games), 2)

            fc = games["nexon:EA_SPORTS_TM_FC_ONLINE"]
            self.assertEqual(fc["platform"], "nexon")
            self.assertEqual(fc["title"], "EA SPORTS(TM) FC ONLINE")
            self.assertIsNone(fc["issue"])
            self.assertIsNone(fc["blocked"])
            self.assertIn("Nexon Game Security", fc["note"])
            self.assertEqual(lib.command(fc["id"])[-3:], ["nexon", "-gamecode:106566", "-launchgame"])

            custom = games["nexon:CustomNexonGame"]
            self.assertEqual(custom["title"], "Custom Nexon Title")
            self.assertEqual(lib.command(custom["id"])[-3:], ["nexon", "-gamecode:999888", "-launchgame"])


if __name__ == "__main__":
    unittest.main()
