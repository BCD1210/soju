import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("fetch_support", ROOT / "scripts/fetch-steam-support.py")
fetcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetcher)

class InstallerPlanTests(unittest.TestCase):
    def plan(self, choices):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp) / "untouched"
            result = subprocess.run(["/bin/bash", str(ROOT / "install.sh"), "--plan"],
                env={**os.environ, "SOJU_PLATFORMS": choices, "SOJU_BASE": str(base)},
                capture_output=True, text=True)
            self.assertFalse(base.exists(), "Selection must precede filesystem changes")
            return result

    def test_steam_needs_no_cx_or_gptk(self):
        result = self.plan("steam")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("cx_engine=0", result.stdout)
        self.assertIn("apple_gptk=0", result.stdout)
        self.assertIn("steam_runtime=1", result.stdout)

    def test_mixed_selection_requests_both_runtimes(self):
        result = self.plan("steam,epic")
        self.assertEqual(result.returncode, 0)
        self.assertIn("cx_engine=1", result.stdout)
        self.assertIn("steam_runtime=1", result.stdout)

    def test_cx_selection_skips_steam_runtime(self):
        result = self.plan("battlenet,epic,gog")
        self.assertEqual(result.returncode, 0)
        self.assertIn("steam_runtime=0", result.stdout)

    def test_invalid_selection_has_no_side_effects(self):
        self.assertNotEqual(self.plan("steam,unknown").returncode, 0)
        self.assertNotEqual(self.plan("   ").returncode, 0)

class ArtifactTests(unittest.TestCase):
    data = b"MZ-test-component"
    def manifest(self):
        return {"version": "test-v1", "files": {"dxmt-x64/d3d11.dll": hashlib.sha256(self.data).hexdigest()}}

    def archive(self, path, entries):
        with tarfile.open(path, "w:gz") as tar:
            for name, kind in entries:
                item = tarfile.TarInfo(name)
                if kind == "link":
                    item.type = tarfile.SYMTYPE; item.linkname = "/tmp/escape"
                    tar.addfile(item)
                else:
                    item.size = len(self.data)
                    tar.addfile(item, io.BytesIO(self.data))

    def test_extracts_only_verified_files(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t); dest = d/"out"; dest.mkdir()
            self.archive(d/"test.tgz", [("dxmt-x64/d3d11.dll", "file")])
            fetcher.unpack(d/"test.tgz", dest, self.manifest())
            self.assertTrue(fetcher.verified(dest, self.manifest()))

    def test_rejects_traversal_links_duplicates_and_unknown_payloads(self):
        cases = [
            [("../escape", "file")],
            [("/tmp/escape", "file")],
            [("dxmt-x64/d3d11.dll", "link")],
            [("dxmt-x64/d3d11.dll", "file"), ("dxmt-x64/d3d11.dll", "file")],
            [("unapproved.exe", "file")],
        ]
        for entries in cases:
            with self.subTest(entries=entries), tempfile.TemporaryDirectory() as t:
                d=Path(t); (d/"out").mkdir()
                self.archive(d/"test.tgz", entries)
                with self.assertRaises(ValueError):
                    fetcher.unpack(d/"test.tgz", d/"out", self.manifest())

    def test_rejects_incomplete_or_corrupt_payload(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t); (d/"out").mkdir()
            self.archive(d/"test.tgz", [])
            with self.assertRaises(ValueError):
                fetcher.unpack(d/"test.tgz", d/"out", self.manifest())
            self.archive(d/"test.tgz", [("dxmt-x64/d3d11.dll", "file")])
            m=self.manifest(); m["files"]["dxmt-x64/d3d11.dll"]="0"*64
            with self.assertRaises(ValueError):
                fetcher.unpack(d/"test.tgz", d/"out", m)

    def test_bad_download_preserves_previous_installation(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t); target=base/"steam-support/prebuilt"
            target.mkdir(parents=True); (target/"keep.txt").write_text("old installation")
            m={**self.manifest(), "url":"https://example.invalid/support.tgz", "sha256":"0"*64}
            def download(args, **kwargs):
                Path(args[-1]).write_bytes(b"truncated archive")
            with patch.object(fetcher.subprocess, "run", side_effect=download):
                with self.assertRaises(ValueError): fetcher.fetch(base,m)
            self.assertEqual((target/"keep.txt").read_text(),"old installation")
            self.assertEqual(list((base/"steam-support").iterdir()),[target])

    def test_startup_meter_keeps_curl_errors_if_the_window_crashes(self):
        meter = " 42  512M  42  215M  0  0  12.3M  0  0:00:41  0:00:17  0:00:24  12.5M"
        popen = subprocess.Popen
        def curl(args, **options):
            return popen(["/bin/bash", "-c", 'printf "header\\r%s\\rcurl: failed\\n" "$1" >&2; exit 22',
                          "_", meter], **options)
        with tempfile.NamedTemporaryFile() as request, patch.dict(os.environ, SOJU_STEAM_PROGRESS=request.name), \
             patch.object(subprocess, "Popen", curl), \
             patch.object(fetcher.sys, "stderr", io.StringIO()) as log, \
             patch.object(os, "write", side_effect=BrokenPipeError) as write:
            with self.assertRaises(subprocess.CalledProcessError) as error:
                fetcher.download("unused", "unused")
            self.assertEqual(error.exception.returncode, 22)
            write.assert_called_once_with(9, ("download " + meter + "\n").encode())
            self.assertIn("curl: failed", log.getvalue())

    def test_cancelling_a_download_leaves_the_current_components_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            current = base / "steam-support/prebuilt"
            current.mkdir(parents=True)
            (current / "keep").write_text("previous")
            request = base / "request"
            request.write_text("cancel")
            with patch.dict(os.environ, SOJU_STEAM_PROGRESS=str(request)), \
                 patch.object(subprocess, "Popen") as curl:
                transfer = curl.return_value.__enter__.return_value
                transfer.stderr = ["   10  500M\n"]
                with self.assertRaisesRegex(SystemExit, "cancelled"):
                    fetcher.fetch(base, {**self.manifest(), "url": "unused"})
                transfer.terminate.assert_called_once_with()
            self.assertEqual((current / "keep").read_text(), "previous")
            self.assertEqual(list(current.parent.iterdir()), [current])

    def test_valid_cache_is_offline_and_detects_tampering(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t); target=base/"steam-support/prebuilt"
            (target/"dxmt-x64").mkdir(parents=True)
            p=target/"dxmt-x64/d3d11.dll"; p.write_bytes(self.data)
            with patch.object(fetcher.subprocess,"run",side_effect=AssertionError("network")):
                self.assertEqual(fetcher.fetch(base,self.manifest()),target)
            p.write_bytes(b"tampered")
            self.assertFalse(fetcher.verified(target,self.manifest()))

