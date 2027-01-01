"""Steam lifecycle regressions. Only temporary prefixes and fake OS tools are used."""
import importlib.util
import os
from pathlib import Path
import shlex
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("steam_session", ROOT / "scripts/steam-session.py")
session = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session)
spec = importlib.util.spec_from_file_location("steam_webhelper", ROOT / "scripts/steam-webhelper.py")
webhelper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(webhelper)


def executable(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\n" + text)
    path.chmod(0o755)


class SteamSessionTests(unittest.TestCase):
    def test_all_managed_and_explicit_server_paths_block_migration(self):
        for path in ["/Applications/Wine Stable.app/Contents/Resources/wine/bin/wineserver",
                     "/private/tmp/soju/steam-wine/bin/wineserver",
                     "/tmp/soju/steam-runtime/bin/wineserver",
                     "/tmp/soju/steam-runtime.previous/bin/wineserver",
                     "/tmp/soju/steam-wine.previous/bin/wineserver",
                     "/tmp/soju/.steam-runtime.ABC/bin/wineserver",
                     "/custom/wine/bin/wineserver64"]:
            with self.subTest(path=path), patch.object(session, "server_paths", return_value=[Path(path)]):
                with self.assertRaisesRegex(RuntimeError, "Close Windows Steam"):
                    session.require_idle(Path("/custom/wine"))

    def test_other_platform_server_does_not_block_steam(self):
        with patch.object(session, "server_paths", return_value=[Path("/tmp/soju/cx26-engine/bin/wineserver")]):
            session.require_idle(Path("/tmp/soju/steam-runtime"))

    def test_failed_process_query_aborts_migration(self):
        with patch.object(session.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "ps")):
            with self.assertRaises(subprocess.CalledProcessError):
                session.require_idle(Path("/tmp/wine"))

    def test_stop_scopes_and_cleans_environment_and_waits(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); prefix = root / "prefix"; prefix.mkdir()
            runtime = root / "runtime"; executable(runtime / "bin/wineserver", "exit 0\n")
            with patch.dict(os.environ, {"WINEPREFIX": "/unrelated", "WINESERVER": "/wrong",
                                        "DYLD_FALLBACK_LIBRARY_PATH": "/wrong", "CX_TEST": "bad"}), \
                 patch.object(session.subprocess, "run") as run:
                run.return_value.returncode = 0
                session.stop(prefix, runtime)
            self.assertEqual([c.args[0][-1] for c in run.call_args_list], ["-k", "-w"])
            for call in run.call_args_list:
                env = call.kwargs["env"]
                self.assertEqual(env["WINEPREFIX"], str(prefix.resolve()))
                self.assertNotIn("WINESERVER", env)
                self.assertNotIn("DYLD_FALLBACK_LIBRARY_PATH", env)
                self.assertNotIn("CX_TEST", env)
                # -k may fail when nothing runs; -w has to succeed
                self.assertEqual(call.kwargs["check"], call.args[0][-1] == "-w")
                self.assertEqual(call.kwargs["timeout"], 30)

    def test_timeout_propagates_instead_of_allowing_delete(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); prefix = root / "prefix"; prefix.mkdir()
            executable(root / "runtime/bin/wineserver", "exit 0\n")
            with patch.object(session.subprocess, "run", side_effect=subprocess.TimeoutExpired("wineserver", 30)):
                with self.assertRaises(subprocess.TimeoutExpired):
                    session.stop(prefix, root / "runtime")


class SteamShowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = base = Path(tmp.name)
        self.scripts = scripts = base / "scripts"
        scripts.mkdir()
        for name in ("desktop-action.sh", "play.sh", "d2r-macos.sh", "steam-gptk.sh", "bottle-leftovers.sh"):
            (scripts / name).symlink_to(ROOT / "scripts" / name)
        (scripts / "steam-runtime.sh").write_text(
            f'source {shlex.quote(str(ROOT / "scripts/steam-runtime.sh"))}\n'
            'prefix_server_dir() { echo "$SOJU_BASE"; }\n')
        executable(base / "pgrep", '[[ "$2" != *steam*exe* || "$RUNNING" == 1 ]]\n')
        executable(base / "python3", 'printf "%s\\n" "$@" >> "$SOJU_BASE/calls"\n')
        self.calls = base / "calls"
        self.calls.touch()
        self.server = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.server.close)
        self.env = dict(SOJU_BASE=tmp.name, SOJU_STEAM_WINE=str(base / "wine"), HOME=tmp.name,
                        SOJU_LAUNCHER_ENGINE=str(base / "launcher engine"), RUNNING="1", PATH=f"{base}:/usr/bin:/bin")
        self.install("wine", "steam-bottle")

    def install(self, engine, bottle):
        prefix = self.base / bottle
        client = prefix / "drive_c/Program Files (x86)/Steam/steam.exe"
        client.parent.mkdir(parents=True, exist_ok=True)
        client.touch()
        binary = self.base / engine / "bin/wine"
        executable(binary, 'printf "%s\\n" "$0" "$WINEPREFIX" "${WINEMSYNC:-0}" "$@" >> "$SOJU_BASE/calls"\n'
                           'if [[ "$2" == -ifrunning ]]; then exit "${RESULT:-0}"; fi\n')
        if engine != "wine":
            (self.base / "steam-gptk").touch()
            (prefix / ".soju-steam-engine").write_text(str(self.base / engine) + "\n")
        self.expected = [str(binary), str(prefix), "0" if engine == "wine" else "1",
                         r"C:\Program Files (x86)\Steam\steam.exe", "-ifrunning", "steam://open/main"]

    def action(self, *args, script="desktop-action.sh"):
        self.calls.write_text("")
        result = subprocess.run(["/bin/bash", str(self.scripts / script), *args], env=self.env,
                                capture_output=True, text=True, timeout=10)
        return result.returncode, self.calls.read_text().splitlines()

    def test_game_defaults_follow_the_update_result(self):
        (self.base / "wine/.soju-runtime").write_text("old")
        executable(self.base / "python3", '[ "$1" != -c ] || echo new\n')
        executable(self.scripts / "gl-app-defaults.sh", 'echo "defaults $1" >> "$SOJU_BASE/calls"\n')
        executable(self.scripts / "setup-steam-games.sh", '''
[ "$1" = --launch ] || exit 2
exit "$UPDATE"
''')
        for status in ("0", "1"):
            self.env["UPDATE"] = status
            result, calls = self.action("launch", "steam")
            self.assertEqual(result, 0)
            self.assertIn("-cef-single-process", calls)
            defaults = "defaults " + str(self.base / "wine/bin/wine")
            self.assertEqual(calls.count(defaults), 1 if status == "0" else 0)
            if status == "0":
                self.assertLess(calls.index(defaults), calls.index("-cef-single-process"))

    def test_show_and_open_reuse_the_active_engine_without_setup(self):
        self.server.bind(str(self.base / "socket"))
        for engine in ("wine", "cx26-engine-steam", "launcher engine"):
            if engine != "wine":
                self.install(engine, "steam-gptk-bottle")
            for args in (("show-steam",), ("launch", "steam")):
                with self.subTest(engine=engine, args=args):
                    self.assertEqual(self.action(*args), (0, self.expected))

    def test_desktop_reopen_observes_the_same_show_only_request(self):
        self.server.bind(str(self.base / "socket"))
        helper = self.base / "tools/steam-startup"
        executable(helper, '[[ "$1" == --reopen ]] && echo retry\n')
        for args in (("show-steam",), ("launch", "steam")):
            self.assertEqual(self.action(*args), (0, self.expected * 2))
        self.assertEqual(self.action("steam", script="play.sh"), (0, self.expected))
        executable(helper, "exit 1\n")
        self.assertEqual(self.action("launch", "steam"), (0, self.expected))
        self.env["RESULT"] = "1"
        self.assertEqual(self.action("show-steam"), (1, self.expected))

    def test_game_install_url_reuses_running_steam_and_wires_startup_helper(self):
        self.server.bind(str(self.base / "socket"))
        helper = self.base / "tools/steam-startup"
        executable(helper, '[[ "$1" == --reopen ]] && echo retry\n')
        self.env["SOJU_STEAM_STARTUP"] = str(helper)
        for engine in ("wine", "cx26-engine-steam", "launcher engine"):
            if engine != "wine":
                self.install(engine, "steam-gptk-bottle")
            code, calls = self.action("steam", "steam://install/3679080", script="play.sh")
            self.assertEqual(code, 0)
            self.assertEqual(calls, [*self.expected, "steam://install/3679080"] * 2)

        # desktop-action.sh game-install exports SOJU_STEAM_STARTUP to game-library.py.
        self.env.pop("SOJU_STEAM_STARTUP", None)
        executable(self.base / "python3", 'printf "%s\\n" "${SOJU_STEAM_STARTUP:-missing}" "$@" >> "$SOJU_BASE/calls"\n')
        code, calls = self.action("game-install", "steam:3679080")
        self.assertEqual(code, 0)
        self.assertEqual(calls[0], str(self.base / "tools/steam-startup"))
        self.assertEqual(calls[-2:], ["install", "steam:3679080"])

    def webhelper(self, bottle="steam-bottle", version="cef.win64"):
        folder = self.base / bottle / "drive_c/Program Files (x86)/Steam/bin/cef" / version
        folder.mkdir(parents=True, exist_ok=True)
        return folder / "steamwebhelper.exe", folder / "steamwebhelper_real.exe"

    def wrapper(self):
        path = self.base / "steam-support/prebuilt/steamwebhelper-wrapper.exe"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"MZ" + "steamwebhelper_real.exe".encode("utf-16le"))
        return path

    def test_updated_client_repairs_once_before_show_on_each_engine(self):
        self.server.bind(str(self.base / "socket"))
        wrapper = self.wrapper().read_bytes()
        # Deliberately smaller than the wrapper. Size cannot identify either executable.
        vendor = b"MZcef_execute_process\0"
        for engine in ("wine", "cx26-engine-steam", "launcher engine"):
            bottle = "steam-bottle" if engine == "wine" else "steam-gptk-bottle"
            self.install(engine, bottle)
            for args in (("show-steam",), ("launch", "steam")):
                with self.subTest(engine=engine, args=args):
                    pairs = [self.webhelper(bottle, v) for v in ("cef.win64", "cef.win7x64")]
                    for entry, real in pairs:
                        real.write_bytes(b"previous Steam")
                        entry.write_bytes(vendor)
                    self.assertEqual(self.action(*args), (0, self.expected))
                    for entry, real in pairs:
                        self.assertEqual(entry.read_bytes(), wrapper)
                        self.assertEqual(real.read_bytes(), vendor)
                    saved = [file.stat().st_ino for pair in pairs for file in pair]
                    self.assertEqual(self.action(*args), (0, self.expected))
                    self.assertEqual([file.stat().st_ino for pair in pairs for file in pair], saved)

    def test_cold_open_keeps_original_when_upgrading_an_old_wrapper(self):
        wrapper = self.wrapper().read_bytes()
        entry, real = self.webhelper()
        entry.write_bytes(wrapper + b"old version" * 60000)
        vendor = b"MZcef_execute_process\0"
        real.write_bytes(vendor)
        before = real.stat().st_ino
        result, calls = self.action("launch", "steam")
        self.assertEqual(result, 0)
        self.assertIn("-cef-single-process", calls)
        self.assertEqual(entry.read_bytes(), wrapper)
        self.assertEqual(real.read_bytes(), vendor)
        self.assertEqual(real.stat().st_ino, before)

    def test_incomplete_repair_never_overwrites_the_original_or_starts_a_second_client(self):
        self.server.bind(str(self.base / "socket"))
        entry, real = self.webhelper()
        entry.write_bytes(b"MZcef_execute_process\0")
        # No support package.
        self.assertEqual(self.action("launch", "steam"), (2, []))
        self.assertFalse(real.exists())
        wrapper = self.wrapper()
        real.symlink_to(wrapper)
        self.assertEqual(self.action("show-steam"), (2, []))
        self.assertTrue(real.is_symlink())
        self.assertEqual(entry.read_bytes(), b"MZcef_execute_process\0")
        real.unlink()
        real.write_bytes(b"keep me")
        entry.write_bytes(b"unfinished update")
        self.assertEqual(self.action("launch", "steam"), (2, []))
        self.assertEqual(real.read_bytes(), b"keep me")
        self.assertEqual(entry.read_bytes(), b"unfinished update")

    def test_only_a_single_unwrapped_browser_in_this_bottle_can_be_reloaded(self):
        entry, real = self.webhelper()
        real.write_bytes(b"MZcef_execute_process\0")
        steam = entry.parents[3]
        _, unused = self.webhelper(version="cef.win7x64")
        unused.write_bytes(real.read_bytes())
        command = r"C:\Program Files (x86)\Steam\bin\cef\cef.win64\steamwebhelper.exe -steampid=123"
        for files, args, reload in (
            ("p100\nfcwd\nftxt\n", command, True),
            ("p100\nfcwd\n", command, False),  # Normal wrapper, different executable.
            ("p100\nftxt\n", command, False),  # Another bottle.
            ("p100\nfcwd\nftxt\n", command.replace("helper.", "helper_real."), False),
            ("p100\nfcwd\nftxt\n", command + " --type=renderer", False),
            ("p100\nfcwd\nftxt\n", "steam.exe -steampid=123", False),
            ("p100\nfcwd\nftxt\np102\nfcwd\nftxt\n", command, False),
        ):
            def query(cmd, **kwargs):
                if cmd[0].endswith("lsof"):
                    if cmd[-1] == unused:
                        return subprocess.CompletedProcess(cmd, 1, stdout="")
                    self.assertEqual(cmd[-2:], [steam, real])
                    return subprocess.CompletedProcess(cmd, 0, stdout=files)
                return subprocess.CompletedProcess(cmd, 0, stdout=args)

            with self.subTest(files=files, args=args), patch.object(webhelper.subprocess, "run", query), \
                 patch.object(webhelper.os, "kill") as stop:
                webhelper.refresh(steam, [real.parent, unused.parent])
                if reload:
                    stop.assert_called_once_with(100, webhelper.signal.SIGTERM)
                else:
                    stop.assert_not_called()

    def test_failed_install_can_be_retried_without_losing_the_new_steam_binary(self):
        wrapper = self.wrapper().read_bytes()
        entry, real = self.webhelper()
        vendor = b"MZcef_execute_process\0"
        entry.write_bytes(vendor)
        replace = os.replace

        def fail_install(source, dest):
            if dest == entry:
                raise OSError("could not install wrapper")
            replace(source, dest)

        with patch.object(webhelper.os, "replace", fail_install), self.assertRaises(OSError):
            webhelper.install(entry.parent, wrapper)
        self.assertEqual(entry.read_bytes(), vendor)
        webhelper.install(entry.parent, wrapper)
        self.assertEqual(entry.read_bytes(), wrapper)
        self.assertEqual(real.read_bytes(), vendor)
        self.assertEqual(set(entry.parent.iterdir()), {entry, real})

    def test_show_cannot_start_steam_during_setup_or_shutdown(self):
        self.assertEqual(self.action("show-steam"), (1, []))  # Steam in a different bottle.
        self.server.bind(str(self.base / "socket"))
        self.env["RUNNING"] = "0"
        self.assertEqual(self.action("show-steam"), (1, []))  # Wine alone.
        self.env.update(RUNNING="1", RESULT="255")  # Client exited after the socket check.
        self.assertEqual(self.action("show-steam"), (1, self.expected))
        status, calls = self.action("launch", "steam")
        self.assertEqual(status, 0)
        self.assertIn("-cef-single-process", calls)  # Open still starts the client.

    def test_open_does_not_swallow_a_game_launch(self):
        self.server.bind(str(self.base / "socket"))
        game = "steam://rungameid/70"
        status, calls = self.action("steam", game, script="play.sh")
        self.assertEqual(status, 0)
        self.assertNotIn("-ifrunning", calls)
        self.assertIn("watch", calls)
        self.assertIn(game, calls)


