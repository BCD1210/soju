"""Nexon Plug & NGM: URL protocol bridge (ngm://, ngmj://, nexonplug://), installer guards, and library scan."""
import importlib.util
import os
from pathlib import Path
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


class NexonTests(unittest.TestCase):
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

    def test_installer_guards_and_registry_defaults(self):
        self.assertEqual(install_nexon._https_url("http://platform.nexon.com/NGM/Bin/NGM64.exe"),
                         "https://platform.nexon.com/NGM/Bin/NGM64.exe")
        with self.assertRaises(ValueError):
            install_nexon._https_url("https://evil.example.com/NGM64.exe")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                install_nexon._safe_join(root, "../outside.dll")
            # Absolute dosdevices/c: fix prevents NGM 0-byte free space error.
            prefix = root / "nexon-bottle"
            (prefix / "drive_c").mkdir(parents=True)
            (prefix / "dosdevices").mkdir(parents=True)
            (prefix / "dosdevices/c:").symlink_to("../drive_c")
            install_nexon.fix_dosdevices_c(prefix)
            self.assertEqual(os.readlink(prefix / "dosdevices/c:"), str((prefix / "drive_c").resolve()))

        # Nexon Launcher service disabled (Start=4) avoids 40s cold-start timeout; FC Online uses native d3dcompiler.
        self.assertIn("[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\Nexon Launcher]\n\"Start\"=dword:00000004",
                      install_nexon.REGISTRY_CONTENT)
        self.assertIn("fczf.exe\\DllOverrides", install_nexon.REGISTRY_CONTENT)

    def test_library_discovers_installed_nexon_games_and_notes_ngs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            plug = base / "nexon-bottle/drive_c/Nexon/NexonPlug/NexonPlug.exe"
            plug.parent.mkdir(parents=True)
            plug.write_bytes(b"plug")
            fc_dir = base / "nexon-bottle/drive_c/Nexon/EA SPORTS(TM) FC ONLINE"
            (fc_dir / "BlackCipher").mkdir(parents=True)
            (fc_dir / "BlackCipher/BlackCipher64.aes").write_bytes(b"ngs")
            (fc_dir / "fczf.exe").write_bytes(b"MZ" + b"\0" * 128)

            lib = game_library.Library(base)
            result = lib.scan()
            games = {g["id"]: g for g in result["games"]}
            self.assertEqual(len(games), 1)
            fc = next(iter(games.values()))
            self.assertEqual(fc["platform"], "nexon")
            self.assertEqual(fc["title"], "EA SPORTS(TM) FC ONLINE")
            self.assertIsNone(fc["issue"])
            self.assertIsNone(fc["blocked"])
            self.assertIn("Nexon Game Security", fc["note"])
            cmd = lib.command(fc["id"])
            self.assertEqual(cmd[-2:], ["nexon", "--from-library"])


if __name__ == "__main__":
    unittest.main()