class RecoveryTests(unittest.TestCase):
    def recover(self, ready):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        d=Path(temp.name); prefix=d/"prefix"; backup=d/"backup"; new=d/"new"
        system=prefix/"drive_c/windows/system32"
        system.mkdir(parents=True); backup.mkdir(); (new/"bin").mkdir(parents=True)
        (new/"bin/wineserver").write_text("#!/bin/bash\nexit 0\n")
        (new/"bin/wineserver").chmod(0o755)
        (prefix/"user.reg").write_text("changed")
        (system/"d3d11.dll").write_text("changed")
        if ready:
            (backup/"user.reg").write_text("original settings")
            (backup/"d3d11.dll").write_text("original DLL")
            (backup/"renderer-version").write_text("previous renderer")
        script=(ROOT/"scripts/setup-steam-games.sh").read_text()
        recovery=script[script.index("rollback(){"):script.index("trap rollback EXIT")]
        subprocess.run(["/bin/bash", "-c", recovery+"\nfalse; rollback"], check=True,
            env={**os.environ, "NEW":str(new), "BACKUP":str(backup), "BACKUP_READY":str(ready),
                 "WINEPREFIX":str(prefix), "B":str(prefix/"drive_c/windows")}, capture_output=True)
        return prefix, system

    def test_failed_setup_restores_settings_and_renderer(self):
        prefix,system=self.recover(1)
        self.assertEqual((prefix/"user.reg").read_text(),"original settings")
        self.assertEqual((system/"d3d11.dll").read_text(),"original DLL")
        self.assertEqual((prefix/".soju-steam-games").read_text(),"previous renderer")

    def test_failed_backup_does_not_delete_original_files(self):
        prefix,system=self.recover(0)
        self.assertEqual((prefix/"user.reg").read_text(),"changed")
        self.assertEqual((system/"d3d11.dll").read_text(),"changed")