class SteamRegistryTests(unittest.TestCase):
    def test_profiles_recheck_the_bottle_when_pgrep_misses_wineserver(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as server:
            base = Path(tmp)
            steam = base / "steam-bottle/drive_c/Program Files (x86)/Steam"
            steam.mkdir(parents=True)
            (steam / "steam.exe").touch()
            for script in ("play.sh", "d2r-macos.sh", "bottle-leftovers.sh"):
                (base / script).symlink_to(ROOT / "scripts" / script)
            (base / "steam-runtime.sh").write_text(
                f'source {shlex.quote(str(ROOT / "scripts/steam-runtime.sh"))}\n'
                'prefix_server_dir() { echo "$SOJU_BASE"; }\n')
            executable(base / "wine/bin/wine", "exit 0\n")
            # Wine is active without a Steam client, so normal launch work still applies.
            executable(base / "pgrep", '[[ "$2" != */bin/wineserver && "$2" != *steam*exe* ]]\n')
            executable(base / "python3", r'''
if [[ "$1" == */steam-profiles.py ]]; then
  echo "$2" >> "$SOJU_BASE/profiles"
  if [[ "$2" == apply && "$START" == during ]]; then ln -s bound "$SOJU_BASE/socket"; fi
fi
''')
            server.bind(str(base / "bound"))
            for start, expected in (("idle", ["apply", "options", "nwjs"]),
                                    ("during", ["apply", "nwjs"]), ("running", ["nwjs"])):
                with self.subTest(start=start):
                    (base / "socket").unlink(missing_ok=True)
                    if start == "running":
                        (base / "socket").symlink_to("bound")
                    (base / "profiles").write_text("")
                    env = dict(os.environ, SOJU_BASE=tmp, WINEPREFIX=str(base / "steam-bottle"),
                               SOJU_STEAM_WINE=str(base / "wine"), START=start, PATH=f"{tmp}:/usr/bin:/bin")
                    subprocess.run(["/bin/bash", str(base / "play.sh"), "steam"], env=env, check=True,
                                   capture_output=True, timeout=10)
                    self.assertEqual((base / "profiles").read_text().splitlines(), expected)

    def test_launch_needs_unambiguous_saved_values_and_a_stopped_server(self):
        registry = r'''WINE REGISTRY Version 2
[Software\\Microsoft\\Windows\\CurrentVersion\\Run]
[Software\\Wine\\AppDefaults\\STEAM.EXE\\DllOverrides] 1700000000
"WineCoreAudio.drv"="disabled"
'''
        check = r'''
source "$1"
prefix_server_dir() { echo "$WINEPREFIX"; }
soju_steam_registry_matches 'HKCU\Software\Microsoft\Windows\CurrentVersion\Run' Steam absent \
  'HKCU\Software\Wine\AppDefaults\steam.exe\DllOverrides' winecoreaudio.drv present
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "user.reg"

            def matches(text):
                path.write_text(text)
                return subprocess.run(["/bin/bash", "-c", check, "_", str(ROOT / "scripts/steam-runtime.sh")],
                                      env={**os.environ, "WINEPREFIX": tmp}).returncode == 0

            self.assertTrue(matches(registry))
            self.assertFalse(matches(registry.replace("Run]", 'Run]\n"sTeAm"="steam.exe -silent"')))
            self.assertFalse(matches(registry.replace("STEAM.EXE", "other.exe")))
            self.assertFalse(matches(registry.replace("WineCoreAudio.drv", "other")))
            self.assertFalse(matches(registry + '"winecoreaudio.drv"="builtin"\n'))
            self.assertFalse(matches(registry + registry))
            self.assertFalse(matches(registry.replace('"disabled"', '"broken')))
            self.assertFalse(matches(registry.replace("Version 2", "Version 1")))
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(str(Path(tmp) / "socket"))
                self.assertFalse(matches(registry))


class SteamInstallRecoveryTests(unittest.TestCase):
    def component_update(self, gst_status=0, wine_status=0, ready=False, registry="original", repair=False, launch=False):
        temp = tempfile.TemporaryDirectory(prefix="soju steam update ' ")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        runtime = base / "steam-runtime"
        prefix = base / "steam-bottle"
        support = base / "steam-support/prebuilt"
        stubs = base / "stubs"
        for path in (prefix / "drive_c/windows/system32", support / "dxmt-x64",
                     runtime / "lib/wine/x86_64-windows", runtime / "lib/wine/x86_64-unix"):
            path.mkdir(parents=True)
        for dll in ("d3d11", "dxgi", "d3d10core"):
            (runtime / f"lib/wine/x86_64-windows/{dll}.dll").touch()
            (support / f"dxmt-x64/{dll}.dll").touch()
        lib = runtime / "lib"
        (lib / "libicu.1.dylib").write_bytes(b"unchanged")
        (lib / "libicu.dylib").symlink_to("libicu.1.dylib")
        self.icu = (lib / "libicu.dylib").stat()
        (lib / "libMoltenVK.dylib").write_bytes(b"old")
        self.vulkan_inode = (lib / "libMoltenVK.dylib").stat().st_ino
        (support / "libMoltenVK.dylib").write_bytes(b"new")
        unix = runtime / "lib/wine/x86_64-unix"
        (unix / "winemac.so").write_bytes(b"old")
        self.winemac_inode = (unix / "winemac.so").stat().st_ino
        (support / "winemac-patched.so").write_bytes(b"new")
        (unix / "ntdll.so").write_bytes(b"unchanged")
        self.ntdll_inode = (unix / "ntdll.so").stat().st_ino
        (unix / "winemetal.so").write_bytes(b"same")
        self.metal = (unix / "winemetal.so").stat()
        (support / "dxmt-x64/winemetal.so").write_bytes(b"same")
        (support / "dxmt-x64/winemetal.dll").touch()
        (prefix / "user.reg").write_text(registry)
        previous = "new" if ready else "old"
        (runtime / ".soju-runtime").write_text(previous)
        (prefix / ".soju-steam-games").write_text(previous)
        (support / ".soju-support-version").write_text("new")
        executable(runtime / "bin/wineserver", "exit 0\n")
        self.server = (runtime / "bin/wineserver").stat()
        executable(runtime / "bin/wine", r'''
case "$0" in */.steam-runtime.*/bin/wine)
  if [ "$1" = --version ]; then echo prepared >&"$READY_WRITE"; exit "$WINE_STATUS"; fi
  echo "$*" >> "$SOJU_BASE/registry-calls"
  echo changed > "$WINEPREFIX/user.reg";;
