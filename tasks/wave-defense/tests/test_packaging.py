import json
import pathlib
import tomllib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class Packaging(unittest.TestCase):
    def test_ordinary_native_task(self):
        config = tomllib.loads((ROOT / 'task.toml').read_text())
        self.assertNotIn('agents', config)
        self.assertEqual(config['agent']['user'], 'agent')
        self.assertEqual(config['verifier']['user'], 'root')
        self.assertFalse((ROOT / 'environment/bridge').exists())
        start = (ROOT / 'environment/start.sh').read_text()
        self.assertIn('clock.py', start)
        self.assertIn('1280x720x24', start)

    def test_display_and_start_gates(self):
        text = (ROOT / 'environment/game/config.ini').read_text()
        self.assertIn('[interface]\nshow-tips-and-tricks-notifications=false', text)
        start = (ROOT / 'environment/start.sh').read_text()
        self.assertIn('assert(game.tick_paused', start)
        self.assertLess(start.index('world/setup.lua'), start.index('clock.py'))
        settings = json.loads((ROOT / 'environment/game/server-settings.json').read_text())
        self.assertIs(settings['auto_pause'], False)
        self.assertEqual(settings['max_players'], 1)
        self.assertEqual(settings['allow_commands'], 'admins-only')

    def test_private_verifier(self):
        dockerfile = (ROOT / 'environment/Dockerfile').read_text()
        self.assertNotIn('COPY tests', dockerfile)
        self.assertNotIn('COPY solution', dockerfile)
        self.assertIn('-m 0700 /var/game', dockerfile)
        self.assertIn(
            (ROOT / 'tests/test.sh').read_text().strip().splitlines()[-1],
            {'python3 /tests/grade.py', 'python3 "$(dirname "$0")/grade.py" "$@"'},
        )

    def test_no_native_grader_in_world(self):
        for path in (ROOT / 'environment/world').rglob('*.lua'):
            text = path.read_text()
            self.assertNotIn('metrics.json', text)
            self.assertNotIn('reward', text)


if __name__ == '__main__':
    unittest.main()
