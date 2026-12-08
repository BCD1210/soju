import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MacOSRequirementTest(unittest.TestCase):
    def test_app_matches_steam_support_minimum(self):
        # The Stores page turns off Steam's Install button below this version; it must match the components.
        minimum = json.loads((ROOT / 'resources/steam-support.json').read_text())['minimum_macos']
        app = (ROOT / 'app/Soju.swift').read_text()
        found = re.search(r'var minimumMacOS: Int\? \{ self == \.steam \? (\d+) : nil \}', app)
        self.assertIsNotNone(found)
        self.assertEqual(found.group(1), minimum.split('.')[0])
        self.assertIn("Steam game support requires macOS '+m['minimum_macos']", (ROOT / 'scripts/create-steam-bottle.sh').read_text())

    def test_stores_and_library_explain_it_before_install(self):
        stores = (ROOT / 'app/Accounts.swift').read_text()
        self.assertIn('.disabled(model.busy || !launcher.supportedHere)', stores)
        self.assertIn('Steam games need macOS 26. On this Mac, install Epic Games', stores)
        library = (ROOT / 'app/Library.swift').read_text()
        self.assertIn('Launcher.steam.supportedHere', library)


if __name__ == '__main__':
    unittest.main()