esac
echo wine-11.0
''')
        executable(stubs / "mv", 'test -f "$SOJU_BASE/gst-done" || exit 80\nexec /bin/mv "$@"\n')
        # The plugin fetch cannot finish until Wine's last check. Bound the
        # read so a serial setup fails the test instead of hanging forever.
        executable(stubs / "python3", r'''
case "$1" in
  -) cat >/dev/null;;
  */fetch-gstreamer.py)
    if [ "$PREVIOUS" = old ]; then read -r -t 10 -u "$READY_READ" || exit 81; fi
    [ "$(cat "$WINEPREFIX/.soju-steam-games")" = "$PREVIOUS" ] || exit 82
    touch "$SOJU_BASE/gst-done"
    exit "$GST_STATUS";;
  */fetch-steam-support.py|*/steam-session.py) exit 0;;
  *) exit 83;;
esac
''')
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, read_fd)
        self.addCleanup(os.close, write_fd)
        args = ["/bin/bash", str(ROOT / "scripts/setup-steam-games.sh")]
        if repair:
            args.append("--repair")
        if launch:
            args.append("--launch")
        result = subprocess.run(args,
                                env={"SOJU_BASE": str(base), "PATH": str(stubs) + ":/usr/bin:/bin",
                                     "GST_STATUS": str(gst_status), "WINE_STATUS": str(wine_status),
                                     "PREVIOUS": previous, "READY_READ": str(read_fd), "READY_WRITE": str(write_fd)},
                                pass_fds=(read_fd, write_fd), capture_output=True, text=True, timeout=30)
        self.assertTrue((base / "gst-done").exists(), result.stdout + result.stderr)
        self.assertFalse(list(base.glob(".steam-runtime.*")))
        self.assertEqual(result.stdout.count("GStreamer could not be downloaded"), 1 if gst_status else 0)
        return base, result

    def test_update_reuses_only_unchanged_files_and_keeps_rollback_independent(self):
        base, result = self.component_update()
        self.assertEqual(result.returncode, 0, result.stderr)
        new = base / "steam-runtime/lib/wine/x86_64-unix"
        old = base / "steam-runtime.previous/lib/wine/x86_64-unix"
        self.assertEqual((new / "winemac.so").read_bytes(), b"new")
        self.assertNotEqual((new / "winemac.so").stat().st_ino, self.winemac_inode)
        self.assertEqual((old / "winemac.so").read_bytes(), b"old")
        # Renaming a single .so preserves its inode but invalidates Rosetta's cache.
        metal = (new / "winemetal.so").stat()
        self.assertEqual((metal.st_ino, metal.st_ctime_ns), (self.metal.st_ino, self.metal.st_ctime_ns))
        self.assertEqual((new / "ntdll.so").stat().st_ino, self.ntdll_inode)
        (new / "ntdll.so").write_bytes(b"edited")
        self.assertEqual((old / "ntdll.so").read_bytes(), b"unchanged")

        lib = base / "steam-runtime/lib"
        backup = base / "steam-runtime.previous/lib"
        icu = (lib / "libicu.dylib").stat()
        self.assertEqual((icu.st_ino, icu.st_ctime_ns), (self.icu.st_ino, self.icu.st_ctime_ns))
        self.assertNotEqual((backup / "libicu.dylib").stat().st_ino, icu.st_ino)
        self.assertNotEqual((lib / "libMoltenVK.dylib").stat().st_ino, self.vulkan_inode)
        self.assertEqual((lib / "libMoltenVK.dylib").read_bytes(), b"new")
        self.assertEqual((backup / "libMoltenVK.dylib").read_bytes(), b"old")
        server = (base / "steam-runtime/bin/wineserver").stat()
        self.assertEqual((server.st_ino, server.st_ctime_ns), (self.server.st_ino, self.server.st_ctime_ns))
        self.assertNotEqual((base / "steam-runtime.previous/bin/wineserver").stat().st_ino, server.st_ino)

    def test_reuse_skips_mismatched_or_linked_copies(self):
        for problem in ("changed", "hardlink", "outside"):
            with self.subTest(problem=problem), tempfile.TemporaryDirectory() as tmp:
                old, new = (Path(tmp) / name / "lib" for name in ("installed", "staged"))
                for lib in (old, new):
                    (lib / "wine").mkdir(parents=True)
                    (lib / "wine/dll").write_bytes(b"old")
                    if problem == "outside":
                        (lib.parent / "external").touch()
                        (lib / "alias").symlink_to("../external")
                if problem == "changed":
                    (new / "wine/dll").write_bytes(b"new")
                if problem == "hardlink":
                    os.link(old / "wine/dll", Path(tmp) / "linked")
                original = old.stat().st_ino
                subprocess.run(["/usr/bin/python3", ROOT / "scripts/steam-reuse.py",
                                old.parent, new.parent], check=True)
                self.assertEqual(old.stat().st_ino, original)

    def test_explicit_repair_still_replaces_the_whole_runtime(self):
        base, result = self.component_update(repair=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual((base / "steam-runtime/lib/wine/x86_64-unix/ntdll.so").stat().st_ino,
                            self.ntdll_inode)

    def test_component_update_only_starts_wine_for_stale_settings(self):
        registry = "WINE REGISTRY Version 2\n"
        for app in ("", "steam.exe", "steamwebhelper.exe", "steamwebhelper_real.exe", "steamservice.exe"):
            key = r"Software\\Wine" + (rf"\\AppDefaults\\{app}" if app else "")
            registry += rf"[{key}\\DllOverrides]" + "\n"
            for dll in ("d3d11", "d3d10core", "dxgi", "winemetal"):
                value = "builtin" if not app else "disabled" if dll == "winemetal" else "native"
                registry += f'"{dll}"="{value}"\n'
        # Missing only GoldSrc preferences: an auto-update need not start a
        # second Wine session, but standalone setup still checks both games.
        base, result = self.component_update(registry=registry, launch=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((base / "registry-calls").exists())
        base, result = self.component_update(registry=registry)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((base / "registry-calls").read_text().count("/v DisabledExtensions"), 2)
        for app in ("hl.exe", "svencoop.exe"):
            registry += rf"[Software\\Wine\\AppDefaults\\{app}\\OpenGL]" + '\n"DisabledExtensions"=""\n'
        base, result = self.component_update(registry=registry)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((base / "registry-calls").exists())
        self.assertEqual((base / "steam-bottle/user.reg").read_text(), registry)
        self.assertEqual((base / "steam-runtime/.soju-runtime").read_text().strip(), "new")
        wrong = registry.replace('"dxgi"="native"', '"dxgi"="builtin"', 1)
        base, result = self.component_update(registry=wrong)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = (base / "registry-calls").read_text().splitlines()
        self.assertEqual(sum(line.startswith("reg add ") for line in calls), 20)
        self.assertIn(r"reg add HKCU\Software\Wine\AppDefaults\steam.exe\DllOverrides /v dxgi /t REG_SZ /d native /f",
                      calls)

    def test_gstreamer_overlaps_setup_and_finishes_before_runtime_is_published(self):
        for status in (0, 1):
            with self.subTest(gstreamer=status):
                base, result = self.component_update(gst_status=status)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((base / "steam-runtime/.soju-runtime").read_text().strip(), "new")
                self.assertEqual((base / "steam-bottle/.soju-steam-games").read_text().strip(), "new")

    def test_current_runtime_still_checks_plugins_without_rebuilding_wine(self):
        base, result = self.component_update(gst_status=1, ready=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((base / "steam-bottle/user.reg").read_text(), "original")
        self.assertFalse((base / "steam-runtime.previous").exists())

    def test_failed_runtime_still_waits_for_gstreamer_and_rolls_back(self):
        base, result = self.component_update(gst_status=1, wine_status=42)
        self.assertEqual(result.returncode, 42, result.stderr)
        self.assertEqual((base / "steam-runtime/.soju-runtime").read_text(), "old")
        unix = base / "steam-runtime/lib/wine/x86_64-unix"
        self.assertEqual((unix / "ntdll.so").read_bytes(), b"unchanged")
        self.assertEqual((unix / "winemac.so").read_bytes(), b"old")
        self.assertEqual((base / "steam-runtime/lib/libMoltenVK.dylib").read_bytes(), b"old")
        self.assertEqual((base / "steam-bottle/user.reg").read_text(), "original")

    def test_existing_client_still_runs_runtime_preparation_before_renderer(self):
        stage = (ROOT / "install.sh").read_text().split("# ---------- 3. Launchers ----------")[1].split("# ---------- 4. App bundles")[0]
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            client = d / "steam-bottle/drive_c/Program Files (x86)/Steam/steam.exe"
            client.parent.mkdir(parents=True); client.touch()
            executable(d / "scripts/create-steam-bottle.sh", 'touch "$SOJU_BASE/prepared"\n')
            executable(d / "scripts/setup-steam-games.sh", 'test -f "$SOJU_BASE/prepared"\n')
            pre = 'set -euo pipefail\nBASE="$SOJU_BASE"\nSOJU_DIR="$BASE"\nPLATFORMS=steam\nsay(){ :; }\n'
            result = subprocess.run(["/bin/bash", "-c", pre + stage],
                                    env={**os.environ, "SOJU_BASE": t}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((d / "prepared").exists())

    def test_missing_incompatible_or_damaged_runtime_is_repaired_for_existing_client(self):
        for existing in ("missing", "wrong-version", "missing-server"):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as t:
                d = Path(t); base = d / "base"; project = d / "project"; stubs = d / "stubs"
                (project / "scripts").mkdir(parents=True)
                for name in ("steam-runtime.sh", "create-steam-bottle.sh", "steam-session.py"):
                    (project / "scripts" / name).write_text((ROOT / "scripts" / name).read_text())
                client = base / "steam-bottle/drive_c/Program Files (x86)/Steam/steam.exe"
                client.parent.mkdir(parents=True); client.write_text("existing client")
                # Use a missing legacy path even on developer Macs with Wine installed.
                p = project / "scripts/steam-runtime.sh"
                p.write_text(p.read_text().replace("/Applications/Wine Stable.app/Contents/Resources/wine",
                                                   str(d / "missing-legacy")))
                if existing != "missing":
                    runtime = base / "steam-runtime"
                    executable(runtime / "bin/wine", "echo wine-12.0\n" if existing == "wrong-version" else "echo wine-11.0\n")
                    (runtime / ".soju-runtime").touch()
                    if existing != "missing-server":
                        executable(runtime / "bin/wineserver", "exit 0\n")
                executable(stubs / "ps", "exit 0\n")
                executable(stubs / "python3", r'''
