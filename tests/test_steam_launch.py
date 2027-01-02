import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import steam_launch as sl  # noqa: E402

OK = """[t] GameAction [AppID 70, ActionID 1] : LaunchApp changed task to ShowInterstitials with ""
[t] GameAction [AppID 70, ActionID 1] : LaunchApp waiting for user response to ShowInterstitials ""
[t] GameAction [AppID 70, ActionID 1] : LaunchApp continues with user response "ShowInterstitials"
[t] GameAction [AppID 70, ActionID 1] : LaunchApp changed task to CreatingProcess with ""
[t] GameAction [AppID 70, ActionID 1] : LaunchApp changed task to Completed with ""
"""
FAIL = """[t] GameAction [AppID 70, ActionID 2] : LaunchApp changed task to UpdatingAppTicket with ""
[t] GameAction [AppID 70, ActionID 2] : LaunchApp failed with AppError_18 with ""
[t] GameAction [AppID 70, ActionID 2] : LaunchApp changed task to Failed with ""
"""
ASK = '[t] GameAction [AppID 70, ActionID 3] : LaunchApp waiting for user response to ShowEula ""\n'


def fake_time():
    t = [0.0]
    return (lambda: t[0]), (lambda s: t.__setitem__(0, t[0] + s))


class SteamLaunchTests(unittest.TestCase):
    @patch.dict(os.environ, SOJU_NONINTERACTIVE="1")
    def test_a_handoff_that_stays_open_is_neither_retried_nor_killed(self):
        with tempfile.TemporaryDirectory() as d:
            logs = Path(d) / "logs"
            logs.mkdir()
            (logs / "connection_log.txt").write_text("[t] [Logged On, 4, 7] signed in\n")
            # Either the first request or the one allowed retry can become Steam.
            for command, appid, result in [(["steam"], "70", 0), (["steam"], "71", os.EX_TEMPFAIL), ([], "70", 0)]:
                with self.subTest(command=command, appid=appid), patch.object(subprocess, "Popen") as launch:
                    clock, advance = fake_time()
                    log = logs / "console_log.txt"
                    log.write_text("")

                    def wait(timeout):
                        advance(timeout)
                        if clock() == 3: log.write_text(OK)
                        raise subprocess.TimeoutExpired("steam", timeout)

                    launch.return_value.wait.side_effect = wait
                    self.assertEqual(sl.watch(d, appid, command, clock=clock, sleep=advance, seconds=5,
                                              resend=["retry"], resend_after=0), result)
                    self.assertEqual(clock(), 5 if result == os.EX_TEMPFAIL else 3)
                    launch.assert_called_once()
                    self.assertEqual(launch.call_args.args[0], command or ["retry"])
                    launch.return_value.kill.assert_not_called()

    @patch.dict(os.environ, SOJU_NONINTERACTIVE="1")
    def test_desktop_waits_for_steam_and_distinguishes_an_unconfirmed_start(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "logs" / "console_log.txt"
            log.parent.mkdir()
            clock, advance = fake_time()

            def poll(seconds):
                advance(seconds)
                if clock() == 1:
                    log.write_text("[t] GameAction [AppID 70, ActionID 1] : LaunchApp changed task to RunningInstallScript\n")
                if clock() == 27:
                    with log.open("a") as stream:
                        stream.write(OK)

            self.assertEqual(sl.watch(d, "70", [], clock=clock, sleep=poll), 0)
            self.assertEqual(clock(), 27)
            self.assertEqual(sl.watch(d, "70", [], clock=clock, sleep=advance), os.EX_TEMPFAIL)

    def test_reads_how_a_start_went(self):
        self.assertEqual(sl.outcome(OK, "70"), ("ok", ""))
        self.assertEqual(sl.outcome(FAIL, "70"), ("error", "AppError_18"))
        self.assertEqual(sl.outcome(ASK, "70"), ("waiting", "ShowEula"))
        self.assertEqual(sl.outcome(OK + FAIL, "71"), ("", ""))   # another game's start says nothing
        self.assertIn("not installed", sl.message("error", "AppError_18"))

    def test_watch_says_why_and_stays_quiet_when_it_works(self):
        with tempfile.TemporaryDirectory() as d:
            logs = Path(d) / "logs"
            logs.mkdir()
            log = logs / "console_log.txt"
            log.write_text("earlier lines\n" + FAIL)   # an older start of the same game is not read
            for body, code in ((OK, 0), (FAIL, 3), (ASK, 4)):
                cmd = [sys.executable, "-c", "open(%r,'a').write(%r)" % (str(log), body)]
                clock, sleep = fake_time()
                self.assertEqual(sl.watch(d, "70", cmd, clock=clock, sleep=sleep), code)
            # Nothing about the game within the minute: no message, no failure.
            clock, sleep = fake_time()
            self.assertEqual(sl.watch(d, "999", [sys.executable, "-c", "pass"], clock=clock, sleep=sleep), 0)

    def test_a_wait_brings_steams_window_forward_and_a_sign_in_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            logs = Path(d) / "logs"
            logs.mkdir()
            (logs / "console_log.txt").write_text("")
            shown = Path(d) / "shown"
            show = [sys.executable, "-c", "open(%r,'w').write('x')" % str(shown)]
            cmd = [sys.executable, "-c", "open(%r,'a').write(%r)" % (str(logs / "console_log.txt"), ASK)]
            clock, sleep = fake_time()
            self.assertEqual(sl.watch(d, "70", cmd, show=show, clock=clock, sleep=sleep), 4)
            self.assertTrue(shown.exists())
            shown.unlink()
            (logs / "connection_log.txt").write_text("[t] [Logged Off, 4, 0] [U:1:1] LogOn() called\n")
            clock, sleep = fake_time()
            self.assertEqual(sl.watch(d, "71", [], show=show, seconds=150, clock=clock, sleep=sleep), 4)
            self.assertTrue(shown.exists())
            # Signed in and simply nothing yet: no message.
            (logs / "connection_log.txt").write_text("[t] [Logged On, 4, 7] [U:1:1] RecvMsgClientLogOnResponse() : processing complete\n")
            clock, sleep = fake_time()
            self.assertEqual(sl.watch(d, "72", [], seconds=150, clock=clock, sleep=sleep), 0)

    def test_a_request_steam_never_took_up_is_handed_over_once_more(self):
        with tempfile.TemporaryDirectory() as d:
            logs = Path(d) / "logs"
            logs.mkdir()
            log = logs / "console_log.txt"
            log.write_text("")
            (logs / "connection_log.txt").write_text("[t] [Logged On, 4, 7] [U:1:1] RecvMsgClientLogOnResponse() : processing complete\n")
            count = Path(d) / "count"
            # The second hand-off goes through: Steam starts the game.
            resend = [sys.executable, "-c", "import os; open(%r,'a').write(os.environ.get('SOJU_STEAM_RESENT','?')); open(%r,'a').write(%r)"
                      % (str(count), str(log), OK)]
            clock, sleep = fake_time()
            self.assertEqual(sl.watch(d, "70", [], resend=resend, clock=clock, sleep=sleep), 0)
            self.assertEqual(count.read_text(), "1")
            # Steam answers the first one: nothing is sent again.
            count.unlink()
            log.write_text("")
            first = [sys.executable, "-c", "open(%r,'a').write(%r)" % (str(log), OK)]
            clock, sleep = fake_time()
            self.assertEqual(sl.watch(d, "70", first, resend=resend, clock=clock, sleep=sleep), 0)
            self.assertFalse(count.exists())
            # Never more than once, and not before Steam is signed in.
            log.write_text("")
            (logs / "connection_log.txt").write_text("[t] [Logging On, 4, 7] x\n")
            clock, sleep = fake_time()
            sl.watch(d, "71", [], resend=resend, seconds=150, signin_after=1000, clock=clock, sleep=sleep)
            self.assertFalse(count.exists())

    def test_play_sh_follows_the_start_only_when_steam_is_open(self):
        text = (ROOT / "scripts/play.sh").read_text()
        self.assertIn('steam_launch.py" watch', text)
        self.assertEqual(text.count('${STEAM_WATCH[@]+"${STEAM_WATCH[@]}"}'), 2)
        self.assertEqual(text.count('exec "${STEAM_WATCH[@]}"'), 2)   # a cold start, in both Steam modes
        self.assertIn("unset SOJU_DYLD_FALLBACK_LIBRARY_PATH", text)

    def test_child_env_restores_dyld_for_gptk_wine_without_touching_env_wrapper(self):
        with tempfile.TemporaryDirectory() as d:
            engine = Path(d) / "cx26-engine-steam"
            (engine / "bin").mkdir(parents=True)
            (engine / "lib").mkdir(parents=True)
            wine = engine / "bin/wine"
            wine.write_text("#!/bin/bash\nexit 0\n")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("DYLD_FALLBACK_LIBRARY_PATH", None)
                os.environ.pop("SOJU_DYLD_FALLBACK_LIBRARY_PATH", None)
                self.assertEqual(sl.child_env([str(wine)])["DYLD_FALLBACK_LIBRARY_PATH"], f"{engine / 'lib'}:/usr/lib")
                self.assertNotIn("DYLD_FALLBACK_LIBRARY_PATH", sl.child_env(["env", "-u", "DYLD_FALLBACK_LIBRARY_PATH"]))


if __name__ == "__main__":
    unittest.main()
