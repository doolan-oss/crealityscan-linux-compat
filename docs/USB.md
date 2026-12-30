# USB access and isolation

The Pika is identified by USB VID:PID 2bc5:0c0b and its measured extension-unit
GUID. Capture and metadata nodes come from sysfs, not fixed `/dev/videoN` names.
For multiple scanners, set `scanner_serial` in ignored local configuration.

## Scanner models

`scripts/models.py` describes each model the bridge can present to the SDK: USB
product ID, extension units, and the camera stream modes of each camera (the RGB
camera's MJPEG modes are also offered as NV12 and RGB24, decoded natively). The
launcher passes the connected model's profile to the bridge and helpers in the
environment (format in `src/usb-bridge/scanner-profile.h`), so a profile can
change without rebuilding the helpers. The Pika profile reproduces the values
the bridge used before profiles existed.

| Model | USB ID | Status |
|---|---|---|
| Creality Pika | 2bc5:0c0b | Supported |
| Creality Sermoon S1 | 2bc5:0c06 | Experimental, untested; off by default |
| Creality CR-Scan Otter | 2bc5:06da | Experimental, scanned by one owner; off by default; needs helpers-v3 or newer |
| Creality Otter Lite Basic | 2bc5:0c09 | Experimental; calibration, scan and export reported by one owner; off by default; needs helpers-v5 or newer |
| Creality CR-Scan Raptor | 2bc5:06a8 | Experimental, untested; off by default; needs helpers-v5 or newer |
| Creality CR-Scan Ferret SE | 2bc5:069c | Experimental, scanned by one owner; off by default; needs helpers-v5 or newer |

The Sermoon S1 profile comes from a user's `survey` report: the same interface
layout and unit-4 extension unit as the Pika, an extra unit 6 (which the SDK is
not known to use; requests for it are forwarded and logged), and different
camera modes (greyscale up to 1600x1200 at 90 fps, colour up to 1920x1200). To
try it:

```sh
python3 scripts/creality.py experimental sermoon-s1
```

then start CrealityScan as usual.

The CR-Scan Otter profile also comes from a `survey` report. The Otter differs
more: three cameras (depth "De", IR and colour "RG", interfaces 0, 2 and 4, HID
at interface 6), 10-bit greyscale (`Y10`) formats, and two Orbbec "ORBB"
extension units (8 and 12) besides unit 4. The installed SDK groups its product
ID with the Otter Lite in its `AvatarDevice` class and, like the Pika's, speaks
the unit-4 vendor protocol. On Windows each camera has its own extension-unit
topology and the SDK uses the last vendor-specific node of a camera, so the
bridge gives each Otter camera only its own units, in its own descriptor order
(`PIKA_XU_0`, `_1`, `_2`). Y10 frames are passed on exactly as the camera sends
them, and frames that arrive without UVC metadata are passed on (and logged)
instead of refused. To try it, run `python3 scripts/creality.py experimental otter`.

The Otter Lite Basic has the Otter's interface layout and units, at up to 60 fps
on USB 3. Most of its frames reach user space without UVC metadata, so the frame
helper rebuilds the missing 12-byte headers from the last good device timestamp.
To try it, run `python3 scripts/creality.py experimental otter-lite-basic`.

The CR-Scan Raptor profile comes from the `survey` report in issue #13. Like
the Otter it has three cameras (left IR, right IR and colour at interfaces 0, 2
and 4, HID at 6) and extension units 4, 8 and 12, so it uses the same
per-camera units. As on the Otter, frames
that arrive without UVC metadata are kept, with rebuilt timestamps: related scanners
lose most of theirs on Linux. The IR cameras offer only
their GREY modes and not 1280x800: the owner's native capture showed incomplete
1280x800 frames and headerless MJPEG frames from the left camera. The SDK's own
Raptor defaults (both IR cameras at 1920x1200, 50 fps) are offered. The left
camera also lists a 14-bit format (`Y14`) that uvcvideo does not expose. The
owner also found that an ASMedia ASM2142 card behind a VIA VL822 hub dropped
left-camera frames, so use a port on the mainboard's own USB controller. To try
it, run `python3 scripts/creality.py experimental raptor`.

The CR-Scan Ferret profile comes from a Ferret SE, whose USB product name is just
"CR-Scan Ferret"; whether other Ferret models share its product ID is not known.
Its cameras, formats and extension units are the Otter's, except that unit 12
lists no controls. Many frames arrive with empty UVC metadata, so, as on the Otter,
metadata is not required: the frame helper rebuilds the missing timestamps (from
helpers-v5 on), which took the cameras from about 4 to about 30 fps. Connect it to a USB 3 port. To try it, run
`python3 scripts/creality.py experimental ferret`.

Each USB launch writes `scanner.txt` (model,
profile, each camera's extension units and the controls they list, camera
formats; no serial) beside `wine.log`, `frames.log` (stream requests),
`controls.log` (extension-unit traffic, with the errno name of any request the
camera refuses) and `bridge.log` (what the SDK asked the bridge for: cameras and
formats it opened, extension-unit nodes, refused requests). For an experimental model, launch warns about extension units
that differ from the profile but continues, so that first test runs still
produce these logs. The survey also prints the raw USB device and configuration
descriptors, which contain no strings or serial number. `python3 scripts/creality.py logs`
bundles those and the app's own logs, including the SDK's `ScannerStreamSDK.log`
(which stream modes the SDK wants), into one zip file to attach to a report.
`python3 scripts/creality.py experimental sermoon-s1 --off` (or `otter --off`) turns it off again. The
launcher also finds the device's HID nodes and forwards measured descriptors.

Check Linux access first: V4L2 image/metadata and HID nodes must be readable and
writable by your logged-in desktop user. Native `uvcvideo` normally supplies the
video nodes; a Windows USB driver inside Wine does not provide Linux access.
If HID/USB access is missing, these narrowly scoped udev rules can be installed
by an administrator after checking local policy:

```text
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="2bc5", ATTR{idProduct}=="0c0b", TAG+="uaccess"
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="2bc5", ATTRS{idProduct}=="0c0b", TAG+="uaccess"
```

`config/70-creality-pika.rules` contains these lines and the same two for the
Sermoon S1 (`0c06`), the CR-Scan Otter (`06da`), the Otter Lite Basic (`0c09`), the
CR-Scan Raptor (`06a8`) and the CR-Scan Ferret SE (`069c`). Desktop sessions usually get camera access automatically,
but not HID access, which is why the rule is needed. Setup and each USB launch
check that you can open the connected scanner's camera and HID nodes. If you
can't, they name the blocked nodes and give the command that installs the rule;
if the rule is already installed, they say to unplug and replug the scanner first.

Reload rules and reconnect the scanner for the active seat ACL to apply. This
project does not automatically write `/etc`, add broad world-writable permissions
or install camera/kernel drivers. Diagnose access separately from camera support.

USB launch creates private PID/network/tmp namespaces. Only this scanner's
verified camera/metadata/HID nodes plus the selected graphics devices are exposed.
With no Pika connected, no scanner node is exposed, no helper is started and the
bridge's camera backend stays disabled; the app opens without a scanner.
The private helper endpoints use a per-launch random token. Synthetic diagnostics
expose none of those hardware nodes and use a clearly synthetic identity.

An app/session lock protects this installation. A scanner lock plus process/node
ownership checks prevents ordinary conflicting use. To coordinate with an older
checkout, set `scanner_lock_root` to its existing workspace; both will use
`.creality-usb-bridge-test.lock`. Otherwise the public launcher's scanner lock is
local to data_dir. Do not run multiple scanner tools concurrently; uncooperative
external applications can race an ownership check.

Wi-Fi mode exposes no scanner USB nodes but shares host network. It does not
configure a Wi-Fi adapter, SSID, password, route or firewall. Resolve discovery
failures from current routing/log evidence rather than applying another user's
interface-specific firewall recipe.