case "$1" in
  -) cat >/dev/null;;
  */fetch-steam-wine.py)
    mkdir -p "$SOJU_BASE/steam-wine/bin"
    printf '#!/bin/bash\necho wine-11.0\n' > "$SOJU_BASE/steam-wine/bin/wine"
    printf '#!/bin/bash\nexit 0\n' > "$SOJU_BASE/steam-wine/bin/wineserver"
    chmod +x "$SOJU_BASE/steam-wine/bin/"*
    touch "$SOJU_BASE/steam-wine/.soju-wine"
    echo fetch >> "$SOJU_BASE/events";;
  */fetch-steam-support.py) :;;
  */bootstrap-steam.py) printf '%s\n' "$2" >> "$SOJU_BASE/events";;
  *) exec /usr/bin/python3 "$@";;
esac
''')
                env = {k: v for k, v in os.environ.items() if k not in ("SOJU_STEAM_WINE", "WINEPREFIX")}
                env.update(SOJU_BASE=str(base), PATH=str(stubs)+":/usr/bin:/bin")
                result = subprocess.run(["/bin/bash", str(project / "scripts/create-steam-bottle.sh")],
                                        env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((base / "events").read_text().splitlines(),
                                 ["fetch", str(base / "steam-wine/bin/wine")])
                self.assertEqual(client.read_text(), "existing client")

    def test_invalid_explicit_override_never_downloads_or_replaces_it(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t); executable(d / "stubs/python3", 'echo unexpected-download; exit 88\n')
            env = {**os.environ, "SOJU_STEAM_WINE": str(d / "custom"),
                   "PATH": str(d / "stubs") + ":/usr/bin:/bin"}
            result = subprocess.run(["/bin/bash", "-c",
                'source "$1"; soju_ensure_steam_runtime "$2"', "test",
                str(ROOT / "scripts/steam-runtime.sh"), str(ROOT)], env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("unexpected-download", result.stdout)
            self.assertFalse((d / "custom").exists())


class SteamUninstallTests(unittest.TestCase):
    def scenario(self, failure="", answers=None, missing=False, live=False, custom=False, ps_failure=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        d = Path(temp.name); base = d / "base"; project = d / "project"; stubs = d / "stubs"
        prefix = base / "steam-bottle"; prefix.mkdir(parents=True)
        (prefix / "saved-game").write_text("keep until stopped")
        (d / "other-install").mkdir(); (d / "other-install/game").write_text("untouched")
        for name, marker in [("steam-runtime", ".soju-runtime"), ("steam-wine", ".soju-wine")]:
            executable(base / name / "bin/wine", "echo wine-11.0\n")
            (base / name / marker).touch()
            if not missing:
                executable(base / name / "bin/wineserver", r'''
