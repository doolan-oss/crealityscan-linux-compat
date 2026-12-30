# Compatibility and acceptance boundaries

CrealityScan 4.3.5 (December 2026) installs, passes diagnostics and starts with
the unchanged bridge; live scanning with it is not yet reported, including
whether the blue-laser OpenCL fix still matches its kernel. A user reports
scanning with 4.3.3 working, and its logs show that fix still matching (see
VALIDATION.md).
Known original setup: CrealityScan 4.3.2, SDK 3.5.3.260921, Pika firmware 1.1.1,
CachyOS x86-64, RX 6800 XT, ROCm OpenCL, standalone Wine 11 with Proton 11.0's
DXVK, XWayland. The pinned official DXVK 3.1.1 with CI-built helpers has since
passed live USB scanning in every mode the user tried, at about 80–90 FPS in
Laser Lines mode, the same as the earlier install. Prebuilt helpers are built
on Ubuntu 24.04 and need glibc 2.39 or newer; GPU detection in setup picks one GPU and can be overridden with
`--gpu-name`. NVIDIA: one user's T600 laptop GPU (TUXEDO OS, KDE Wayland) passed
setup and diagnostics with NVIDIA device access and PRIME offload. Another user's
T1200 laptop GPU (Ubuntu 26.04, GNOME Wayland) scans with a Pika at about 70 FPS in
blue laser mode. The RX 6800 XT allocation fix does not apply to NVIDIA.
USB support covers the Pika (USB ID 2bc5:0c0b). The Sermoon S1 (2bc5:0c06)
and the CR-Scan Raptor (2bc5:06a8) have experimental
profiles built from owners' survey reports, untested on the hardware and off by
default (see USB.md). Three more are off by default but have been used by one owner
each. The CR-Scan Otter (2bc5:06da): an infrared scan at 29-30 fps with fusion, meshing
and texture, in 4.3.2 on an RTX 3060 laptop GPU (Linux Mint 22.3); part of the texture
was doubled, cause not known, and calibration is unreported. The Otter Lite Basic (2bc5:0c09): calibration, a full scan and export work, but
the app does not reconnect after calibration until reopened, and manual colour
exposure is refused. The Ferret SE (2bc5:069c): several scans, with fusion, meshing
and texture; calibration is untested, and another owner saw a solid white preview.
With another Creality scanner connected, USB launch opens the app without it and
points to `creality.py survey`, a read-only report owners can share to help add support.
Other scanners, firmware, GPU families, OpenCL stacks and app versions are not
validated by making configuration portable. The allocation change remains
restricted to AMD RX 6800 XT (gfx1030) and RX 9000 series (gfx1200, gfx1201) contexts;
in the latter it was tested on an RX 9070 XT only. Other hardware requires new evidence.

In the original development setup, Wi-Fi infrared capture/fusion/export/reopen,
blue-laser acquisition, USB preview/acquisition, marker-free preview and Local
Detail operation were observed. The USB Fast allocator reached about 30 fps
marker-free preview after a device-memory change. Full moving acquisition,
fusion/export and extended stability were not all revalidated on that final
allocator build. These historical results do not automatically validate this
freshly packaged prefix. In the packaged fresh prefix, a short USB Blue Laser
with markers scan passed preview (approximately 110 FPS reported by the user),
point-cloud acquisition, mesh generation, STL export and reopening. See
[VALIDATION.md](VALIDATION.md) for evidence and remaining untested cases.

GPUs with 4 GB: CrealityScan 4.3.2 tests the GPU at startup with a single 1 GiB buffer.
A user's NVIDIA T1200 refused it (`Can not create buffer: db`, error -61), and Auto
Select then chose no GPU. Standard fusion at 0.10 mm needs one and failed with
`0x32620101`; 0.11 mm and coarser worked. Refusing the same buffer on an RX 9070 XT
gave the same error, and choosing the GPU under Settings > Preference > GPU Preference
fixed it there, also after a restart. That is not yet confirmed on a 4 GB card.

Known issues: reconnect can leave the SDK in a frame-pairing failure state;
a physical scanner power cycle recovered one occurrence. Another reconnect
session reported Wine's SuspendThread loop failure. Dense capture once produced
a ROCm SDMA memory fault; process-local HSA_ENABLE_SDMA=0 supported a later
successful capture but is not a proven universal cure. Preserve projects and
logs before investigating, and do not silently modify a working installation.

The hardened sandbox hides other host-home files. The app can save only to its
Windows Documents folder (the exports folder, which also holds its projects) and
its own prefix; its save dialog
may open in the install folder first, so choose Documents. Importing a model
needs it copied into the exports folder. Wi-Fi requires the user's existing
network setup and shares host networking; see [SECURITY.md](../SECURITY.md) for
this weaker boundary. USB mode deliberately has no network, so vendor
cloud/login/update services may log expected failures, and importing a project
from a phone shows no QR code: the app has no address to put in it. Wi-Fi mode
gives the app a network, but phone import with it is untested.

Calibration downloads the calibration board's data by serial number. For that,
set `allow_host_network: true` in the config and run one session with
`python3 scripts/creality.py launch --mode usb --network`, then return to the menu
entry (no network). **Decline any firmware update it offers:** with a network the
app also downloads scanner firmware by itself, and installing firmware through this
setup is untested (see [SECURITY.md](../SECURITY.md)).

The default desktop display shares your X server with other X11 apps; the
optional isolated display (xwayland-satellite) needs XWayland 23.1+ and is not
packaged by Ubuntu, so Ubuntu 22.04 cannot use it. Window behavior has been
checked only on KDE Plasma (Wayland), on CachyOS and Kubuntu; GNOME is untested.
Unity pauses startup while its window lacks focus; a window that opens in the
background waits until clicked. Live scanning, export and the post-export folder
window have not yet been retested on either display mode.

The app draws its own title bar, so the launcher turns off the window manager's
for `CrealityScan.exe` (Wine's `Decorated` setting, once per install). With both,
clicks landed a title bar's height too low on KDE. Un-maximised, the window can
start larger than the screen.

No scanner performance test, live preview, acquisition, tracking quality, mesh
accuracy or export can be established by synthetic camera/OpenCL/GUI smoke tests.
For a fresh prefix, perform those hardware checks separately with a suitable
marked object. GUI smoke only checks startup logs, not sustained responsiveness.

The optional native recorder/replay tool is independent of Wine and vendor DLLs.
It records raw stereo/colour/metadata and replays them; it does not reconstruct
3D, supply calibration or implement a mobile scanner app. Its recording data,
calibration investigations and private engineering handoff are not in this repo.

The live scan results above predate the security hardening. Fresh installation,
GPU diagnostics and startup must be distinguished from a new live scan acceptance
test; see the security-hardening section in VALIDATION.md.
