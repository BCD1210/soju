import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/blizzard-screen-size.sh"
DETECTED = b"lastDeviceId=26287\r\nlowQualityMovies=true\r\nOptionRevision=5\r\n"


class BlizzardScreenSizeTests(unittest.TestCase):
    def bottle(self, games=("Heroes of the Storm",)):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        bottle = Path(tmp.name)
        for game in games:
            (bottle / "drive_c/Program Files (x86)" / game).mkdir(parents=True)
            (bottle / "drive_c/users/crossover/Documents" / game).mkdir(parents=True)
        return bottle

    def run_script(self, bottle, size="3440x1440"):
        env = dict(os.environ, WINEPREFIX=str(bottle), SOJU_SCREEN_SIZE=size)
        done = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def variables(self, bottle, game="Heroes of the Storm"):
        return bottle / "drive_c/users/crossover/Documents" / game / "Variables.txt"

    def test_the_detected_default_gets_the_display_size_once(self):
        bottle = self.bottle()
        self.variables(bottle).write_bytes(DETECTED + b"height=1200\r\nwidth=1920\r\n")
        self.assertIn("3440x1440", self.run_script(bottle))
        self.assertEqual(self.variables(bottle).read_bytes(), DETECTED + b"width=3440\r\nheight=1440\r\n")
        # The player sets 1920x1200 in the options afterwards: left alone from now on.
        self.variables(bottle).write_bytes(DETECTED + b"height=1200\r\nwidth=1920\r\n")
        self.assertEqual(self.run_script(bottle), "")
        self.assertIn(b"width=1920", self.variables(bottle).read_bytes())

    def test_a_missing_height_is_the_default_too(self):
        bottle = self.bottle()
        self.variables(bottle).write_bytes(DETECTED + b"width=1920\r\n")
        self.run_script(bottle, "1512x982")
        self.assertTrue(self.variables(bottle).read_bytes().endswith(b"width=1512\r\nheight=982\r\n"))

    def test_before_detection_nothing_is_written(self):
        bottle = self.bottle()
        self.assertEqual(self.run_script(bottle), "")
        self.assertFalse(self.variables(bottle).exists())
        self.variables(bottle).write_bytes(b"width=1920\r\n")
        self.assertEqual(self.run_script(bottle), "")
        self.assertEqual(self.variables(bottle).read_bytes(), b"width=1920\r\n")

    def test_a_size_the_player_chose_is_left_alone(self):
        bottle = self.bottle()
        chosen = DETECTED + b"height=1080\r\nwidth=2560\r\n"
        self.variables(bottle).write_bytes(chosen)
        self.assertEqual(self.run_script(bottle), "")
        self.assertEqual(self.variables(bottle).read_bytes(), chosen)

    def test_starcraft_ii_too_and_games_not_installed_are_skipped(self):
        bottle = self.bottle(games=("StarCraft II",))
        self.variables(bottle, "StarCraft II").write_bytes(DETECTED)
        self.run_script(bottle)
        self.assertIn(b"width=3440", self.variables(bottle, "StarCraft II").read_bytes())

    def test_no_bottle_is_not_an_error(self):
        done = subprocess.run(["bash", str(SCRIPT)], env={"PATH": os.environ["PATH"]}, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()