printf '%s %s\n' "$WINEPREFIX" "$1" >> "$SOJU_TEST/events"
test "$1" != "$SOJU_TEST_FAILURE" || exit 7
test -f "$WINEPREFIX/saved-game" || exit 8
# Model a final shutdown write while -w waits.
if [ "$1" = -w ]; then echo final > "$WINEPREFIX/shutdown-write"; fi
''')
        for name in ("steam-runtime.previous", "steam-wine.previous"):
            (base / name).mkdir()
        if custom:
            import shutil
            shutil.copytree(base / "steam-runtime", d / "custom-runtime")
        executable(stubs / "ps", ("exit 2\n" if ps_failure else
                   'echo "/tmp/live/steam-wine/bin/wineserver"\n' if live else "exit 0\n"))
        (project / "scripts").mkdir(parents=True)
        for name in ("steam-runtime.sh", "steam-session.py", "uninstall.sh"):
            (project / "scripts" / name).write_text((ROOT / "scripts" / name).read_text())
        args = ["--yes"]
        if answers is not None:
            answer_file = d / "answers"; answer_file.write_text(answers)
            p = project / "scripts/uninstall.sh"
            p.write_text(p.read_text().replace("TTY=/dev/tty",
                "exec 9< <(cat " + shlex.quote(str(answer_file)) + ")\nTTY=/dev/fd/9"))
            args = []
        env = {k: v for k, v in os.environ.items() if k not in ("SOJU_STEAM_WINE", "ENGINE", "WINEPREFIX")}
        env.update(SOJU_BASE=str(base), SOJU_TEST=str(d), SOJU_TEST_FAILURE=failure,
                   PATH=str(stubs)+":/usr/bin:/bin")
        if custom: env["SOJU_STEAM_WINE"] = str(d / "custom-runtime")
        result = subprocess.run(["/bin/bash", str(project / "scripts/uninstall.sh"), *args],
                                env=env, capture_output=True, text=True, timeout=15)
        self.assertEqual((d / "other-install/game").read_text(), "untouched")
        return d, base, result

    def test_yes_waits_then_removes_prefix_and_all_managed_runtimes(self):
        d, base, result = self.scenario()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(base.exists())
        self.assertEqual([line.rsplit(" ", 1)[1] for line in (d / "events").read_text().splitlines()], ["-k", "-w"])

    def test_failed_kill_or_wait_preserves_game_and_runtime(self):
        # A failed wait, or a failed kill while a Steam Wine server is still running (or ps fails).
        for kwargs in ({"failure": "-w"}, {"failure": "-k", "live": True}, {"failure": "-k", "ps_failure": True}):
            with self.subTest(**kwargs):
                d, base, result = self.scenario(**kwargs)
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue((base / "steam-bottle/saved-game").exists())
                self.assertTrue((base / "steam-runtime/bin/wine").exists())

    def test_kill_failing_because_nothing_runs_still_removes(self):
        # wineserver -k exits 1 when the bottle has no server, e.g. after a failed Steam install (Discord, 2026-11-19).
        d, base, result = self.scenario(failure="-k")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((base / "steam-bottle").exists())

    def test_declining_all_does_not_stop_or_remove_anything(self):
        d, base, result = self.scenario(answers="n\nn\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((base / "steam-bottle/saved-game").exists())
        self.assertTrue((base / "steam-wine").exists())
        self.assertFalse((d / "events").exists())

    def test_runtime_only_removal_stops_retained_prefix_first(self):
        d, base, result = self.scenario(answers="n\ny\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((base / "steam-bottle/shutdown-write").exists())
        self.assertFalse((base / "steam-runtime").exists())
        self.assertEqual(len((d / "events").read_text().splitlines()), 2)

    def test_missing_engine_can_be_cleaned_when_no_servers_exist(self):
        d, base, result = self.scenario(missing=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(base.exists())

    def test_missing_engine_with_live_or_unknown_server_preserves_prefix(self):
        for kwargs in ({"live": True}, {"ps_failure": True}):
            with self.subTest(kwargs=kwargs):
                d, base, result = self.scenario(missing=True, **kwargs)
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue((base / "steam-bottle/saved-game").exists())

    def test_explicit_external_runtime_is_used_but_never_deleted(self):
        d, base, result = self.scenario(custom=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(base.exists())
        self.assertTrue((d / "custom-runtime/bin/wineserver").exists())