class BattleNetSetupTests(unittest.TestCase):
    def install(self, stalls, agent_works=True):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        d = Path(temp.name); engine = d/"engine"; work = d/"work"; prefix = d/"bottle"; bin_ = d/"bin"
        for path in (engine/"bin", engine/"lib/external", work, bin_):
            path.mkdir(parents=True)
        (engine/"lib/external/libd3dshared.dylib").write_text("")
        (work/"Battle.net-Setup.exe").write_text("cached installer")
        stale = prefix/"drive_c/ProgramData/Battle.net/Agent"
        stale.mkdir(parents=True); (stale/"state").write_text("unfinished")
        bn = '"$WINEPREFIX/drive_c/Program Files (x86)/Battle.net"'
        tools = {
            engine/"bin/wineserver": "exit 0\n",
            engine/"bin/wine": f"""echo "$*" >> "{d}/wine.log"
case "$1" in
  wineboot|reg) exit 0;;
  *Agent.exe) exit 0;;
  cscript) {"mkdir -p " + bn + " && touch " + bn + "/Battle.net.exe" if agent_works else "exit 1"}; exit 0;;
esac
n=$(( $(cat "{d}/attempts" 2>/dev/null || echo 0) + 1 )); echo $n > "{d}/attempts"
mkdir -p "$WINEPREFIX/drive_c/ProgramData/Battle.net/Setup" "$WINEPREFIX/drive_c/ProgramData/Battle.net/Agent/Agent.9824"
touch "$WINEPREFIX/drive_c/ProgramData/Battle.net/Agent/Agent.9824/Agent.exe"
[ $n -le {stalls} ] && exec sleep 30
mkdir -p {bn}
touch {bn}/Battle.net.exe
""",
            bin_/"curl": f"""while [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done
echo fresh > "$out"; echo x >> "{d}/downloads"
""",
            bin_/"stat": "echo 16777234 245634352\n",
            bin_/"pgrep": "echo 4242\n",
            bin_/"lsof": """case "$*" in
  *cwd*) echo p4242; echo n/tmp/.wine-501/server-1000012-ea41530;;
  *LISTEN*) echo p4242; echo n127.0.0.1:55475;;
esac
""",
        }
        for path, body in tools.items():
            path.write_text("#!/bin/bash\n" + body); path.chmod(0o755)
        result = subprocess.run(["/bin/bash", str(ROOT/"scripts/create-bottle.sh")], capture_output=True, text=True,
            env={**os.environ, "ENGINE": str(engine), "WORK": str(work), "WINEPREFIX": str(prefix),
                 "SETUP_TIMEOUT": "1", "PATH": f"{bin_}:{os.environ['PATH']}"}, timeout=120)
        attempts = int((d/"attempts").read_text()) if (d/"attempts").exists() else 0
        downloads = len((d/"downloads").read_text().split()) if (d/"downloads").exists() else 0
        self.wine_log = (d/"wine.log").read_text() if (d/"wine.log").exists() else ""
        return result, prefix, work, attempts, downloads

    def test_stalled_installer_is_finished_through_the_agent(self):
        result, prefix, work, attempts, downloads = self.install(stalls=1)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((prefix/"drive_c/Program Files (x86)/Battle.net/Battle.net.exe").exists())
        self.assertEqual((attempts, downloads), (1, 0))
        self.assertIn("through the Battle.net Agent (Agent.9824)", result.stdout)
        self.assertNotIn("Retrying", result.stdout)
        self.assertIn("C:\\ProgramData\\Battle.net\\Agent\\Agent.9824\\Agent.exe --internalclienttools", self.wine_log)
        js = "Z:" + str(ROOT/"scripts/bnet-agent-install.js").replace("/", "\\")
        self.assertIn(f"cscript //nologo {js} 55475 C:\\Program Files (x86)\\Battle.net", self.wine_log)

    def test_stalled_installer_retries_once_from_clean_state_when_the_agent_fails(self):
        result, prefix, work, attempts, downloads = self.install(stalls=1, agent_works=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((prefix/"drive_c/Program Files (x86)/Battle.net/Battle.net.exe").exists())
        self.assertEqual((attempts, downloads), (2, 1))
        self.assertIn("Retrying once", result.stdout)
        kept = sorted(p.read_text() for p in work.glob("previous-setup-*/Battle.net/Agent/state"))
        self.assertEqual(kept, ["unfinished"])
        self.assertEqual((work/"Battle.net-Setup.exe").read_text().strip(), "fresh")

    def test_installer_that_stalls_twice_fails_instead_of_hanging(self):
        result, prefix, work, attempts, downloads = self.install(stalls=2, agent_works=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stalled again", result.stdout)
        self.assertEqual(attempts, 2)
        self.assertFalse((prefix/"drive_c/Program Files (x86)/Battle.net/Battle.net.exe").exists())

    def test_clean_install_runs_once_without_moving_anything(self):
        result, prefix, work, attempts, downloads = self.install(stalls=0)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((attempts, downloads), (1, 0))
        self.assertNotIn("Retrying", result.stdout)
        self.assertNotIn("Agent", result.stdout)

    def test_agent_install_script_makes_the_setup_calls(self):
        js = (ROOT/"scripts/bnet-agent-install.js").read_text()
        for needle in ('"phoenix-agent/1.0"', '"/agent"', '"/install"', '"/install/battle.net"',
                       '"finalized":true', 'WinHttp.WinHttpRequest.5.1'):
            self.assertIn(needle, js)

class SteamStartupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = base = Path(tmp.name)
        scripts = base / "scripts"
        scripts.mkdir()
        for name in ("desktop-action.sh", "play.sh", "d2r-macos.sh",
                     "steam-gptk.sh", "bottle-leftovers.sh"):
            (scripts / name).symlink_to(ROOT / "scripts" / name)
        self.stub("scripts/steam-runtime.sh", f'source {shlex.quote(str(ROOT / "scripts/steam-runtime.sh"))}')
        self.stub("scripts/gl-app-defaults.sh", "exit 0")
        self.env = dict(SOJU_BASE=tmp.name, HOME=tmp.name, TMPDIR=tmp.name, SOJU_STEAM_WINE=str(base / "wine"),
                        PATH=f"{base}:/usr/bin:/bin")
        steam = base / "steam-bottle/drive_c/Program Files (x86)/Steam/steam.exe"
        steam.parent.mkdir(parents=True)
        steam.touch()
        self.stub("pgrep", "exit 1")
        self.stub("python3", 'if [ "$1" = -c ]; then echo new; fi')
        self.stub("wine/bin/wine", 'echo "ran $*"')
        self.stub("tools/steam-startup", 'echo "window $WINEPREFIX" >&8; cat >&8')

    def stub(self, name, script):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/bash\n" + script + "\n")
        path.chmod(0o755)

    def launch(self, *args, script="desktop-action.sh"):
        # fd 8 keeps the captured output open until the window has read the last message.
        result = subprocess.run(["/bin/bash", "-c", 'exec 8>&1; exec /bin/bash "$@"', "_",
                                 self.base / "scripts" / script, *args], env=self.env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(list(self.base.glob("soju-steam.*")))
        return result.stdout

    def test_progress_only_for_desktop_client_launches(self):
        result = self.launch("launch", "steam")
        self.assertIn(f"window {self.base}/steam-bottle", result)
        self.assertIn("Loading interface…", result)
        self.assertNotIn("window ", self.launch("steam", script="play.sh"))
        self.env["SOJU_STEAM_STARTUP"] = str(self.base / "tools/steam-startup")
        self.assertNotIn("window ", self.launch("steam", "steam://rungameid/70", script="play.sh"))

    def test_explicit_cancel_allows_setup_to_finish_without_opening_steam(self):
        (self.base / "wine/.soju-runtime").write_text("old")
        os.mkfifo(self.base / "ack")
        self.stub("scripts/setup-steam-games.sh", 'echo "4/5 Applying settings…" >&9\n'
                  'read -t 5 reply < "$SOJU_BASE/ack" && echo "update finished"')
        self.stub("tools/steam-startup", 'read stage; printf cancel; kill -TERM "$1"; echo ok > "$SOJU_BASE/ack"')
        result = self.launch("launch", "steam")
        self.assertIn("update finished", result)
        self.assertNotIn("-cef-single-process", result)

    def test_cancel_during_client_start_stops_only_the_launched_process(self):
        os.mkfifo(self.base / "started")
        self.stub("wine/bin/wine", '[[ "$1" == *steam.exe ]] || exit 0\n'
                  'trap \'echo "client stopped"; exit 0\' TERM\n'
                  'echo started > "$SOJU_BASE/started"\nsleep 2')
        self.stub("tools/steam-startup", 'read state < "$SOJU_BASE/started"; printf cancel; kill -TERM "$1"')
        self.assertIn("client stopped", self.launch("launch", "steam"))

    def test_unexpected_window_exit_does_not_cancel_launch(self):
        (self.base / "wine/.soju-runtime").write_text("old")
        self.stub("scripts/setup-steam-games.sh", 'source "$SOJU_BASE/scripts/steam-runtime.sh"\n'
                  'soju_steam_progress "4/5 Applying settings…"\necho updated')
        self.assertIn("4/5 Applying settings…", self.launch("launch", "steam"))
        self.stub("tools/steam-startup", "exit 1")
        result = self.launch("launch", "steam")
        self.assertIn("updated", result)
        self.assertIn("-cef-single-process", result)


class SupportManifestTests(unittest.TestCase):
    def test_published_manifest_names_one_release(self):
        m = json.loads((ROOT/"resources/steam-support.json").read_text())
        base = "https://github.com/BCD1210/soju/releases/download/" + m["version"] + "/soju-" + m["version"]
        self.assertEqual(m["url"], base + ".tar.gz")
        self.assertEqual(m["source_url"], base + "-sources.tar.gz")
        self.assertRegex(m["sha256"], "^[0-9a-f]{64}$")
        self.assertTrue(all(len(v) == 64 for v in m["files"].values()))

    def test_every_dxmt_patch_is_applied_by_the_build(self):
        script = (ROOT/"scripts/build-steam-support.sh").read_text()
        for patch in ("steam-dxmt-build.patch", "dxmt-max-tess-factor.patch", "dxmt-nonfatal-pure-virtual.patch"):
            self.assertTrue((ROOT/"patches"/patch).is_file())
            self.assertIn('apply_once dxmt "$ROOT/patches/' + patch + '"', script)
        self.assertIn("d3d11.maxTessFactor", (ROOT/"patches/dxmt-max-tess-factor.patch").read_text())
        # Skyrim SE releases a destroyed texture twice; the handler must log and return, not trap.
        pure_virtual = (ROOT/"patches/dxmt-nonfatal-pure-virtual.patch").read_text()
        self.assertIn("+#ifndef NDEBUG\n   __builtin_trap();\n+#endif", pure_virtual)

    def test_surround_audio_patches_are_built_and_installed(self):
        # #93: 5.1/7.1 output lost centre and back on stereo Macs in the Steam runtime.
        script = (ROOT/"scripts/build-steam-support.sh").read_text()
        self.assertTrue((ROOT/"patches/steam-wine-audio.patch").is_file())
        self.assertIn('apply_once wine "$ROOT/patches/steam-wine-audio.patch"', script)
        audio = (ROOT/"patches/steam-wine-audio.patch").read_text()
        for needed in ("ca_setup_fold", "ca_fit_io_buffer", "static_mask_to_channels"):
            self.assertIn(needed, audio)
        for out in ("output/winecoreaudio-patched.so", "output/mmdevapi-x64.dll"):
            self.assertIn(out, script)
        setup = (ROOT/"scripts/setup-steam-games.sh").read_text()
        self.assertIn('install_native "$SUP/winecoreaudio-patched.so" "$WLIB/x86_64-unix/winecoreaudio.so"', setup)
        self.assertIn('"$SUP/mmdevapi-x64.dll" "$WLIB/x86_64-windows/mmdevapi.dll"', setup)
        files = json.loads((ROOT/"resources/steam-support.json").read_text())["files"]
        self.assertIn("winecoreaudio-patched.so", files)
        self.assertIn("mmdevapi-x64.dll", files)

    def test_steam_precise_scrolling_is_built_for_the_wrapped_browser(self):
        build = (ROOT/"scripts/build-steam-support.sh").read_text()
        self.assertIn('apply_once wine "$ROOT/patches/steam-precise-scrolling.patch"', build)
        patch = (ROOT/"patches/steam-precise-scrolling.patch").read_text()
        self.assertIn("use_precise_scrolling && continuous && steam_webhelper", patch)
        self.assertIn('steam_webhelper = !wcsicmp(appname, u"steamwebhelper_real.exe")', patch)
        self.assertIn("dlls/winemac.drv/winemac.so output/winemac-patched.so", build)

    def test_mouse_in_pointer_backport_is_built_and_installed(self):
        build = (ROOT/"scripts/build-steam-support.sh").read_text()
        self.assertIn('apply_once wine "$ROOT/patches/steam-mouse-in-pointer.patch"', build)
        self.assertIn("WM_POINTERDOWN", (ROOT/"patches/steam-mouse-in-pointer.patch").read_text())
        self.assertIn("dlls/win32u/win32u.so output/win32u-patched.so", build)
        setup = (ROOT/"scripts/setup-steam-games.sh").read_text()
        self.assertIn("'win32u-patched.so' in m['files']", setup)
        start = setup.index('\nWIN32U=')
        install = setup[start:setup.index("\nfi", start) + 3]
        with tempfile.TemporaryDirectory() as tmp:
            dll = Path(tmp)/"x86_64-unix/win32u.so"
            dll.parent.mkdir()
            dll.write_text("stock")
            (Path(tmp)/"win32u-patched.so").write_text("patched")
            # An unlisted file must be ignored. A repair must keep the original for downgrades.
            for enabled, expected in [("0", "stock"), ("1", "patched"), ("1", "patched"), ("0", "stock")]:
                subprocess.run(["/bin/bash", "-eu", "-c", install], check=True,
                    env={**os.environ, "SUP": tmp, "WLIB": tmp, "HAS_WIN32U": enabled})
                self.assertEqual(dll.read_text(), expected)

    def test_steam_server_requires_pinned_support_and_matching_wine(self):
        build = (ROOT/"scripts/build-steam-support.sh").read_text()
        self.assertIn('apply_once wine "$ROOT/patches/steam-wineserver-priority.patch"', build)
        self.assertIn('output/wineserver wine/build-server/server/wineserver', build)
        self.assertIn('@rpath/libinotify.0.dylib', build)
        setup = (ROOT/"scripts/setup-steam-games.sh").read_text()
        self.assertIn("'wineserver' in m['files']", setup)
        start = setup.index('\nSERVER=')
        install = setup[start:setup.index("\nfi", start) + 3]
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp)/"steam-runtime"
            server = app/"bin/wineserver"
            server.parent.mkdir(parents=True)
            server.write_text("stock")
            server.chmod(0o755)
            payload = Path(tmp)/"wineserver"
            payload.write_text('#!/bin/sh\ntest "$1" = --version\n')
            payload.chmod(0o600)  # The verified archive extracts as data.
            env = dict(os.environ, WAPP=str(app), SOURCE=str(app), TARGET=str(app), SUP=tmp,
                       SOJU_STEAM_WINE="", SERVER_WINE_SHA="pin")

            def stage(expected, **overrides):
                subprocess.run(["/bin/bash", "-eu", "-c", install], check=True, env={**env, **overrides})
                self.assertEqual(server.read_text(), expected)
                self.assertTrue(os.access(server, os.X_OK))

            stage("stock")  # Legacy installation without a marker.
            (app/".soju-wine").write_text("pin\n")
            stage("stock", SERVER_WINE_SHA="-")
            stage("stock", SERVER_WINE_SHA="other")
            stage("stock", SOJU_STEAM_WINE=str(app))
            stage(payload.read_text())
            inode = server.stat().st_ino
            stage(payload.read_text())  # A repair can reuse the translated executable.
            self.assertEqual(server.stat().st_ino, inode)
            stage("stock", SERVER_WINE_SHA="-")
            self.assertFalse((app/"bin/wineserver.vanilla").exists())

    def test_goldsrc_32bit_fixes_are_built_and_installed(self):
        # #153: Counter-Strike 1.6 crashed reading 0x4ecd in wow64 32-bit code and stayed black in fullscreen.
        script = (ROOT/"scripts/build-steam-support.sh").read_text()
        for patch, needle in (("wow64cpu-rosetta2-far-jump.patch", "lretq"),
                              ("winemac-unsafe-display-modes.patch", "kDisplayModeSafeFlag) || is_translated()")):
            self.assertIn('apply_once wine "$ROOT/patches/' + patch + '"', script)
            self.assertIn(needle, (ROOT/"patches"/patch).read_text())
        self.assertIn("output/wow64cpu-x64.dll", script)
        setup = (ROOT/"scripts/setup-steam-games.sh").read_text()
        self.assertIn('cp -f "$SUP/wow64cpu-x64.dll" "$WLIB/x86_64-windows/wow64cpu.dll"', setup)
        self.assertIn("wow64cpu-x64.dll", json.loads((ROOT/"resources/steam-support.json").read_text())["files"])

    def test_goldsrc_frame_rate_fixes_are_built_and_installed(self):
        # #153: Counter-Strike 1.6 ran at 20-25 fps at 1440p; lightmap uploads ended a render pass each.
        script = (ROOT/"scripts/build-steam-support.sh").read_text()
        self.assertIn('apply_once wine "$ROOT/patches/opengl32-wow64-batch.patch"', script)
        self.assertIn("--enable-archs=i386,x86_64", script)
        for out in ("output/opengl32-i386.dll", "output/opengl32-unix.so"):
            self.assertIn(out, script)
        patch = (ROOT/"patches/opengl32-wow64-batch.patch").read_text()
        for needed in ("unix_wine_gl_batch", "gl_batch_flush", "SOJU_GL_BATCH", "wow64_wine_gl_batch"):
            self.assertIn(needed, patch)
        setup = (ROOT/"scripts/setup-steam-games.sh").read_text()
        # Both halves or neither, and never rewritten in place.
        self.assertIn('if [ -f "$SUP/opengl32-i386.dll" ] && [ -f "$SUP/opengl32-unix.so" ]; then', setup)
        self.assertIn('rm -f "$WLIB/i386-windows/opengl32.dll"', setup)
        self.assertIn('install_native "$SUP/opengl32-unix.so" "$WLIB/x86_64-unix/opengl32.so"', setup)
        self.assertIn('bash "$ROOT/scripts/gl-app-defaults.sh" "$WINE"', setup)
        defaults = (ROOT/"scripts/gl-app-defaults.sh").read_text()
        self.assertIn("for APP in hl.exe svencoop.exe; do", defaults)
        self.assertIn("reg query", defaults)   # a value the player set is kept
        self.assertIn("GL_ARB_multitexture", defaults)
        self.assertIn("gl-app-defaults.sh", (ROOT/"scripts/play.sh").read_text())

    def test_wineboot_null_canonname_fix_is_built_and_installed(self):
        # #285: Wine 11.0 wineboot crashed with 0xc0000417 when getaddrinfo() returned NULL ai_canonname,
        # leaving drive_c/windows/system32 empty during Steam prefix initialization.
        patch = (ROOT/"patches/wineboot-null-canonname.patch").read_text()
        self.assertIn("res->ai_canonname && strcasecmp", patch)
        build = (ROOT/"scripts/build-steam-support.sh").read_text()
        self.assertIn('apply_once wine "$ROOT/patches/wineboot-null-canonname.patch"', build)
        self.assertIn("programs/wineboot/x86_64-windows/wineboot.exe", build)
        self.assertIn("output/wineboot-x64.exe", build)
        create = (ROOT/"scripts/create-steam-bottle.sh").read_text()
        self.assertIn('cp "$SUP/wineboot-x64.exe" "$STEAM_WINE_ROOT/lib/wine/x86_64-windows/wineboot.exe"', create)
        self.assertLess(create.index("wineboot-x64.exe"), create.index("wineboot -u"))
        self.assertIn('system32/kernel32.dll', create)
        setup = (ROOT/"scripts/setup-steam-games.sh").read_text()
        self.assertIn('cp "$SUP/wineboot-x64.exe" "$WLIB/x86_64-windows/wineboot.exe"', setup)
        self.assertIn("wineboot-x64.exe", json.loads((ROOT/"resources/steam-support.json").read_text())["files"])
        files = json.loads((ROOT/"resources/steam-support.json").read_text())["files"]
        self.assertIn("opengl32-i386.dll", files)
        self.assertIn("opengl32-unix.so", files)

    def test_windows_icu_dlls_are_built_and_installed(self):
        build = (ROOT/"scripts/build-steam-support.sh").read_text()
        self.assertIn("clone https://github.com/wine-mirror/wine.git wine-icu wine-11.23", build)
        self.assertIn("dlls/icu/x86_64-windows/icu.dll", build)
        self.assertIn("output/icu/icudtl.dat", build)
        self.assertIn("output/licenses/Unicode-ICU.txt", build)
        setup = (ROOT/"scripts/setup-steam-games.sh").read_text()
        self.assertIn("$WAPP/share/wine/nls/icudtl.dat", setup)
        self.assertIn("$B/globalization/icu/icudtl.dat", setup)
        files = json.loads((ROOT/"resources/steam-support.json").read_text())["files"]
        self.assertIn("icu/icudtl.dat", files)
        self.assertIn("licenses/Unicode-ICU.txt", files)
        for arch in ("x86_64-windows", "i386-windows"):
            for dll in ("icu", "icuuc", "icuin"):
                self.assertIn(f"icu/{arch}/{dll}.dll", files)

class GptkShimListTests(unittest.TestCase):
    def test_known_shims_are_well_formed_and_cover_4_0_beta_3(self):
        import re
        text = (ROOT/"scripts/get-gptk.sh").read_text()
        block = text.split("KNOWN_SHIMS='", 1)[1].split("'", 1)[0]
        entries = [l.split() for l in block.splitlines() if l and not l.startswith("#")]
        for entry in entries:
            self.assertEqual(len(entry), 2, entry)
            self.assertRegex(entry[0], "^[0-9a-f]{64}$")
            self.assertRegex(entry[1], r"^[a-z0-9-]+\.dll$")
        self.assertEqual(len(entries), len({tuple(e) for e in entries}))
        # #112: 4.0 beta 3 ships d3d12core, and its d3d12/d3d11/dxgi must pass without SOJU_GPTK_UNVERIFIED.
        beta3 = block.split("4.0 beta 3", 1)[1].split("\n# ", 1)[0]
        for shim in ("d3d11.dll", "d3d12.dll", "d3d12core.dll", "dxgi.dll"):
            self.assertIn(" " + shim, beta3)

class EnginePatchTests(unittest.TestCase):
    def test_stored_acls_patch_is_applied_once_by_the_engine_build(self):
        script = (ROOT/"scripts/build-engine.sh").read_text()
        patch = (ROOT/"patches/wineserver-stored-acls.patch").read_text()
        # The guard string the build checks for must be one the patch adds.
        self.assertIn('grep -q "WINE_XATTR_SD" "$WINE/server/file.c"', script)
        self.assertIn('patches/wineserver-stored-acls.patch', script)
        self.assertIn('+#define WINE_XATTR_SD "user.wine.sd"', patch)
        for path in ("server/file.c", "server/file.h", "server/change.c"):
            self.assertIn("+++ b/" + path, patch)

class DownloadCheckTests(unittest.TestCase):
    """install.sh and update.sh run only checked downloads, never main."""
    SCRIPTS = ("install.sh", "scripts/update.sh")

    def shell_function(self, script, name):
        text = (ROOT/script).read_text()
        start = text.index(name + "(){")
        return text[start:text.index("\n}\n", start) + 3]

    def run_bash(self, code, env=None):
        return subprocess.run(["/bin/bash", "-c", code], capture_output=True, text=True,
                              env={**os.environ, **(env or {})})

    def test_engine_pin_is_the_same_everywhere(self):
        import re
        pins = set()
        for script in self.SCRIPTS:
            text = (ROOT/script).read_text()
            tag = re.search(r'^ENGINE_TAG="([^"]+)"$', text, re.M).group(1)
            sha = re.search(r'^ENGINE_SHA256="([0-9a-f]{64})"$', text, re.M).group(1)
            pins.add((tag, sha))
        self.assertEqual(len(pins), 1, pins)

    def test_no_unchecked_downloads_of_code(self):
        for script in self.SCRIPTS + ("scripts/get-components.sh", "scripts/build-engine.sh"):
            text = (ROOT/script).read_text()
            self.assertNotIn("refs/heads/main", text, script)
            self.assertNotIn("browser_download_url", text, script)
            self.assertNotRegex(text, r"curl [^\n]*\| *tar", script)

    def test_helpers_are_identical_in_both_scripts(self):
        for name in ("fetch_verified", "latest_release"):
            a, b = (self.shell_function(s, name) for s in self.SCRIPTS)
            self.assertEqual(a, b, name)

    def test_fetch_verified_keeps_only_matching_files(self):
        fn = self.shell_function("install.sh", "fetch_verified")
        with tempfile.TemporaryDirectory() as t:
            src = Path(t)/"src.bin"; src.write_bytes(b"soju")
            good = hashlib.sha256(b"soju").hexdigest()
            ok = self.run_bash(fn + f'fetch_verified "file://{src}" "{t}/ok" {good}')
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertEqual((Path(t)/"ok").read_bytes(), b"soju")
            bad = self.run_bash(fn + f'fetch_verified "file://{src}" "{t}/bad" {"0" * 64}')
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("Checksum mismatch", bad.stdout)
            self.assertFalse((Path(t)/"bad").exists())
            self.assertFalse((Path(t)/"bad.part").exists())

    def latest(self, releases):
        fn = self.shell_function("install.sh", "latest_release")
        with tempfile.TemporaryDirectory() as t:
            fixture = Path(t)/"releases.json"; fixture.write_text(json.dumps(releases))
            fake_curl = f'curl(){{ cp "{fixture}" "${{@: -1}}"; }}\n'
            return self.run_bash('REPO=BCD1210/soju\n' + fake_curl + fn + "latest_release")

    def test_latest_release_picks_newest_stable_app_zip_with_digest(self):
        d = "a" * 64
        result = self.latest([
            {"tag_name": "engine-v9", "prerelease": False, "assets": [{"name": "wine-engine-x86_64.tar.xz", "digest": "sha256:" + d}]},
            {"tag_name": "v2.0.0", "prerelease": True, "assets": [{"name": "Soju-2.0.0-macos-arm64.zip", "digest": "sha256:" + d}]},
            {"tag_name": "v1.9.0", "prerelease": False, "assets": [{"name": "Soju-1.9.0-macos-arm64.zip", "digest": None}]},
            {"tag_name": "v1.9.1", "prerelease": False, "assets": [
                {"name": "Soju-1.9.1-macos-arm64.zip.sha256", "digest": "sha256:" + "b" * 64},
                {"name": "Soju-1.9.1-macos-arm64.zip", "digest": "sha256:" + d}]},
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["v1.9.1",
            "https://github.com/BCD1210/soju/releases/download/v1.9.1/Soju-1.9.1-macos-arm64.zip", d])

    def test_latest_release_fails_without_a_checked_zip(self):
        result = self.latest([{"tag_name": "v1.0.0", "prerelease": False, "assets": []}])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_build_downloads_are_pinned(self):
        for script, count in (("scripts/get-components.sh", 2), ("scripts/build-engine.sh", 2),
                              ("scripts/build-steam-support.sh", 1)):
            text = (ROOT/script).read_text()
            self.assertEqual(text.count("fetch_checked \"$") + text.count("fetch_checked https"), count, script)
            self.assertNotIn(".part\" && mv", text, script)


    def test_doctor_and_update_detect_missing_32bit_engine_dlls(self):
        doctor = (ROOT / "scripts/doctor.sh").read_text(encoding="utf-8")
        update = (ROOT / "scripts/update.sh").read_text(encoding="utf-8")
        for script in (doctor, update):
            self.assertIn("lib/wine/i386-windows/esent.dll", script)
            self.assertIn("lib/wine/i386-windows/ntdll.dll", script)

    def test_update_and_doctor_check_steam_support_version(self):
        update = (ROOT / "scripts/update.sh").read_text(encoding="utf-8")
        doctor = (ROOT / "scripts/doctor.sh").read_text(encoding="utf-8")
        self.assertIn("update_steam_support", update)
        self.assertIn("setup-steam-games.sh", update)
        self.assertIn("steam-support.json", doctor)
        self.assertIn("STEAM_PIN", doctor)

    def test_soju_plays_parses_d1_errors_cleanly(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("soju_plays", ROOT / "site/soju_plays.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ok = '[{"results":[{"game":"steam:10","title":"Test","players":2,"minutes":15}]}]'
        self.assertEqual(len(mod.parse_d1_output(ok)), 1)
        err = '{"error":{"text":"token expired"}}'
        with self.assertRaises(RuntimeError) as ctx:
            mod.parse_d1_output(err)
        self.assertIn("token expired", str(ctx.exception))


class DesktopInstallDependencyTests(unittest.TestCase):
    def make_sandbox(self, with_python=True, clt_ok=True):
        import sys
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        d = Path(temp.name)
        root = d / "root"
        base = d / "base"
        bins = d / "bins"
        (root / "scripts").mkdir(parents=True)
        bins.mkdir()
        (root / "scripts/desktop-action.sh").write_text((ROOT / "scripts/desktop-action.sh").read_text())
        install_sh = root / "install.sh"
        install_sh.write_text('#!/usr/bin/env bash\nprintf "installed:%s\\n" "$SOJU_PLATFORMS"\n')
        install_sh.chmod(0o755)
        for tool in ("/bin/bash", "/bin/mkdir", "/usr/bin/tr", "/usr/bin/printf", "/usr/bin/dirname", "/usr/bin/ditto"):
            if Path(tool).exists():
                (bins / Path(tool).name).symlink_to(tool)
        if with_python:
            (bins / "python3").symlink_to(sys.executable)
        clt_calls = d / "clt-calls"
        xc = bins / "xcode-select"
        xc.write_text(
            "#!/bin/bash\n"
            f'printf "%s\\n" "$*" >> {shlex.quote(str(clt_calls))}\n'
            f'if [ "$1" = -p ]; then exit {"0" if clt_ok else "2"}; fi\n'
            "exit 0\n"
        )
        xc.chmod(0o755)
        return d, root, base, bins, clt_calls

    def run_install(self, root, base, bins, platforms, extra_env=None):
        env = {
            "HOME": str(base / "home"),
            "SOJU_BASE": str(base),
            "SOJU_NO_CLT_PROMPT": "1",
            "PATH": str(bins),
        }
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["/bin/bash", str(root / "scripts/desktop-action.sh"), "install", platforms],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_steam_and_prebuilt_launchers_do_not_require_homebrew(self):
        _, root, base, bins, _ = self.make_sandbox(with_python=True, clt_ok=False)
        for platform in ("steam", "battlenet", "ea", "rockstar", "ubisoft", "nexon"):
            with self.subTest(platform=platform):
                res = self.run_install(root, base, bins, platform)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertIn(f"installed:{platform}", res.stdout)

    def test_epic_gog_and_xbox_only_require_brew_when_build_outputs_are_missing(self):
        _, root, base, bins, _ = self.make_sandbox(with_python=True, clt_ok=True)
        for platform in ("epic", "gog"):
            res = self.run_install(root, base, bins, platform)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("Install Homebrew from https://brew.sh", res.stdout)
            helper = base / f"{platform}-support/soju-{platform}-restore.exe"
            helper.parent.mkdir(parents=True, exist_ok=True)
            helper.write_bytes(b"MZ")
            ok = self.run_install(root, base, bins, platform)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn(f"installed:{platform}", ok.stdout)

        res_xbox = self.run_install(root, base, bins, "xbox")
        self.assertNotEqual(res_xbox.returncode, 0)
        self.assertIn("Install Homebrew from https://brew.sh", res_xbox.stdout)
        xodus = base / "xodus/bin/xodus"
        xodus.parent.mkdir(parents=True, exist_ok=True)
        xodus.write_text("#!/bin/bash\nexit 0\n")
        xodus.chmod(0o755)
        ok_xbox = self.run_install(root, base, bins, "xbox")
        self.assertEqual(ok_xbox.returncode, 0, ok_xbox.stdout + ok_xbox.stderr)
        self.assertIn("installed:xbox", ok_xbox.stdout)

    def test_missing_python3_prompts_for_command_line_tools_unless_suppressed(self):
        _, root, base, bins, clt_calls = self.make_sandbox(with_python=False, clt_ok=False)
        quiet = self.run_install(root, base, bins, "steam", {"SOJU_NO_CLT_PROMPT": "1"})
        self.assertNotEqual(quiet.returncode, 0)
        self.assertIn("Install Apple's Command Line Tools first", quiet.stdout)
        self.assertFalse(clt_calls.exists())

        prompted = self.run_install(root, base, bins, "steam", {"SOJU_NO_CLT_PROMPT": "0"})
        self.assertNotEqual(prompted.returncode, 0)
        self.assertIn("Install Apple's Command Line Tools first", prompted.stdout)
        self.assertIn("--install", clt_calls.read_text().splitlines())


if __name__ == "__main__":
    unittest.main()

