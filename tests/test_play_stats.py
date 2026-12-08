import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('play_stats', ROOT / 'scripts/play-stats.py')
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)


class Clock:
    def __init__(self): self.t = 0.0
    def now(self): return self.t
    def sleep(self, s): self.t += s


class PlayStats(unittest.TestCase):
    def setUp(self):
        # report() writes the local play log under BASE: keep tests away from the real one.
        self._tmp = tempfile.TemporaryDirectory()
        self._base = mock.patch.object(ps, 'BASE', Path(self._tmp.name))
        self._base.start()

    def tearDown(self):
        self._base.stop()
        self._tmp.cleanup()

    def test_finished_games_go_to_the_local_play_log_with_sharing_off_too(self):
        from datetime import datetime, timezone, timedelta
        now = datetime(2026, 11, 20, 2, 30, tzinfo=timezone(timedelta(hours=-8)))
        ps.log_local('steam:1', 'A', 45, now=now)
        ps.log_local('steam:2', 'B', 0, now=now)
        with mock.patch.object(ps, 'enabled', lambda: False), \
             mock.patch.object(ps, 'send', side_effect=AssertionError('sent while off')):
            ps.report('steam:3', 'C', 'steam', True, 5, 'soju')
        lines = [json.loads(l) for l in (ps.BASE / 'play-log.jsonl').read_text().splitlines()]
        self.assertEqual([l['game'] for l in lines], ['steam:1', 'steam:3'])
        self.assertEqual((lines[0]['start'], lines[0]['minutes']), ('2026-11-20T01:45:00-08:00', 45))
        self.assertEqual(oct(os.stat(ps.BASE / 'play-log.jsonl').st_mode & 0o777), '0o600')

    def test_needles_match_the_wine_command_line(self):
        found = ps.needles('/Users/a/.battlenet-macos/bottle/drive_c/Program Files (x86)/Diablo II Resurrected')
        self.assertIn('c:\\program files (x86)\\diablo ii resurrected\\', found)
        line = 'C:\\Program Files (x86)\\Diablo II Resurrected\\D2R.exe -launch'.lower()
        self.assertTrue(any(n in line for n in found))
        # A sibling folder with a longer name is a different game.
        found = ps.needles('/x/drive_c/Program Files (x86)/StarCraft')
        self.assertFalse(any(n in 'c:\\program files (x86)\\starcraft ii\\sc2.exe' for n in found))
        self.assertEqual(ps.needles(''), [])

    def test_track_counts_minutes_until_the_game_quits(self):
        clock = Clock()
        up = iter([False, True] + [True] * 30 + [False] * 5)
        with mock.patch.object(ps, 'running', lambda found, pid=None: next(up)):
            minutes = ps.track(['x'], clock=clock.now, sleep=clock.sleep, poll=20)
        self.assertEqual(minutes, 10)   # 31 checks seen, 20 s apart

    def test_track_gives_up_when_the_game_never_starts(self):
        clock = Clock()
        with mock.patch.object(ps, 'running', lambda found, pid=None: False):
            self.assertEqual(ps.track(['x'], clock=clock.now, sleep=clock.sleep, poll=60), 0)

    def test_library_payload_lists_only_installed_games_without_paths(self):
        snap = {'games': [
            {'id': 'steam:1', 'platform': 'steam', 'title': 'A', 'install_path': '/x/A'},
            {'id': 'steam:2', 'platform': 'steam', 'title': 'B', 'install_path': ''},
            {'id': 'xbox:3', 'platform': 'xbox', 'title': 'C', 'install_path': '/x/C', 'downloaded': False},
            {'id': 'xbox:4', 'platform': 'xbox', 'title': 'D', 'install_path': '/x/D', 'downloaded': True}]}
        p = ps.library_payload(snap)
        self.assertEqual([g['game'] for g in p['games']], ['steam:1', 'xbox:4'])
        self.assertNotIn('/x/', json.dumps(p))

    def test_off_switch_and_queue(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            with mock.patch.object(ps, 'BASE', base), mock.patch.object(ps, 'OFF', base / 'stats-off'), \
                 mock.patch.object(ps, 'QUEUE', base / 'q.jsonl'), mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop('SOJU_NO_STATS', None)
                self.assertTrue(ps.enabled())
                ps.main(['off'])
                self.assertFalse(ps.enabled())
                ps.main(['on'])
                self.assertTrue(ps.enabled())
                with mock.patch.object(ps, 'post', side_effect=OSError('offline')):
                    self.assertFalse(ps.send({'kind': 'play', 'games': []}))
                self.assertEqual(len((base / 'q.jsonl').read_text().splitlines()), 1)
                sent = []
                with mock.patch.object(ps, 'post', side_effect=lambda b: sent.append(b) or True):
                    self.assertTrue(ps.send({'kind': 'play', 'games': []}))
                self.assertEqual(len(sent), 2)
                self.assertFalse((base / 'q.jsonl').exists())
                self.assertEqual(sent[0]['id'], (base / 'stats-id').read_text().strip())


    def test_library_is_sent_only_when_it_changes(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / 'logs').mkdir()
            snap = {'games': [{'id': 'steam:1', 'platform': 'steam', 'title': 'A', 'install_path': '/x/A'}]}
            (base / 'logs/library-scan.log').write_text(json.dumps(snap))
            sent = []
            with mock.patch.object(ps, 'BASE', base), mock.patch.object(ps, 'OFF', base / 'off'), \
                 mock.patch.object(ps, 'send', side_effect=lambda p: sent.append(p) or True):
                ps.main(['library']); ps.main(['library'])
                self.assertEqual(len(sent), 1)
                snap['games'].append({'id': 'steam:2', 'platform': 'steam', 'title': 'B', 'install_path': '/x/B'})
                (base / 'logs/library-scan.log').write_text(json.dumps(snap))
                ps.main(['library'])
                self.assertEqual(len(sent), 2)

    def test_library_is_sent_again_once_a_day_while_it_stays_the_same(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / 'logs').mkdir()
            snap = {'games': [{'id': 'steam:1', 'platform': 'steam', 'title': 'A', 'install_path': '/x/A'}]}
            (base / 'logs/library-scan.log').write_text(json.dumps(snap))
            (base / 'stats-library-sent').write_text(ps.library_digest(ps.library_payload(snap)) + '\n')  # older stamp
            sent = []
            with mock.patch.object(ps, 'BASE', base), mock.patch.object(ps, 'OFF', base / 'off'), \
                 mock.patch.object(ps, 'send', side_effect=lambda p: sent.append(p) or True):
                ps.main(['library']); ps.main(['library'])
                self.assertEqual(len(sent), 1)              # once today, then not again today
                day = ps.library_digest(ps.library_payload(snap)) + ' 2000-01-01\n'
                (base / 'stats-library-sent').write_text(day)
                ps.main(['library'])
                self.assertEqual(len(sent), 2)              # a new day sends it again

    def test_watch_counts_games_started_from_battle_net_as_store(self):
        snap = {'games': [
            {'id': 'battlenet:osi', 'platform': 'battlenet', 'title': 'D2R',
             'install_path': '/b/drive_c/Program Files (x86)/Diablo II Resurrected'},
            {'id': 'steam:1', 'platform': 'steam', 'title': 'A', 'install_path': '/s/drive_c/Steam/steamapps/common/A'}]}
        bnet = 'c:\\program files (x86)\\battle.net\\battle.net.exe --in-process-gpu'
        game = 'c:\\program files (x86)\\diablo ii resurrected\\d2r.exe'
        steam_game = 'c:\\steam\\steamapps\\common\\a\\a.exe'
        frames = [bnet] * 2 + [bnet + '\n' + game + '\n' + steam_game] * 10 + [bnet] * 4 + [''] * 4
        it = iter(frames)
        clock, got = Clock(), []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ps, 'BASE', Path(d)), \
             mock.patch.object(ps, 'STEAM_GRACE', 0):
            ps.watch(clock=clock.now, sleep=clock.sleep, poll=20, table=lambda: next(it, ''),
                     snapshot=lambda: snap, deliver=lambda *x: got.append(x), launcher='battlenet')
        self.assertEqual(got, [('battlenet:osi', 'D2R', 'battlenet', True, 3, 'store')])

    def test_watch_command_takes_a_store_and_one_watcher_runs_per_store(self):
        calls = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ps, 'BASE', Path(d)), \
             mock.patch.object(ps, 'OFF', Path(d) / 'off'), \
             mock.patch.object(ps, 'watch', side_effect=lambda **k: calls.append(k)):
            ps.main(['watch', 'epic'])
            held = ps.claim('epic-watch')
            ps.main(['watch', 'epic'])                      # already watched: returns at once
            ps.main(['watch'])                              # Steam still defaults
            held.unlink()
        self.assertEqual(calls, [{'launcher': 'epic'}, {'launcher': 'steam'}])

    def test_a_game_is_counted_once_at_a_time(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(ps, 'BASE', Path(d)):
                first = ps.claim('steam:1')
                self.assertIsNotNone(first)
                self.assertIsNone(ps.claim('steam:1'))
                first.write_text('999999')          # a count that died without cleaning up
                self.assertIsNotNone(ps.claim('steam:1'))

    def test_track_run_tells_a_start_that_never_happened_from_a_quick_exit(self):
        clock = Clock()
        with mock.patch.object(ps, 'running', lambda found, pid=None: False):
            self.assertEqual(ps.track_run(['x'], clock=clock.now, sleep=clock.sleep, poll=60), (False, 0))
        clock = Clock()
        up = iter([True, False, False, False])
        with mock.patch.object(ps, 'running', lambda found, pid=None: next(up)):
            self.assertEqual(ps.track_run(['x'], clock=clock.now, sleep=clock.sleep, poll=20), (True, 0))
        self.assertEqual([ps.outcome(False, 0), ps.outcome(True, 0), ps.outcome(True, 5)], ['no_start', 'quick_exit', 'ran'])

    def test_every_start_reports_its_outcome_and_minutes_only_when_there_are_some(self):
        sent = []
        with mock.patch.object(ps, 'send', side_effect=lambda p: sent.append(p) or True):
            ps.report('steam:1', 'A', 'steam', True, 0, 'soju')
            ps.report('steam:1', 'A', 'steam', True, 7, 'steam')
        self.assertEqual([p['kind'] for p in sent], ['launch', 'launch', 'play'])
        self.assertEqual(sent[0]['games'][0]['result'], 'quick_exit')
        self.assertEqual((sent[1]['games'][0]['result'], sent[1]['games'][0]['how']), ('ran', 'steam'))
        self.assertEqual(sent[2]['games'][0]['minutes'], 7)

    def test_watch_counts_games_started_from_steam_and_leaves_play_button_counts_alone(self):
        snap = {'games': [
            {'id': 'steam:1', 'platform': 'steam', 'title': 'A', 'install_path': '/b/drive_c/Program Files (x86)/Steam/steamapps/common/A'},
            {'id': 'steam:2', 'platform': 'steam', 'title': 'B', 'install_path': '/b/drive_c/Program Files (x86)/Steam/steamapps/common/B'},
            {'id': 'gog:3', 'platform': 'gog', 'title': 'C', 'install_path': '/g/drive_c/C'}]}
        steam = 'c:\\program files (x86)\\steam\\steam.exe -no-cef-sandbox'
        a = 'c:\\program files (x86)\\steam\\steamapps\\common\\a\\a.exe'
        b = 'c:\\program files (x86)\\steam\\steamapps\\common\\b\\b.exe'
        frames = [steam] * 2 + [steam + '\n' + a + '\n' + b] * 10 + [steam] * 4 + [''] * 4
        it = iter(frames)
        clock, got = Clock(), []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ps, 'BASE', Path(d)), \
             mock.patch.object(ps, 'STEAM_GRACE', 0):
            held = ps.claim('steam:2')            # the Play button is already counting B
            ps.watch(clock=clock.now, sleep=clock.sleep, poll=20, table=lambda: next(it, ''),
                     snapshot=lambda: snap, deliver=lambda *x: got.append(x))
            self.assertTrue(held.exists())
            self.assertFalse((Path(d) / 'stats-running' / 'steam-1.pid').exists())
        self.assertEqual(got, [('steam:1', 'A', 'steam', True, 3, 'steam')])

    def test_a_start_that_did_not_run_says_why_from_the_launch_log_and_the_game_folder(self):
        found = ['/x/steam-bottle/drive_c/games/thing/', 'c:\\games\\thing\\']
        noise = '02fc:err:module:import_dll Library SDL2.dll (which is needed by L"C:\\\\Program Files (x86)\\\\Steam\\\\bin\\\\gldriverquery.exe") not found\n'
        self.assertEqual(ps.why(noise, found), ('', ''))
        mine = noise + '0123:err:module:import_dll Library VCRUNTIME140.dll (which is needed by L"C:\\\\games\\\\thing\\\\Thing.exe") not found\n'
        self.assertEqual(ps.why(mine, found), ('missing_dll', 'vcruntime140.dll'))
        self.assertEqual(ps.why('wine: Unhandled page fault on read access to 0000000000000000 at address 0000000140001000 (thread 0124)', found), ('crash', 'page_fault'))
        self.assertEqual(ps.why('Unhandled exception: page fault on read access to 0x00000000 in 64-bit code (0x0000000140001000).', found), ('crash', 'page_fault'))
        self.assertEqual(ps.why('wine: Unhandled exception 0xc000001d in thread 124 at address 0000000140001000', found)[0], 'crash')
        self.assertEqual(ps.why('0124:err:d3d:wined3d_caps_gl_ctx_create Failed to find a suitable pixel format.', found)[0], 'graphics')
        with tempfile.TemporaryDirectory() as d:
            game = Path(d) / 'steamapps-common-thing'
            (game / 'EasyAntiCheat').mkdir(parents=True)
            self.assertEqual(ps.anticheat(game), 'eac')
            self.assertEqual(ps.anticheat(Path(d) / 'nowhere-at-all'), '')
            # Unreal games keep it under <project>/Binaries/Win64 (Fortnite from Epic, 2026-11-24).
            fn = Path(d) / 'Epic Games' / 'Fortnite'
            (fn / 'FortniteGame' / 'Binaries' / 'Win64' / 'EasyAntiCheat').mkdir(parents=True)
            self.assertEqual(ps.anticheat(fn), 'eac')
            plain = Path(d) / 'Epic Games' / 'Plain'
            (plain / 'PlainGame' / 'Binaries' / 'Win64').mkdir(parents=True)
            self.assertEqual(ps.anticheat(plain), '')
            with mock.patch.object(ps, 'BASE', Path(d)):
                (Path(d) / 'logs').mkdir()
                log = Path(d) / 'logs/desktop-steam.log'
                log.write_text('earlier: wine: Unhandled page fault on read access\n')
                marks = ps.log_marks('steam:9', 'steam')
                with open(log, 'a') as f: f.write(mine)
                self.assertEqual(ps.reason(True, 0, marks, found, game), {'why': 'missing_dll', 'detail': 'vcruntime140.dll', 'ac': 'eac'})
                self.assertEqual(ps.reason(True, 5, marks, found, game), {})
        # Steam started it and it closed: the exit code Steam saw goes along.
        with tempfile.TemporaryDirectory() as d2, mock.patch.object(ps, 'BASE', Path(d2)):
            logs2 = Path(d2) / 'steam-bottle/drive_c/Program Files (x86)/Steam/logs'
            logs2.mkdir(parents=True)
            gp = logs2 / 'gameprocess_log.txt'
            gp.write_text('[t] AppID 70 no longer tracking PID 5, exit code 0\n')
            marks = ps.log_marks('steam:70', 'steam')
            with open(gp, 'a') as f: f.write('[t] AppID 70 no longer tracking PID 9, exit code -1073741819\n')
            self.assertEqual(ps.reason(True, 0, marks, [], None, 'steam', 'steam:70'), {'why': 'steam_exit', 'detail': 'exit_-1073741819'})
        # A game that never appeared and left nothing in the log: say whether its store was still open.
        self.assertEqual(ps.launcher_state('battlenet', 'c:\\program files (x86)\\battle.net\\battle.net.exe --exec=launch osi'), 'launcher_open')
        self.assertEqual(ps.launcher_state('battlenet', 'something else'), 'launcher_closed')
        self.assertEqual(ps.launcher_state('didim', 'anything'), '')
        # Battle.net's own 'Battle.net Launcher.exe' is not the Rockstar Games Launcher.
        self.assertEqual(ps.launcher_state('rockstar', 'c:\\program files (x86)\\battle.net\\battle.net launcher.exe --exec'), 'launcher_closed')
        self.assertEqual(ps.launcher_state('rockstar', 'c:\\program files\\rockstar games\\launcher\\launcher.exe'), 'launcher_open')

    def test_a_play_that_did_not_run_tells_the_player_what_happened(self):
        n = ps.notice
        self.assertIsNone(n('Thing', 'steam', True, 5, {}))
        # Closed within a minute with nothing wrong in sight: players quit too, so nothing is said.
        self.assertIsNone(n('Thing', 'steam', True, 0, {}))
        self.assertIsNone(n('Thing', 'steam', True, 0, {'why': 'steam_exit', 'detail': 'exit_0'}))
        crashed = n('Thing', 'steam', True, 0, {'why': 'steam_exit', 'detail': 'exit_-1073741819'})
        self.assertTrue(crashed.startswith('Thing closed within a minute. It crashed.'))
        self.assertIn('Report How It Ran', crashed)
        self.assertIn('error code 3', n('Thing', 'steam', True, 0, {'why': 'steam_exit', 'detail': 'exit_3'}))
        self.assertIn('vcruntime140.dll', n('Thing', 'steam', True, 0, {'why': 'missing_dll', 'detail': 'vcruntime140.dll'}))
        self.assertIn('eac anti-cheat', n('Thing', 'epic', True, 0, {'why': 'crash', 'ac': 'eac'}))
        self.assertIn('Epic Games Launcher is still open', n('Thing', 'epic', False, 0, {'why': 'launcher_open'}))
        self.assertIn('Battle.net closed as well', n('Thing', 'battlenet', False, 0, {'why': 'launcher_closed'}))
        self.assertIn('within 15 minutes', n('', 'xbox', False, 0, {}))
        self.assertIn('Battle.net started Thing', n('Thing', 'battlenet', False, 0, {'why': 'bnet_launched'}))

    def test_play_follows_the_game_with_sharing_off_and_sends_nothing(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ps, 'BASE', Path(d)), \
             mock.patch.object(ps, 'OFF', Path(d) / 'stats-off'), mock.patch.object(ps, 'post') as post, \
             mock.patch.object(ps, 'track_run', return_value=(False, 0)), \
             mock.patch.object(ps, 'launcher_state', return_value='launcher_open'), \
             mock.patch('sys.stdout', new_callable=io.StringIO) as out:
            (Path(d) / 'stats-off').touch()
            self.assertEqual(ps.main(['play', 'epic:x', '--launcher', 'epic', '--title', 'Thing', '--path', '/Games/Thing/here']), 0)
            post.assert_not_called()
        self.assertTrue(out.getvalue().strip().splitlines()[-1].startswith('soju: Thing did not start.'))

    def test_watch_stops_when_steam_is_gone(self):
        clock = Clock()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ps, 'BASE', Path(d)), \
             mock.patch.object(ps, 'STEAM_GRACE', 60):
            ps.watch(clock=clock.now, sleep=clock.sleep, poll=20, table=lambda: '', snapshot=lambda: {}, deliver=None)
        self.assertLess(clock.t, 200)

    def test_turning_sharing_off_stops_the_watch_and_sends_nothing(self):
        snap = {'games': [{'id': 'steam:1', 'platform': 'steam', 'title': 'A',
                           'install_path': '/b/drive_c/Program Files (x86)/Steam/steamapps/common/A'}]}
        line = 'c:\\program files (x86)\\steam\\steam.exe\nc:\\program files (x86)\\steam\\steamapps\\common\\a\\a.exe'
        clock, got, polls = Clock(), [], []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ps, 'BASE', Path(d)), \
             mock.patch.object(ps, 'OFF', Path(d) / 'stats-off'):
            def table():
                polls.append(1)
                if len(polls) == 5:
                    (Path(d) / 'stats-off').touch()   # the user turns sharing off mid-game
                return line
            ps.watch(clock=clock.now, sleep=clock.sleep, poll=20, table=table,
                     snapshot=lambda: snap, deliver=lambda *x: got.append(x))
            self.assertEqual(list((Path(d) / 'stats-running').glob('*.pid')), [])
        self.assertEqual(got, [])
        self.assertLess(len(polls), 8)
        with mock.patch.object(ps, 'enabled', lambda: False), \
             mock.patch.object(ps, 'send', side_effect=AssertionError('sent while off')):
            ps.report('steam:1', 'A', 'steam', True, 9, 'soju')

    def test_the_watch_reads_steam_itself_for_games_installed_after_the_last_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            client = base / 'steam-bottle/drive_c/Program Files (x86)/Steam'
            (client / 'steamapps/common/New Game').mkdir(parents=True)
            (client / 'steam.exe').write_text('')
            (client / 'steamapps/appmanifest_42.acf').write_text(
                '"AppState" { "appid" "42" "name" "New Game" "StateFlags" "4" "installdir" "New Game" }')
            with mock.patch.object(ps, 'BASE', base):
                games = ps.steam_games(ps.load_snapshot())
        self.assertIn('steam:42', games)
        self.assertTrue(any('steamapps\\common\\new game' in n for n in games['steam:42'][1]))


