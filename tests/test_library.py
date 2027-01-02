import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
JPEG = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01'
spec = importlib.util.spec_from_file_location('library', ROOT / 'scripts/game-library.py')
library = importlib.util.module_from_spec(spec)
spec.loader.exec_module(library)
from library_services import save_account


def field(n, data):
    def integer(value):
        result = bytearray()
        while value >= 128:
            result.append((value & 127) | 128); value >>= 7
        result.append(value); return bytes(result)
    return integer(n * 8 + 2) + integer(len(data)) + data


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="soju library ' ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.lib = library.Library(self.base)
        for platform, folder in library.FOLDERS.items():
            self.put(self.base / folder / 'drive_c' / library.CLIENTS[platform], '')

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def steam(self, uid='123', title='A game', folder='A game', flags=4, root=None):
        root = root or self.base / 'steam-bottle/drive_c/Program Files (x86)/Steam'
        game = root / 'steamapps/common' / folder
        game.mkdir(parents=True, exist_ok=True)
        manifest = f'"AppState" {{ "appid" "{uid}" "name" "{title}" "StateFlags" "{flags}" "installdir" "{folder}" }}'
        self.put(root / 'steamapps' / ('appmanifest_' + uid + '.acf'), manifest)
        return root, game

    def epic(self, uid='epic-app', **changes):
        item = dict(AppName=uid, DisplayName='An Epic Game', InstallLocation='C:\\Games\\Epic',
                    CatalogNamespace='namespace', CatalogItemId='catalog', LaunchExecutable='Game.exe')
        item.update(changes)
        self.put(self.base / 'epic-bottle/drive_c/Games/Epic/Game.exe', '')
        self.put(self.base / 'epic-bottle/drive_c/ProgramData/Epic/EpicGamesLauncher/Data/Manifests' / (uid + '.item'), json.dumps(item))

    def bnet(self, uid='osi', folder='Diablo', product=None):
        prefix = self.base / 'bottle'
        self.put(prefix / 'drive_c/Games' / folder / '.build.info', 'build')
        record = field(1, uid.encode()) + (field(2, product.encode()) if product else b'')
        record += field(3, field(1, ('C:/Games/' + folder).encode()))
        self.put(prefix / 'drive_c/ProgramData/Battle.net/Agent/product.db', field(1, record))

    def gog(self, uid='77', name='GOG game'):
        path = self.base / 'gog-bottle/drive_c/Custom/GOG game'
        self.put(path / ('goggame-' + uid + '.info'), json.dumps(dict(gameId=uid, rootGameId=uid, name=name)))
        database = self.base / 'gog-bottle/drive_c/ProgramData/GOG.com/Galaxy/storage/galaxy-2.0.db'
        database.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(database) as db:
            db.execute('CREATE TABLE InstalledBaseProducts (productId INTEGER, installationPath TEXT)')
            db.execute('CREATE TABLE Products (id INTEGER, name TEXT)')
            db.execute('INSERT INTO InstalledBaseProducts VALUES (?, ?)', (uid, 'C:\\Custom\\GOG game'))
            db.execute('INSERT INTO Products VALUES (?, ?)', (uid, name))
        return database

    def test_steam_prefers_a_cached_poster_even_with_a_newer_header(self):
        root, _ = self.steam()
        cache = root / 'appcache/librarycache'
        old = self.put(cache / '123' / ('a' * 40) / 'library_600x900.jpg', JPEG)
        os.utime(old, (1, 1))
        poster = self.put(cache / '123' / ('f' * 40) / 'library_capsule.jpg', JPEG)
        self.put(cache / '123_header.jpg', JPEG)
        self.put(cache / '123/library_capsule.jpg', '<html>Not found</html>')
        game, = self.lib.scan()['games']
        self.assertEqual(game['artwork'], str(poster))

    def test_steam_launch_skips_artwork_for_installed_and_imported_games(self):
        self.steam()
        save_account(self.base, 'steam', [dict(id='steam:456', title='In my account')], 'Steam')
        with patch.object(library, 'steam_covers', side_effect=AssertionError), \
             patch.object(library, 'galaxy_covers', side_effect=AssertionError):
            self.assertEqual(self.lib.command('steam:123')[-1], 'steam://rungameid/123')
            self.assertEqual(self.lib.lookup('steam:456')['title'], 'In my account')
            self.lib.steam()  # The play-time watcher reads paths directly.

    def test_steam_cache_layouts_and_owned_games(self):
        save_account(self.base, 'steam', [dict(id='steam:123', title='In my account')], 'Steam')
        cache = self.lib.steam_client / 'appcache/librarycache'
        for name in ('123_library_600x900.jpg', '123/library_600x900.jpg', '123/header.jpg',
                     '123_header.jpg', '123/' + 'B' * 40 + '/library_header.jpg',
                     '123/' + '0' * 40 + '/library_capsule_2x.jpg', '123/portrait.png', '123_portrait.png'):
            with self.subTest(name=name):
                picture = self.put(cache / name, b'\x89PNG\r\n\x1a\n\x00\x00\x00\r' if name.endswith('.png') else JPEG)
                game, = self.lib.scan()['games']
                self.assertEqual(game['artwork'], str(picture))
                self.assertFalse(game['install_path'])
                picture.unlink()

    def test_steam_ignores_incomplete_unrelated_and_linked_assets(self):
        root, _ = self.steam()
        cache = root / 'appcache/librarycache'
        other = self.put(cache / '1234' / ('a' * 40) / 'library_capsule.jpg', JPEG)
        self.put(cache / '123' / ('b' * 40) / 'library_capsule.jpg', '')
        self.put(cache / '123' / ('c' * 40) / 'library_hero.jpg', JPEG)
        self.put(cache / '123/other/library_capsule.jpg', JPEG)
        (cache / '123' / ('d' * 40)).symlink_to(other.parent)
        (cache / '123/library_capsule.jpg').symlink_to(other)
        with (cache / '123/library_600x900.jpg').open('wb') as oversized:
            oversized.write(JPEG)
            oversized.truncate(16 * 1024 * 1024)
        self.assertIsNone(self.lib.scan()['games'][0]['artwork'])
        header = self.put(cache / '123/header.jpg', JPEG)
        self.assertEqual(self.lib.scan()['games'][0]['artwork'], str(header))

    def test_steam_uses_only_the_active_bottles_cache(self):
        root, _ = self.steam()
        self.put(root / 'appcache/librarycache/123/library_600x900.jpg', JPEG)
        other = self.base / 'steam-gptk-bottle/drive_c' / library.CLIENTS['steam']
        self.put(other, '')
        self.put(self.base / 'steam-gptk', '')
        self.steam(root=other.parent)
        app = library.Library(self.base)
        self.assertIsNone(app.scan()['games'][0]['artwork'])
        art = self.put(other.parent / 'appcache/librarycache/123/library_capsule.jpg', JPEG)
        self.assertEqual(app.scan()['games'][0]['artwork'], str(art))

    def test_steam_tools_are_not_listed_as_games(self):
        self.steam(uid='228980', title='Steamworks Common Redistributables', folder='Steamworks Shared')
        self.steam(uid='123')
        ids = [g['id'] for g in self.lib.scan()['games']]
        self.assertEqual(ids, ['steam:123'])

    def test_diablo_immortal_starts_from_play(self):
        self.bnet(uid='anbs', folder='Diablo Immortal')
        # Its folder has .product.db and no .build.info.
        folder = self.base / 'bottle/drive_c/Games/Diablo Immortal'
        (folder / '.build.info').rename(folder / '.product.db')
        result = self.lib.scan()
        self.assertEqual([g['title'] for g in result['games']], ['Diablo Immortal'])
        self.assertEqual(self.lib.command('battlenet:anbs')[-2:], ['battlenet', '--exec=launch ANBS'])

    def test_battle_net_agent_metadata_requires_the_product_id_and_an_installed_game(self):
        self.bnet('new_uid', 'Retail', 'new-product')
        drive = self.base / 'bottle/drive_c'
        icon = self.put(drive / 'Games/Retail/Assets/Title.ico', b'icon')
        product = dict(product_id='NEW-PRODUCT', name='A new title',
                       icon_path=r'C:\Games\Retail\assets\title.ico',
                       box_art_uri='https://example.invalid/unavailable.webp')
        others = [dict(product_id='new_uid', name='Wrong match'), dict(product_id='early', name='Downloading')]
        agent = self.put(drive / 'ProgramData/Battle.net/Agent/aggregate.json',
                         json.dumps(dict(installed=others + [product])))
        game, = self.lib.scan()['games']
        self.assertEqual((game['id'], game['title']), ('battlenet:new_uid', 'A new title'))
        self.assertTrue(icon.samefile(game['artwork']))
        self.assertEqual(self.lib.games[game['id']]['arguments'], [])
        for value in ('{', json.dumps(dict(installed=[product, product])), json.dumps(dict(installed=others))):
            agent.write_text(value)
            game, = self.lib.scan()['games']
            self.assertEqual((game['title'], game['artwork']), ('Retail', None))

    def test_battle_net_does_not_follow_icons_outside_the_game_or_change_launch_codes(self):
        self.bnet(product='version')
        drive = self.base / 'bottle/drive_c'
        icon = self.put(drive / 'Games/Other/foreign.ico', b'icon')
        link = drive / 'Games/Diablo/Sub'
        link.symlink_to(icon.parent)
        for value in ('Other/foreign.ico', 'Diablo/../Other/foreign.ico', 'Diablo/Sub/foreign.ico'):
            self.put(drive / 'ProgramData/Battle.net/Agent/aggregate.json',
                     json.dumps(dict(installed=[dict(product_id='version', icon_path='C:/Games/' + value)])))
            self.assertIsNone(self.lib.scan()['games'][0]['artwork'])
            self.assertEqual(self.lib.command('battlenet:osi')[-1], '--exec=launch OSI')

    def test_a_battle_net_folder_with_neither_mark_is_not_a_game(self):
        self.bnet(uid='anbs', folder='Diablo Immortal')
        (self.base / 'bottle/drive_c/Games/Diablo Immortal/.build.info').unlink()
        self.assertEqual(self.lib.scan()['games'], [])

    def test_four_platforms_and_launch_argv(self):
        self.steam(); self.epic(); self.bnet(); database = self.gog()
        before = database.read_bytes()
        result = self.lib.scan()
        self.assertEqual(len(result['games']), 4)
        self.assertEqual(result['warnings'], [])
        self.assertEqual(self.lib.command('steam:123')[-2:], ['steam', 'steam://rungameid/123'])
        self.assertEqual(self.lib.command('battlenet:osi')[-2:], ['battlenet', '--exec=launch OSI'])
        self.assertEqual(self.lib.command('epic:epic-app')[-1], 'com.epicgames.launcher://apps/namespace%3Acatalog%3Aepic-app?action=launch&silent=true')
        self.assertEqual(self.lib.command('gog:77')[-3:], ['/command=runGame', '/gameId=77', '/path=C:\\Custom\\GOG game'])
        self.assertEqual(before, database.read_bytes(), 'Scanning must never modify Galaxy')
        self.assertNotIn('arguments', result['games'][0])

    def test_games_carry_how_many_soju_players_ran_them(self):
        plays = self.base / 'soju-plays.json'
        plays.write_text(json.dumps({'games': [{'game': 'battlenet:osi', 'title': 'D2R', 'players': 27, 'minutes': 5},
                                               {'game': 'steam:123', 'players': 0}, {'game': 'gog:none', 'players': 3}]}))
        self.assertEqual(library.soju_players(plays), {'battlenet:osi': 27, 'gog:none': 3})
        self.assertEqual(library.soju_players(self.base / 'missing.json'), {})
        self.steam(); self.bnet()
        with patch.object(library, 'soju_players', return_value=library.soju_players(plays)):
            games = {g['id']: g for g in self.lib.scan()['games']}
        self.assertEqual(games['battlenet:osi']['players'], 27)
        self.assertNotIn('players', games['steam:123'])
        self.assertNotIn('gog:none', games)

    def test_external_steam_library_and_case_insensitive_path(self):
        root = self.base / 'external/My Games'
        self.steam(root=root)
        prefix = self.base / 'steam-bottle'
        (prefix / 'dosdevices').mkdir()
        (prefix / 'dosdevices/d:').symlink_to(self.base / 'external', target_is_directory=True)
        self.put(prefix / 'drive_c/Program Files (x86)/Steam/steamapps/libraryfolders.vdf',
                 '"libraryfolders" { "0" { "path" "D:\\\\my games" } "1" { "path" "D:\\\\My Games" } }')
        self.assertEqual([g['id'] for g in self.lib.scan()['games']], ['steam:123'])
        self.assertTrue(Path(self.lib.lookup('steam:123')['install_path']).samefile(root / 'steamapps/common/A game'))

    def test_a_moved_game_stays_listed_while_its_drive_is_away(self):
        _, game = self.steam()
        game.rmdir()
        game.symlink_to('/Volumes/Soju missing test drive/Soju Games/steam/A game')
        entry = self.lib.scan()['games'][0]
        self.assertEqual(entry['volume'], 'Soju missing test drive')
        self.assertIs(entry['available'], False)
        with self.assertRaisesRegex(ValueError, 'Connect the drive'):
            self.lib.command(entry['id'])

    def test_lookup_reads_only_the_requested_manifest_and_checks_it_again(self):
        root, _ = self.steam()
        self.steam('234', folder='Other')
        with patch.object(library, 'read_bytes', wraps=library.read_bytes) as read:
            with self.assertRaises(ValueError): self.lib.lookup('steam')
            self.assertEqual(self.lib.lookup('steam:123')['arguments'], ['steam://rungameid/123'])
            read.assert_called_once_with(root / 'steamapps/appmanifest_123.acf')
        self.steam(flags=2)
        with self.assertRaisesRegex(ValueError, 'Finish the installation'):
            self.lib.command('steam:123')

    def test_both_warnings_share_one_folder_scan_and_refresh(self):
        _, game = self.steam()
        marker = self.put(game / 'Riot Vanguard/vgk.sys', '')
        ac = library.soju_anticheat
        with patch.object(ac, 'anticheat', wraps=ac.anticheat) as scan:
            entry = self.lib.scan()['games'][0]
            scan.assert_called_once_with(game)
        self.assertIn('Riot Vanguard', entry['note'])
        self.assertIn('Riot Vanguard', entry['blocked'])
        with patch.object(ac, 'anticheat', side_effect=AssertionError):
            watcher = library.Library(self.base)
            watcher.steam()
            self.assertEqual(watcher.games[entry['id']]['install_path'], str(game))
            self.assertEqual(self.lib.lookup(entry['id'])['install_path'], str(game))
        marker.unlink()
        entry = self.lib.scan()['games'][0]
        self.assertIsNone(entry['note'])
        self.assertIsNone(entry['blocked'])

    def test_galaxy_vertical_covers_for_installed_and_imported_games(self):
        self.gog()
        drive = self.base / 'gog-bottle/drive_c'
        icon = self.put(drive / 'Custom/GOG game/goggame-77.ico', 'icon')
        save_account(self.base, 'gog', [dict(id='gog:78', title='Owned')], 'GOG')
        cache = Path('GOG.com/Galaxy/webcache/123/gog')
        name = 'a'*64 + '_glx_vertical_cover.webp'
        webp = b'RIFF\x24\x00\x00\x00WEBP'
        installed = self.put(drive / 'ProgramData' / cache / '77' / name, webp)
        owned = self.put(drive / 'users/Player/AppData/Local' / cache / '78' / name, webp)
        covers = {g['id']: g['artwork'] for g in self.lib.scan()['games']}
        self.assertEqual(covers, {'gog:77': str(installed), 'gog:78': str(owned)})
        self.assertIn('/gameId=77', self.lib.command('gog:77'))
        installed.unlink(); installed.symlink_to(owned)
        self.put(installed.with_name('b'*64 + '_glx_logo.webp'), webp)
        self.put(installed.with_name('c'*64 + '_glx_vertical_cover.webp'), '')
        self.put(installed.with_name('d'*64 + '_glx_vertical_cover.webp'), '<html>Unavailable</html>')
        user = drive / 'ProgramData/GOG.com/Galaxy/webcache/321'
        self.put(self.base / 'elsewhere/gog/77' / name, webp)
        user.symlink_to(self.base / 'elsewhere')
        self.assertEqual(self.lib.scan()['games'][0]['artwork'], str(icon))

    def test_invalid_record_does_not_hide_other_platforms(self):
        root, _ = self.steam(); self.epic(); self.bnet()
        self.put(root / 'steamapps/appmanifest_broken.acf', '"AppState" { "appid"')
        self.put(self.base / 'epic-bottle/drive_c/ProgramData/Epic/EpicGamesLauncher/Data/Manifests/broken.item', '{')
        result = self.lib.scan()
        self.assertEqual(len(result['games']), 3)
        self.assertEqual(len(result['warnings']), 2)

    def test_epic_games_stay_when_epic_drops_their_record_and_its_own_parts_stay_out(self):
        manifests = self.base / 'epic-bottle/drive_c/ProgramData/Epic/EpicGamesLauncher/Data/Manifests'
        self.epic(uid='fa4240e57a3c46b39f169041b7811293')   # Epic's app ids are 32 hex characters
        self.put(self.base / 'epic-bottle/drive_c/Games/Epic/.egstore/x.manifest', '')
        self.put(manifests / 'eosh.item', json.dumps(dict(AppName='c9e2eb9993a1496c99dc529b49a07339', DisplayName='EOSH Application',
                 InstallLocation='C:\\Program Files (x86)\\Epic Games\\Epic Online Services', AppCategories=['application'])))
        ids = [g['id'] for g in self.lib.scan()['games'] if g['platform'] == 'epic']
        self.assertEqual(len(ids), 1)                       # the game, not Epic's own service
        uid = ids[0]
        # Epic's launcher drops the game's record (its EOSH move, 2026-11): the game stays, and Play reaches Epic.
        for f in manifests.glob('*.item'): f.unlink()
        lib = library.Library(self.base)
        games = [g for g in lib.scan()['games'] if g['platform'] == 'epic']
        self.assertEqual([g['id'] for g in games], [uid])
        self.assertIsNone(games[0]['issue'])
        # The folder is gone as well: then the game is gone.
        import shutil; shutil.rmtree(self.base / 'epic-bottle/drive_c/Games/Epic')
        self.assertEqual([g for g in library.Library(self.base).scan()['games'] if g['platform'] == 'epic'], [])

    def test_launch_rescans_deleted_installation(self):
        _, game = self.steam()
        self.lib.scan(); game.rmdir()
        with self.assertRaisesRegex(ValueError, 'no longer installed'): self.lib.command('steam:123')

    def test_partial_download_requires_official_launcher(self):
        self.steam(flags=2)
        self.epic(bIsIncompleteInstall=True)
        self.assertEqual(len(self.lib.scan()['games']), 2)
        for key in ['steam:123', 'epic:epic-app']:
            with self.assertRaisesRegex(ValueError, 'Finish'): self.lib.command(key)

    def test_missing_launcher_detected(self):
        self.steam()
        (self.base / 'steam-bottle/drive_c' / library.CLIENTS['steam']).unlink()
        with self.assertRaisesRegex(ValueError, 'Install this platform'): self.lib.command('steam:123')

    def test_unmapped_battlenet_title_is_visible_but_not_guessed(self):
        self.bnet('future', 'Future game')
        result = self.lib.scan()
        self.assertEqual(result['games'][0]['title'], 'Future game')
        with self.assertRaisesRegex(ValueError, 'official launcher'): self.lib.command('battlenet:future')

    def test_gog_fallback_and_dlc_filter(self):
        root = self.base / 'gog-bottle/drive_c/GOG Games/Sample'
        for uid, parent in [('10', '10'), ('11', '10')]:
            self.put(root / ('goggame-' + uid + '.info'), json.dumps(dict(gameId=uid, rootGameId=parent, name='Sample')))
        self.assertEqual([g['id'] for g in self.lib.scan()['games']], ['gog:10'])
        self.epic(MainGameAppName='other-app')
        self.assertEqual(len(self.lib.scan()['games']), 1)

    def test_titles_never_become_commands(self):
        self.steam(title='$(touch SHOULD_NOT_EXIST); `false` & ★')
        result = subprocess.run(['python3', str(ROOT / 'scripts/game-library.py'), 'launch', 'steam:123',
                                 '--dry-run', '--base', str(self.base)], capture_output=True, text=True, check=True)
        command = json.loads(result.stdout)
        self.assertEqual(command[-2:], ['steam', 'steam://rungameid/123'])
        with self.assertRaises(ValueError): self.lib.command('steam:123; echo BAD')
        self.assertFalse((self.base / 'SHOULD_NOT_EXIST').exists())

    def test_path_traversal_and_malformed_binary_rejected(self):
        for path in ['C:\\Games\\..\\Secrets', '\\\\server\\share', '/etc/passwd', 'relative', 'C:\\a\x00b']:
            with self.assertRaises(ValueError): library.windows_path(self.base, path)
        for data in [b'\x0a\xff', b'\x00', b'\x0a\x10abc', b'\xff' * 11]:
            with self.assertRaises(ValueError): library.protobuf(data)
        with self.assertRaises(ValueError): library.vdf('"key" { "bad" }')

    def test_steam_manifest_identity_must_match_filename(self):
        root, _ = self.steam()
        manifest = root / 'steamapps/appmanifest_123.acf'
        manifest.write_text(manifest.read_text().replace('"123"', '"456"'))
        self.assertEqual(self.lib.scan()['games'], [])

    def test_invalid_executable_artwork_is_ignored(self):
        from game_artwork import executable_icon
        broken = self.put(self.base / 'broken.exe', b'MZ' + bytes(100))
        self.assertIsNone(executable_icon(broken, self.base / 'art'))
        self.assertFalse((self.base / 'art').exists())

    def test_only_requested_launcher_icons_are_in_the_desktop_snapshot(self):
        import io
        client = self.put(self.base / 'Program Files/Store/client.exe', b'MZ')
        link = self.base / 'link.exe'
        link.symlink_to(client)
        def listing(*args):
            argv = ['game-library.py', 'list', '--base', str(self.base), *args]
            with patch('sys.argv', argv), patch('sys.stdout', new_callable=io.StringIO) as output:
                library.main()
            return json.loads(output.getvalue())
        with patch.object(library, 'executable_icon', return_value='cached.ico') as extract:
            plain = listing()
            self.assertNotIn('launcher_icons', plain)
            result = listing('--launcher-icon', 'gog', str(client), '--launcher-icon', 'ea', str(link))
            self.assertEqual(result.pop('launcher_icons'), {'gog': 'cached.ico'})
            self.assertEqual(result.keys(), plain.keys())
            extract.assert_called_once_with(client, self.base / 'library-artwork')

    def test_bad_launcher_icons_leave_the_library_usable(self):
        import os
        self.steam()
        broken = self.put(self.base / 'an invalid client.exe', b'MZ' + bytes(100))
        result = json.loads(subprocess.check_output(
            ['bash', ROOT / 'scripts/desktop-action.sh', 'library', '--launcher-icon', 'steam', broken,
             '--launcher-icon', 'epic', self.base / 'missing.exe'], env=dict(os.environ, SOJU_BASE=str(self.base))))
        self.assertEqual(result['launcher_icons'], {})
        self.assertEqual([g['id'] for g in result['games']], ['steam:123'])
        self.assertEqual(result['warnings'], [])

    def test_gog_successful_handoff_is_not_reported_as_failure(self):
        success = "Initialization strategy returned exit code -1 (Message passed in argument has been sent successfully to another client.)"
        for message, code, expected in [(success, 255, 0), ('Unexpected failure', 255, 255), (success, 1, 1), ('Started', 0, 0)]:
            result = subprocess.run(['python3', str(ROOT / 'scripts/gog-launch.py'),
                                     'python3', '-c', 'import sys; print(sys.argv[1]); sys.exit(int(sys.argv[2]))',
                                     message, str(code)], capture_output=True, text=True)
            self.assertEqual(result.returncode, expected)
            self.assertIn(message, result.stdout)

    def test_gog_launch_restores_dyld_fallback_library_path_stripped_by_sip(self):
        engine = self.base / 'cx26-engine'
        (engine / 'bin').mkdir(parents=True)
        (engine / 'lib').mkdir(parents=True)
        wine = engine / 'bin/wine'
        src = self.base / 'fake_wine.c'
        src.write_text('#include <stdio.h>\n#include <stdlib.h>\n'
                       'int main(void){const char *p=getenv("DYLD_FALLBACK_LIBRARY_PATH");'
                       'puts(p?p:"missing");return 0;}\n')
        subprocess.run(['cc', str(src), '-o', str(wine)], check=True)
        base_env = {k: v for k, v in os.environ.items()
                    if k not in ('DYLD_FALLBACK_LIBRARY_PATH', 'SOJU_DYLD_FALLBACK_LIBRARY_PATH')}
        runners = [['/usr/bin/env', 'python3']]
        if Path('/usr/bin/python3').is_file():
            runners.append(['/usr/bin/python3'])
        sip_strips = subprocess.run(
            ['/usr/bin/env', 'python3', '-c', 'import os,sys;sys.exit(bool(os.environ.get("DYLD_FALLBACK_LIBRARY_PATH")))'],
            env={**base_env, 'DYLD_FALLBACK_LIBRARY_PATH': '/probe'}, capture_output=True
        ).returncode == 0
        for runner in runners:
            # 1) Standalone invocation when DYLD_FALLBACK_LIBRARY_PATH is absent (or stripped by SIP) derives <engine>/lib:/usr/lib.
            env1 = {**base_env, 'DYLD_FALLBACK_LIBRARY_PATH': '/stripped-by-sip'} if sip_strips else base_env
            derived = subprocess.run([*runner, str(ROOT / 'scripts/gog-launch.py'), str(wine)],
                                     env=env1, capture_output=True, text=True)
            self.assertEqual(derived.returncode, 0, derived.stderr)
            self.assertEqual(derived.stdout.strip(), f"{engine / 'lib'}:/usr/lib")
            # 2) play.sh invocation preserves full $ENGINE/lib:$CX_GST/lib:/usr/lib via SOJU_DYLD_FALLBACK_LIBRARY_PATH.
            want = f"{engine / 'lib'}:{self.base / 'gstreamer/lib'}:/usr/lib"
            env2 = {**base_env, 'SOJU_DYLD_FALLBACK_LIBRARY_PATH': want}
            if sip_strips:
                env2['DYLD_FALLBACK_LIBRARY_PATH'] = want
            carried = subprocess.run([*runner, str(ROOT / 'scripts/gog-launch.py'), str(wine)],
                                     env=env2, capture_output=True, text=True)
            self.assertEqual(carried.returncode, 0, carried.stderr)
            self.assertEqual(carried.stdout.strip(), want)

    def test_offline_external_library_shows_a_warning(self):
        prefix = self.base / 'steam-bottle'
        self.put(prefix / 'drive_c/Program Files (x86)/Steam/steamapps/libraryfolders.vdf',
                 '\"libraryfolders\" { \"0\" { \"path\" \"D:\\\\Games\" } }')
        result = self.lib.scan()
        self.assertEqual(result['games'], [])
        self.assertIn('drive is unavailable', result['warnings'][0])

    def test_no_installations_is_valid_empty_library(self):
        result = self.lib.scan()
        self.assertTrue(result.pop('xbox_location')['default'])
        self.assertEqual(result, {'accounts': [], 'games': [], 'warnings': []})


if __name__ == '__main__': unittest.main()
