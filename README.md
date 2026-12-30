# CrealityScan on Linux — community Pika support

Run **CrealityScan 4.3.5** (or 4.3.3, 4.3.2) with a **Creality Pika** scanner on Linux (other
Creality scanners: [see below](#other-creality-scanners)). The app runs
in Wine inside a sandbox, opens as normal desktop windows, and saves your scans
to an ordinary `Documents/CrealityScan` folder. This is an unofficial,
experimental community project; you supply the CrealityScan installer yourself.

Tested on CachyOS with an AMD RX 6800 XT (ROCm OpenCL) on KDE Plasma. A user
also reports setup and the GPU check passing on TUXEDO OS with an NVIDIA T600
laptop GPU. Scanning with CrealityScan 4.3.3 works for a user on Kubuntu 26.10.
CrealityScan 4.3.5 installs, passes the GPU check and starts with an NVIDIA RTX
5060 laptop GPU; scanning with 4.3.5 is not yet reported. Other distributions
and GPUs may work but are untested; read [LIMITATIONS.md](docs/LIMITATIONS.md)
before relying on it.

## Install

1. Install the required packages:
   - Arch/CachyOS: `sudo pacman -S --needed git bubblewrap python psmisc procps-ng gst-libav`
   - Ubuntu 24.04 or newer: `sudo apt install git bubblewrap python3 psmisc procps gstreamer1.0-libav`

   The GStreamer package decodes the app's H.264 tutorial videos; without it
   CrealityScan closes on its first launch. Setup reminds you if it is missing.

   The CrealityScan installer is a 32-bit Windows program, so Wine also needs
   32-bit X11 libraries. Systems with Steam usually have them already. On
   Debian/Ubuntu:

   ```sh
   sudo dpkg --add-architecture i386 && sudo apt update
   sudo apt install libx11-6:i386 libxext6:i386 libxcursor1:i386 libxi6:i386 \
     libxfixes3:i386 libxcomposite1:i386 libxinerama1:i386 libxrender1:i386 \
     libxrandr2:i386 libxxf86vm1:i386 libfontconfig1:i386
   ```

   Without them the installer stops with `System Error. Code: 120. Call not
   implemented.` in its `installer.log`.

   Your GPU also needs a Vulkan driver and an OpenCL driver. On AMD, the tested
   OpenCL driver is ROCm (`rocm-opencl-runtime` on Arch/CachyOS). On NVIDIA, use
   the proprietary driver with its OpenCL support (`opencl-nvidia` on Arch).
   On laptops that also have Intel or AMD graphics, setup selects the NVIDIA GPU.
   AMD GPUs without ROCm (for example integrated Radeon graphics) can use Mesa's
   Rusticl OpenCL driver with extra settings; see
   [docs/SETUP.md](docs/SETUP.md#configure-fish-and-bash-compatible).
2. Download **CrealityScan 4.3.5 for Windows** (`CrealityScan_win_4.3.5.exe`)
   from Creality into your Downloads folder. The 4.3.3 and 4.3.2 installers are
   also accepted; setup identifies each one by its checksum.
3. Get this project and run setup:

   ```sh
   git clone https://github.com/doolan-oss/crealityscan-linux-compat.git
   cd crealityscan-linux-compat
   python3 scripts/creality.py setup
   ```

   Setup downloads the rest (Wine, DXVK and this project's prebuilt helpers,
   about 100 MB), checks every download against a pinned checksum, installs
   CrealityScan, runs a GPU check and adds **CrealityScan** to your app menu.
   Allow about 3 GB of disk space.
4. If setup prints a `sudo` command for scanner access, run it once, then
   unplug and replug the scanner.
5. Connect the scanner by USB and open **CrealityScan** from your app menu.
   It also opens without the scanner, for working on existing projects.

Keep the `crealityscan-linux-compat` folder: the menu entry runs from it.

## Updating CrealityScan

Download the newer supported installer into Downloads, close CrealityScan, then
in the project folder run:

```sh
git pull
python3 scripts/creality.py update
```

Your scans, project list and settings are kept. The new version is installed
beside the old one, your `Projects` folder is first copied to
`Documents/CrealityScan-projects-before-<version>`, and the menu entry switches
over only once everything has passed. The old install stays as it was; the
command prints where it is and how to go back to it.

## Using it

- **With or without the scanner:** the app opens either way. It finds the scanner
  only while starting, so to scan, connect the Pika first; if the app is already
  open, close it, connect the Pika and open it again.
- **Saving:** in the app's save dialog choose **Documents**. That is
  `~/Documents/CrealityScan` on Linux; projects are kept in its `Projects` folder.
  To import a model, copy it into that folder first.
- **Startup:** if the window opens behind other windows, click it. The app pauses
  loading while it is in the background.
- **Fusion fails with `0x32620101`** (seen on a 4 GB NVIDIA card, Standard at
  0.10 mm): in the app's Settings > Preference, set **GPU Preference** to your GPU
  instead of Auto Select.
- **Setup stopped with an error?** Fix the cause and run setup again. A
  half-finished install is moved aside to `data.previous-…` automatically
  (delete it once setup finishes); your scans are not touched.
- **Problems:** if the app can't start you'll usually get a desktop notification; logs
  are in `~/.local/share/crealityscan-linux/data/logs` (`data-<version>/logs`
  after an update). Wi-Fi mode and other
  options are in [SETUP.md](docs/SETUP.md).

**Help test it:** this has only been tested on one computer. Whether it worked
or not, please file a
[hardware report](https://github.com/doolan-oss/crealityscan-linux-compat/issues/new?template=hardware-report.yml)
with your distribution and GPU.

To uninstall, delete `~/.local/share/crealityscan-linux`,
`~/.local/share/applications/crealityscan-linux.desktop` and the
`crealityscan-linux-compat` folder. Your scans in `~/Documents/CrealityScan` stay.

## Other Creality scanners

The **Creality Pika** is supported. The **Otter Lite Basic**,
**CR-Scan Ferret SE**, **Sermoon S1**, **CR-Scan Otter** and **CR-Scan Raptor** have
experimental support; so far one owner each has reported full scans with the Otter,
the Otter Lite Basic and the Ferret SE. If you have one, run
`python3 scripts/creality.py experimental` to see its name, turn it on once with, for
example, `python3 scripts/creality.py experimental raptor`, and start CrealityScan,
then run `python3 scripts/creality.py logs` and attach the zip file it saves to
your hardware report, whether or not scanning worked (see [USB.md](docs/USB.md)).
With another scanner connected the app opens without it and says so.
CrealityScan itself supports other Creality scanners (such as other
Raptor and Ferret models), and they may be possible to add. If you have one:

1. Connect it by USB and run `python3 scripts/creality.py survey` in the
   project folder. It describes how the scanner connects (USB IDs, camera
   formats); it changes nothing and contains no serial numbers.
2. Paste the output into a
   [hardware report](https://github.com/doolan-oss/crealityscan-linux-compat/issues/new?template=hardware-report.yml)
   along with the scanner's model name.

Wi-Fi mode doesn't use the USB bridge, so a scanner with Wi-Fi might already
work in Wi-Fi mode. That is untested; see Wi-Fi in [SETUP.md](docs/SETUP.md).

## About the Releases page

`helpers-v*` releases hold this project's prebuilt helper programs (the USB
camera bridge, OpenCL fixes and diagnostics). **You don't need to download
anything from Releases:** setup fetches and checks the right one automatically.
Their "Source code" archives are snapshots of the commit the helpers were built
from; install from the main branch as above.

## Status

Before security hardening, the packaged setup passed a fresh-install **USB Blue
Laser with markers** test: live preview (approximately 110 FPS reported),
point-cloud acquisition, mesh generation, STL export and reopening in
CrealityScan. With the current hardened launcher and desktop display, a live USB
scan, STL export to Documents and reopening of moved projects passed (Proton 11.0
DXVK). With the official DXVK 3.1.1 now pinned and the CI-built helpers, live USB
scanning worked in every mode the user tried, at about 80–90 FPS in Laser Lines
mode on the RX 6800 XT. Other scan modes, extended
stability and other hardware remain untested; see
[VALIDATION.md](docs/VALIDATION.md).

## For developers

The USB bridge supplies camera enumeration, device identity/control interfaces
and real Linux V4L2 image/metadata transport to the Windows SDK. Scoped OpenCL
helpers address observed blue-laser compiler and RX 6800 XT allocation issues.
No patched vendor binary, vendor kernel source, Wine distribution, driver,
installer, recording or user prefix is included. [SETUP.md](docs/SETUP.md) covers
the manual recipe and building the helpers from source.

```sh
python3 scripts/creality.py --help
```

Project layout:

- `src/usb-bridge/`: Windows Media Foundation shim and native transport helpers.
- `src/opencl/`: opt-in, prefix-scoped compatibility and allocation fixes.
- `src/probes/`: transparent Windows rendering/OpenCL correctness probes.
- `scripts/`: config, build, isolated installer and launcher.
- `config/`: public example and pinned dependency hashes; personal config stays local.
- `tools/pika-recorder/`: [native recorder/replay](docs/NATIVE_RECORDER.md), no Wine or vendor DLLs.
- `tests/`, `docs/`: offline checks, setup and measured limitations.

Build products go in ignored `build/`. Installed software goes in a
user-selected **new** data directory outside source; projects and exports go in
the exports folder. Normal launches never recreate
a prefix; setup refuses unowned or incompletely populated locations. Existing
Steam/Proton installations are read-only inputs, not modified. Dependencies and
installed executables are checked against a host-only baseline before launch.
See [SECURITY.md](SECURITY.md) for filesystem/display isolation, Wi-Fi exceptions
and recording-input limits. Earlier prefixes require a new installation; they
are never migrated or rebaselined automatically.

Original source is MIT-licensed; see [NOTICE.md](NOTICE.md), the
[provenance audit](docs/PROVENANCE.md) and [third-party notices](THIRD_PARTY_NOTICES.md). Do not include local configs, logs, prefixes or recordings in issues
or commits without reviewing their contents. No GitHub publication is automated.