class BlizzardCrashTests(unittest.TestCase):
    def test_reads_the_crash_report_the_game_wrote(self):
        import tempfile, time
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            report = Path(d) / "errors/2026-11-25 09.00.00 abcd1234"
            report.mkdir(parents=True)
            (report / "Crash.txt").write_text(
                "<BlizzardError.ProjectId>4\r\n<BlizzardError.Summary:>\r\n"
                "ACCESS_VIOLATION (Failed to write address 0x00006FFFFF9F0F00 at instruction 0x00006FFFFF3D7455)\r\n"
                "<:BlizzardError.Summary>\r\n<BlizzardError.Assertion:>\r\nThread 0x24 \"Main Thread\"\r\n"
                'DBG-ADDR<00006FFFFF3D7455>("kernelbase.dll")\r\nDBG-ADDR<00006FFFF9E87BCF>("D3DMetal.dll")\r\n')
            self.assertEqual(ps.blizzard_crash(d, time.time() - 60), ("crash", "ACCESS_VIOLATION+D3DMetal.dll"))
            self.assertEqual(ps.blizzard_crash(d, time.time() + 3600), ("", ""))   # older than this start
            self.assertEqual(ps.blizzard_crash(Path(d) / "missing", 0), ("", ""))
            (report / "Crash.txt").write_text("")   # an empty report says nothing
            self.assertEqual(ps.blizzard_crash(d, 0), ("", ""))


if __name__ == '__main__':
    unittest.main()
