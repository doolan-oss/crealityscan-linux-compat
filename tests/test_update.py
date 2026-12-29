"""Updating to a newer CrealityScan keeps scans, settings and the old install."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import DEFAULT, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import common
import creality
import integrity
import onboard
import update

APP_DATA = 'drive_c/users/steamuser/AppData/Local/Creality/CrealityScan'


def snapshot(root):
    """Every path below root with its content or link target."""
    return {str(p.relative_to(root)): os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None
            for p in sorted(root.rglob('*'))}


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old_installer = self.root/'CrealityScan_win_1.0.0.exe'; self.old_installer.write_bytes(b'old installer')
        self.new_installer = self.root/'CrealityScan_win_1.1.0.exe'; self.new_installer.write_bytes(b'new installer')
        self.lock([('1.1.0', self.new_installer, b'new sdk'), ('1.0.0', self.old_installer, b'old sdk')])
        p = patch.object(integrity, 'TRUST_ROOT', self.root/'trust'); p.start(); self.addCleanup(p.stop)
        self.exports = self.root/'Documents/CrealityScan'
        scan = self.exports/'Projects/Scan1'; scan.mkdir(parents=True); (scan/'project.obp').write_bytes(b'my scan')
        self.config = self.root/'config.local.json'
        self.config.write_text(json.dumps({
            'runner': str(self.root/'runner'), 'installer': str(self.old_installer), 'dxvk_dir': str(self.root/'dxvk'),
            'data_dir': str(self.root/'share/data'), 'exports_dir': str(self.exports), 'gpu_name': 'Test GPU',
            'blue_laser_fix': True, 'device_memory_fix': True, 'scanner_serial': 'KEEP'}))
        self.c = common.load(self.config)
        common.owned(self.c, create=True).close()
        self.make_install(self.c, b'old sdk')
        data = self.c['prefix']/APP_DATA
        for name, content in (('projects.dat', b'["Scan1"]'), ('settings.dat', b'{"Language": "en"}'),
                              ('Gallery/shot.jpg', b'photo'), ('Logs/run.log', b'log')):
            (data/name).parent.mkdir(parents=True, exist_ok=True); (data/name).write_bytes(content)
        (data/'Projects').symlink_to('/run/creality-exports/Projects')

    def lock(self, releases):
        p = patch.dict(common.LOCK, {'crealityscan': [
            {'version': v, 'installer_sha256': common.digest(f), 'sdk_sha256': hashlib.sha256(sdk).hexdigest()}
            for v, f, sdk in releases]})
        p.start(); self.addCleanup(p.stop)

    def make_install(self, c, sdk):
        app = c['prefix']/update.APP
        plugins = app/'CrealityScan_Data/Plugins/x86_64'; plugins.mkdir(parents=True)
        (plugins/'OrbbecSDK-stock.dll').write_bytes(sdk); (app/'CrealityScan.exe').write_bytes(b'app')

    def run_update(self, installer=None, fail=None, **kwargs):
        def install(c):
            common.owned(c, create=True).close(); self.make_install(c, b'new sdk')
        out = io.StringIO()
        with patch.multiple(creality, install=install, dependencies=lambda c, installer=False: None,
                            diagnose=DEFAULT) as mocks, \
             patch('onboard.helpers'), patch('onboard.finish'), contextlib.redirect_stdout(out):
            mocks['diagnose'].side_effect = fail
            creality.update_app(self.config, installer or self.new_installer, **kwargs)
        return out.getvalue()

    def test_update_keeps_scans_settings_and_the_old_install(self):
        before = snapshot(self.c['prefix'])
        scans = snapshot(self.exports/'Projects')
        self.run_update()
        c = common.load(self.config)
        self.assertEqual(c['data_dir'], self.root/'share/data-1.1.0')
        self.assertEqual((c['installer'], c['scanner_serial']), (self.new_installer, 'KEEP'))
        new = c['prefix']/APP_DATA
        self.assertEqual((new/'projects.dat').read_bytes(), b'["Scan1"]')
        self.assertEqual((new/'settings.dat').read_bytes(), b'{"Language": "en"}')
        self.assertEqual((new/'Gallery/shot.jpg').read_bytes(), b'photo')
        self.assertFalse((new/'Logs').exists()); self.assertFalse((new/'Projects').is_symlink())
        self.assertEqual(snapshot(self.exports/'Projects'), scans)
        self.assertEqual(snapshot(self.exports.with_name('CrealityScan-projects-before-1.1.0')), scans)
        after = snapshot(self.c['prefix'])
        # The launcher links Documents to the exports folder on every start; nothing else may differ.
        self.assertEqual({k: v for k, v in after.items() if k in before}, before)
        self.assertEqual(set(after) - set(before), {'drive_c/users/steamuser/Documents'})

    def test_failed_update_leaves_the_current_setup_in_use(self):
        config = self.config.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'GPU check'):
            self.run_update(fail=RuntimeError('GPU check failed'))
        self.assertEqual(self.config.read_bytes(), config)
        self.assertEqual([p.name for p in self.root.glob('config*')], ['config.local.json'])
        self.assertTrue((self.c['prefix']/APP_DATA/'projects.dat').is_file())

    def test_same_or_older_version_changes_nothing(self):
        config = self.config.read_bytes()
        self.assertIn('Nothing to update', self.run_update(self.old_installer))
        self.assertEqual(self.config.read_bytes(), config)
        self.assertFalse((self.root/'share/data-1.0.0').exists())

    def test_refuses_to_overwrite_a_used_install_of_the_new_version(self):
        used = self.root/'share/data-1.1.0/prefix'/APP_DATA; used.mkdir(parents=True)
        (used/'projects.dat').write_bytes(b'other scans')
        with self.assertRaisesRegex(RuntimeError, 'own project list'):
            self.run_update()
        self.assertEqual((used/'projects.dat').read_bytes(), b'other scans')

    def test_refuses_while_the_app_is_open(self):
        lock = common.owned(self.c); self.addCleanup(lock.close)
        with self.assertRaisesRegex(BlockingIOError, 'already open'):
            self.run_update()

    def test_projects_stuck_in_the_old_install_stop_the_update(self):
        link = self.c['prefix']/APP_DATA/'Projects'; link.unlink()
        (link/'Scan1').mkdir(parents=True); (link/'Scan1/project.obp').write_bytes(b'different scan')
        with self.assertRaisesRegex(RuntimeError, 'still inside the current install'):
            self.run_update()
        self.assertEqual((link/'Scan1/project.obp').read_bytes(), b'different scan')

    def test_backup(self):
        self.run_update(backup=False)
        self.assertFalse(self.exports.with_name('CrealityScan-projects-before-1.1.0').exists())
        with contextlib.redirect_stdout(io.StringIO()):
            first = update.backup_projects(self.exports, '1.1.0'); second = update.backup_projects(self.exports, '1.1.0')
        self.assertNotEqual(first, second)
        with patch('update.shutil.disk_usage') as usage, self.assertRaisesRegex(RuntimeError, '--no-backup'):
            usage.return_value.free = 1000; update.backup_projects(self.exports, '1.2.0')
        self.assertIsNone(update.backup_projects(self.root/'empty', '1.1.0'))

    def test_carry_over_does_not_follow_links(self):
        secret = self.root/'secret'; secret.mkdir(); (secret/'key').write_text('host file')
        data = self.c['prefix']/APP_DATA
        (data/'linkdir').symlink_to(secret); (data/'linkfile').symlink_to(secret/'key')
        new = self.root/'new'; new.mkdir()
        update.carry_over(self.c['prefix'], new)
        self.assertEqual({p.name for p in (new/APP_DATA).iterdir()}, {'projects.dat', 'settings.dat', 'Gallery'})

    def test_reports_models_saved_inside_the_old_install(self):
        (self.c['prefix']/update.APP/'part.stl').write_bytes(b'model')
        self.assertIn(str(self.c['prefix']/update.APP/'part.stl'), self.run_update())

    def test_setup_keeps_the_project_list_when_new_helpers_need_a_reinstall(self):
        aside = self.root/'share/data.previous'
        def set_aside(c):
            os.rename(c['data_dir'], aside); return aside
        def install(c):
            common.owned(c, create=True).close(); self.make_install(c, b'old sdk')
        with patch.multiple(creality, install=install, dependencies=DEFAULT, diagnose=DEFAULT), \
             patch.multiple(onboard, helpers=DEFAULT, set_aside_incomplete=DEFAULT, finish=DEFAULT, find_installer=lambda: None), \
             patch('onboard.set_aside_outdated', set_aside), contextlib.redirect_stdout(io.StringIO()), \
             patch('sys.argv', ['creality.py', '--config', str(self.config), 'setup']):
            creality.main()
        self.assertEqual((self.c['prefix']/APP_DATA/'projects.dat').read_bytes(), b'["Scan1"]')
        self.assertTrue((aside/'prefix'/APP_DATA/'projects.dat').is_file())

    def test_setup_mentions_the_update(self):
        out = io.StringIO()
        with patch('onboard.find_installer', return_value=self.new_installer), contextlib.redirect_stdout(out):
            onboard.prepare(self.config)
        self.assertIn('creality.py update', out.getvalue())


if __name__ == '__main__':
    unittest.main()
