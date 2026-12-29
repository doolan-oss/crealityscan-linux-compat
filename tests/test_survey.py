"""Scanner survey and launch messages, using a fake sysfs tree."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import DEFAULT, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'tools/pika-recorder')]
import creality
import survey
import usb

GUID = bytes.fromhex('a15157a5c5f35e4a8d5a6854b8fa2716')


class SurveyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'usb'
        self.device('1-2', '2bc5', '0c0b', 'Creality', 'Creality Pika', xu=True)
        self.device('1-3', '2bc5', '0abc', 'Creality', 'Lizard')
        self.device('1-4', '046d', '0825', 'Logitech', 'HD Webcam')
        self.device('1-5', '2bc5', '0c06', 'Creality', 'Creality Sermoon S1', xu=True)

    def device(self, name, vid, pid, maker, product, xu=False):
        d = self.root/name; d.mkdir(parents=True)
        for key, value in (('idVendor', vid), ('idProduct', pid), ('manufacturer', maker), ('product', product),
                           ('serial', 'SECRET123'), ('bcdDevice', '0419'), ('speed', '5000')):
            (d/key).write_text(value + '\n')
        # A VideoControl interface descriptor, then its extension unit.
        unit = bytes([9, 4, 0, 0, 0, 0x0e, 1, 0, 0, 26, 0x24, 0x06, 4]) + GUID + bytes([1, 1, 1, 1, 1, 0]) if xu else b''
        (d/'descriptors').write_bytes(bytes([18, 1]) + bytes(16) + bytes([9, 2]) + bytes(7) + unit)
        intf = d/f'{name}:1.0'; intf.mkdir()
        for key, value in (('bInterfaceNumber', '00'), ('bInterfaceClass', '0e'),
                           ('bInterfaceSubClass', '01'), ('bInterfaceProtocol', '00')):
            (intf/key).write_text(value + '\n')
        (intf/'driver').symlink_to(self.root.parent/'uvcvideo')
        (self.root.parent/'uvcvideo').mkdir(exist_ok=True)

    def test_report_lists_scanners_without_serials(self):
        text = survey.report(self.root, self.root/'none', self.root/'none')
        self.assertIn('USB 2bc5:0c0b  Creality Creality Pika', text)
        self.assertIn('USB 2bc5:0abc  Creality Lizard', text)
        self.assertIn('USB 2bc5:0c06  Creality Creality Sermoon S1', text)
        self.assertIn('interface 00: video (UVC) (class 0e/01/00), uvcvideo', text)
        self.assertIn('UVC extension units, camera 0 (interface 0): unit 4 ' + GUID.hex() + ' (selectors 1)', text)
        self.assertIn('  USB descriptors (hex):\n    1201', text)
        self.assertNotIn(b'SECRET123'.hex(), text)
        self.assertNotIn('SECRET123', text)
        self.assertNotIn('Webcam', text)

    def test_other_scanners_excludes_known_models(self):
        self.assertEqual(survey.other_scanners(self.root), ['Lizard (USB 2bc5:0abc)'])
        with tempfile.TemporaryDirectory() as empty:
            self.assertIn('No Creality', survey.report(Path(empty), self.root, self.root))

    def test_known_models_attached(self):
        self.assertEqual(survey.known_attached(self.root), ['Creality Pika', 'Creality Sermoon S1'])
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(survey.known_attached(Path(empty)), [])


class NoScannerTests(unittest.TestCase):
    """USB launch opens the app without a scanner only when no usable scanner is connected."""
    PIKA = {'serial': 'A1', 'pid': '0c0b', 'usb_path': '/none', 'nodes': {}}

    def find(self, found, attached=(), others=(), serial=None, enabled=()):
        with patch('usb.discover', return_value=found), \
             patch('survey.known_attached', return_value=list(attached)), \
             patch('survey.other_scanners', return_value=list(others)):
            return usb.select({'scanner_serial': serial, 'experimental_scanners': list(enabled)})

    def test_no_usable_pika(self):
        for kwargs, message in (({'found': []}, 'No supported Creality scanner found'),
                                ({'found': [], 'others': ['Lizard (USB 2bc5:0abc)']},
                                 'Lizard.*covers only the Creality Pika'),
                                ({'found': [self.PIKA], 'serial': 'B2'}, 'scanner_serial')):
            with self.subTest(message=message), self.assertRaisesRegex(usb.NoScanner, message):
                self.find(**kwargs)

    def test_connected_pika_problems_still_stop_the_launch(self):
        other = dict(self.PIKA, serial='B2')
        for kwargs, message in (({'found': [], 'attached': ['Creality Pika']}, 'Creality Pika is connected, but its cameras are not available'),
                                ({'found': [self.PIKA, other]}, 'More than one scanner')):
            with self.subTest(message=message), self.assertRaisesRegex(RuntimeError, message) as caught:
                self.find(**kwargs)
            self.assertNotIsInstance(caught.exception, usb.NoScanner)

    def test_picks_the_pika(self):
        other = dict(self.PIKA, serial='B2')
        self.assertIs(self.find([self.PIKA])[0], self.PIKA)
        self.assertIs(self.find([self.PIKA, other], serial='B2')[0], other)

    def test_experimental_scanner_must_be_turned_on(self):
        s1 = dict(self.PIKA, pid='0c06')
        with self.assertRaisesRegex(usb.NoScanner, 'experimental sermoon-s1'):
            self.find([s1])
        self.assertEqual(self.find([s1], enabled=['sermoon-s1'])[1].key, 'sermoon-s1')

    def launch(self, prepare):
        c = {'data_dir': Path('/none'), 'prefix': Path('/none/prefix')}
        with patch.multiple(creality, dependencies=DEFAULT, owned=DEFAULT, verify_install=DEFAULT, prepare_exports=DEFAULT,
                            logdir=DEFAULT, wine=DEFAULT, notify=DEFAULT) as mocks, patch('usb.prepare', prepare), \
             contextlib.redirect_stdout(io.StringIO()):
            mocks['logdir'].return_value = Path('/none/logs'); mocks['wine'].return_value = 0
            creality.launch(c, 'usb')
        return mocks

    def test_launch_without_scanner_exposes_no_devices_or_network(self):
        mocks = self.launch(Mock(side_effect=usb.NoScanner('No Creality Pika found over USB.')))
        kwargs = mocks['wine'].call_args.kwargs
        self.assertEqual((kwargs['extra'], kwargs['devices'], kwargs['network']), ({}, [], False))
        self.assertNotIn('backend', kwargs)  # wine() defaults to the disabled camera backend
        self.assertIn('Opening without a scanner', mocks['notify'].call_args.args[0])

    def test_launch_with_scanner_passes_it_through(self):
        mocks = self.launch(Mock(return_value=({'PIKA_CAMERA_BACKEND': 'v4l2'}, ['/dev/video9'], None)))
        kwargs = mocks['wine'].call_args.kwargs
        self.assertEqual((kwargs['extra'], kwargs['devices']), ({'PIKA_CAMERA_BACKEND': 'v4l2'}, ['/dev/video9']))
        mocks['notify'].assert_not_called()

    def test_launch_stops_when_the_connected_scanner_is_unusable(self):
        with self.assertRaisesRegex(RuntimeError, 'permissions'):
            self.launch(Mock(side_effect=RuntimeError('Missing camera/HID permissions')))


if __name__ == '__main__':
    unittest.main()
