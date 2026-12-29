"""run-wine.sh turns off window-manager title bars for the app, once per install."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = r'Z:\data dir\prefix\drive_c\Program Files\CrealityScan\CrealityScan.exe'
SECTION = r'[Software\\Wine\\AppDefaults\\CrealityScan.exe\\X11 Driver]'


class TitleBarTests(unittest.TestCase):
    def calls(self, program, registry='', fail_reg=False):
        """The Wine commands run-wine.sh issues, recorded by a stand-in runner."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root/'bin').mkdir(); (root/'prefix').mkdir()
            (root/'prefix/user.reg').write_text(registry)
            (root/'bin/wineserver').write_text('#!/bin/sh\n')
            (root/'bin/wine').write_text('#!/bin/sh\nprintf "%s|" "$@" >> "$RECORD"; echo >> "$RECORD"\n'
                                         + ('[ "$1" = reg ] && exit 1\nexit 0\n' if fail_reg else ''))
            for name in ('wine', 'wineserver'):
                (root/'bin'/name).chmod(0o755)
            result = subprocess.run(['bash', str(ROOT/'scripts/run-wine.sh'), program, '-logFile', 'x'], capture_output=True, text=True,
                                    env={'PATH': os.environ['PATH'], 'CREALITY_RUNNER': d, 'CREALITY_WORKDIR': d,
                                         'WINEPREFIX': str(root/'prefix'), 'RECORD': str(root/'record')})
            self.assertEqual(result.returncode, 0, result.stderr)
            return (root/'record').read_text().splitlines()

    def test_set_before_the_first_app_start(self):
        setting, app = self.calls(APP)
        self.assertEqual(setting, r'reg|add|HKCU\Software\Wine\AppDefaults\CrealityScan.exe\X11 Driver|/v|Decorated|/d|N|/f|')
        self.assertEqual(app, APP + '|-logFile|x|')

    def test_existing_choice_is_kept(self):
        self.assertEqual(self.calls(APP, SECTION + ' 1798405668\n"Decorated"="Y"\n'), [APP + '|-logFile|x|'])

    def test_installer_and_probes_are_left_alone(self):
        for program in (r'Z:\Downloads\CrealityScan_win_4.3.5.exe', r'Z:\diagnostics\opencl-probe.exe'):
            with self.subTest(program=program):
                self.assertEqual(self.calls(program), [program + '|-logFile|x|'])

    def test_app_still_starts_if_it_cannot_be_set(self):
        self.assertEqual(len(self.calls(APP, fail_reg=True)), 2)


if __name__ == '__main__':
    unittest.main()
