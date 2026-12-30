# Setup

## Quick setup

1. Install the runtime packages (no compilers needed):
   - Arch/CachyOS: `sudo pacman -S --needed bubblewrap python psmisc procps-ng gst-libav`
   - Ubuntu 24.04 or newer: `sudo apt install bubblewrap python3 psmisc procps gstreamer1.0-libav`
   - Fedora: also install `gstreamer1-plugin-openh264`

   Wine plays the app's H.264 tutorial videos through your system's GStreamer.
   Without an H.264 decoder CrealityScan closes when it plays one, which happens
   on its first launch. Setup and `doctor` print the command if none is found.

   The installer is 32-bit, so Wine also needs 32-bit X11 libraries (often
   already present where Steam is installed). On Debian/Ubuntu:

   ```sh
   sudo dpkg --add-architecture i386 && sudo apt update
   sudo apt install libx11-6:i386 libxext6:i386 libxcursor1:i386 libxi6:i386 \
     libxfixes3:i386 libxcomposite1:i386 libxinerama1:i386 libxrender1:i386 \
     libxrandr2:i386 libxxf86vm1:i386 libfontconfig1:i386
   ```

   Without them Wine's 32-bit display driver (`i386-unix/winex11.so`) cannot
   load, explorer does not start and the installer's `installer.log` ends with
   `System Error. Code: 120. Call not implemented.` (`CreateWindowExW` fails).
   `wine.log` does not show the cause because setup runs Wine with
   `WINEDEBUG=-all`.

   Your GPU also needs a working Vulkan driver and an OpenCL driver. The tested
   combination is an AMD RX 6800 XT with ROCm OpenCL (`rocm-opencl-runtime` on
   Arch). NVIDIA needs the proprietary driver with OpenCL; a user's NVIDIA T600
   laptop passed setup and diagnostics. Other GPUs and OpenCL drivers are
   untested (see LIMITATIONS.md).
2. Download **CrealityScan 4.3.5 for Windows** (`CrealityScan_win_4.3.5.exe`)
   from Creality into your Downloads folder. 4.3.3 and 4.3.2 are also accepted.
3. From this repository, run:

   ```sh
   python3 scripts/creality.py setup
   ```

Setup downloads the pinned Wine runner and DXVK into
`~/.local/share/crealityscan-linux/runtime`, checking each archive's SHA-256
before unpacking it. It then:

- finds the installer by checksum
- detects your GPU (the discrete one, if you also have integrated graphics)
- writes `config.local.json`
- installs CrealityScan into `~/.local/share/crealityscan-linux/data`
- runs the diagnostics
- adds **CrealityScan** to your app menu

If no scanner USB rule is installed, it prints the one `sudo` command needed.
Rerunning setup reuses finished steps. Options: `--installer PATH`, `--gpu-name NAME`.

Helper binaries come from a pinned prebuilt release when one is pinned in
`config/versions.lock.json`. Each release is built by this repository's GitHub
Actions workflow (see THIRD_PARTY_NOTICES.md). Until a release is pinned,
setup builds them from source, which needs the build packages below.

## Manual setup and building from source

The rest of this guide is the step-by-step recipe that `setup` automates, for
custom locations or building from source. It pins the tested CrealityScan
installers (4.3.5, 4.3.3 and 4.3.2), Wine runner and DXVK release in `config/versions.lock.json` and rejects different
hashes rather than applying version-specific shims to untested binaries.
This is functional reproducibility from pinned inputs, not a claim of
bit-identical compiler output across toolchains or support for every GPU or
distribution.

Building from source also needs GCC, Clang, LLD (`lld-link`), LLVM
(`llvm-dlltool`), Linux UAPI headers, libyuv and OpenCL headers:

- Arch/CachyOS: `gcc clang lld llvm libyuv opencl-headers`
- Ubuntu 24.04: `gcc g++ clang lld llvm libyuv-dev libjpeg-turbo8-dev opencl-c-headers`

A graphical desktop session with X11 support is required (Wayland with XWayland,
or Xorg). The optional isolated display also needs
[xwayland-satellite](https://github.com/Supreeeme/xwayland-satellite) and
XWayland 23.1 or newer. Ubuntu does not package xwayland-satellite (checked
18 October 2026), so use the default desktop display there. `clinfo` and
`vulkan-tools` help diagnose GPU problems. On Arch, avoid `pacman -Sy` followed
by selective installs. Apart from the menu entry, these scripts install no
system packages, drivers, udev rules or firewall rules.

## Obtain external inputs

1. Obtain **CrealityScan_win_4.3.5.exe** (or 4.3.3, 4.3.2) from Creality; the expected
   SHA-256 of each supported release is in the lockfile. Keep the installer outside the repo. It contains the required x64
   app/SDK; no Windows display driver is installed by this integration.
2. The standalone **Kron4ek Proton Experimental 11.0 amd64** Wine distribution and
   the official **DXVK 3.1.1** release. `python3 scripts/creality.py fetch`
   downloads both (pinned URLs and SHA-256 in the lockfile) and prints their
   paths for `configure`. Kron4ek rebuilds `proton-exp-11.0` in place from time
   to time, so the tested build is downloaded from this repository's
   `wine-runner-v1` release, an unmodified copy of Kron4ek's archive. `runner` is the directory containing `bin/wine`,
   `include/wine` and `lib/wine`; `dxvk_dir` is the release's `x64` folder.
   Every launch verifies the complete runner file/link inventory against
   `runner_tree_sha256`; extra files or modified runner libraries are refused.
   Other DXVK releases are not silently substituted.

The supplied Wine, Wine headers, DXVK, system libraries and Creality application
retain their own licenses. No external binary is committed here.

## Configure (fish and Bash compatible)

From the repository directory, substitute real absolute paths:

```sh
python3 scripts/creality.py configure --runner '/absolute/path/to/wine-proton-exp-11.0-amd64' --installer '/absolute/path/to/CrealityScan_win_4.3.5.exe' --dxvk-dir '/absolute/path/to/dxvk/x86_64-windows' --data-dir '/absolute/path/to/NEW-crealityscan-data'
```

This exclusively creates ignored `config.local.json`; it refuses overwrite.
Edit that JSON before continuing. Paths with spaces are supported. `data_dir`
must be new/empty and must not point to an existing working prefix or project.
The setup creates `prefix/`, logs and an ownership marker beneath it. A separate
host-only installation baseline and session lock are stored in
`~/.local/share/crealityscan-linux/trust/`, so re-cloning or moving this checkout
keeps them. That store is not exposed to Wine. Installs made before it existed
use the checkout's ignored `.local-trust/`, which is still read.
A baseline from an older writable `installation.json` is not accepted; choose a
new data directory and install afresh. Existing prefixes are preserved.

`display` chooses where the app's windows appear; both give normal desktop windows:

- `"desktop"` (default): your desktop's own X server. Works on KDE, GNOME and
  Xorg without extra packages.
- `"isolated"`: a private XWayland server per run via `xwayland-satellite`,
  keeping the app away from your other X11 apps. Needs a Wayland session.

`exports_dir` is the one ordinary folder the app may write: its exports and its
projects (in `Projects`). `configure` sets it to
`CrealityScan` inside your Documents folder; `null` means the same default. It
must be a dedicated folder, not your home directory or a folder containing the
source, runner or data directory. SECURITY.md describes both settings' boundaries.

`gpu_name` is a substring of the intended OpenCL device name/AMD board name and
OpenGL renderer, for example `RX 6800 XT` on the tested hardware. Set only needed
entries in `environment` using values measured on your machine:

- `OCL_ICD_VENDORS`: an existing host ICD file/directory, if selecting one ICD.
- `ROCR_VISIBLE_DEVICES`: your selected ROCm device UUID, if multiple GPUs exist.
- `DRI_PRIME`: your Mesa PCI/device selector, if needed.
- `DXVK_FILTER_DEVICE_NAME`: your intended Vulkan device name substring.
- `RUSTICL_ENABLE`: `radeonsi` only if deliberately testing Rusticl.
- `__NV_PRIME_RENDER_OFFLOAD` (`1`) and `__GLX_VENDOR_LIBRARY_NAME` (`nvidia`):
  render on the NVIDIA GPU of a laptop that also has Intel or AMD graphics.
  Both are set at every launch when that combination is detected and the desktop
  accepts them (it may not in a laptop's NVIDIA-only mode). Set
  `__NV_PRIME_RENDER_OFFLOAD` to `0` here to turn that off.
- `HSA_ENABLE_SDMA`: AMD's DMA copy engines. Defaults to 1 for RX 9000 cards, where
  laser scanning is much slower without them, and to 0 for others, because the RX
  6800 XT hit a memory fault with them. Try 0 if scanning crashes the graphics driver. This affects this app process, not the desktop.

No GPU UUID, PCI address, scanner serial or Wi-Fi adapter identity is supplied by
our public example. Blank environment retains driver defaults. The RX 6800 XT
allocation fix remains explicitly GPU guarded; configurability does not prove
other GPUs/ICDs work. `blue_laser_fix` and `device_memory_fix` are opt-in booleans
in the local config, enabled by the tested recipe. Their prefix guard is provided
by the launcher; no source recompilation is needed for a different checkout path.

`opencl_vendor_fix` (optional, default `false`) is for AMD GPUs that use Mesa's
Rusticl OpenCL driver instead of ROCm, such as integrated Radeon graphics. The
scan SDK only accepts OpenCL platforms from known GPU vendors and Rusticl reports
`Mesa/X.org`, so without it the SDK finds no GPU and scan preview fails with
`OB_SCAN_ERROR_GRAPHICS_PROBLEM` (`dgg_init_gpu: -32` and `find 0 gpu devices` in
the app's scan log). It changes only that platform's vendor string. Rusticl also
needs `"RUSTICL_ENABLE": "radeonsi"` and, to hide Mesa's older Clover driver,
`"OCL_ICD_VENDORS": "/etc/OpenCL/vendors/rusticl.icd"` in `environment`: the
sandbox does not inherit `/etc/environment`. The helper, `opencl-vendor.so`, needs
`helpers-v4` or newer. For an install made with older helpers, run `setup` again: it
updates them and reinstalls the app, keeping your scans, project list and settings.

## Build and install

```sh
python3 scripts/creality.py doctor
python3 scripts/creality.py build
python3 -m unittest discover -s tests -v
python3 scripts/creality.py install
```

Doctor verifies pinned inputs and commands. Build compiles only our source;
missing development libraries cause a compiler error without package changes.
Install runs the user-supplied installer silently in a new 64-bit prefix inside
Bubblewrap. Only the new data directory is writable; host network, scanner and
GPU devices are hidden during installation. The desktop display is available.
Wine's optional Mono/HTML bootstrap downloads are disabled for installation;
the tested Unity IL2CPP app does not require Wine Mono for this workflow.

After checking the original SDK hash, install preserves it as
`OrbbecSDK-stock.dll`, deploys the forwarding shim/Media Foundation bridge,
copies the runner's original `mf.dll` as `mfstock.dll`, and adds the matching
DXVK files locally. It also installs our diagnostic executables in this prefix.
The original runner and other prefixes are never edited.

Rerunning install on a completed installation only checks integrity. A failed or
interrupted install is preserved and refused on retry: inspect its logs and use
a **different new data_dir**. Never restore an old prefix over later projects.
Building changed code after installation also requires a new data directory for
validation; nothing overwrites an existing user's application.
`setup` handles this for you when a newer helper release is pinned: it fetches
it, moves the earlier install aside to `data.previous-…` (nothing is deleted;
remove it once the new install works), installs afresh and copies over the app's
project list and settings.

## Update to a newer CrealityScan

```sh
python3 scripts/creality.py update
```

Moves an existing setup to the newest supported installer in Downloads (or
`--installer PATH`). The app must be closed. In order, it:

1. installs the new version into a new folder beside the current `data_dir`
   (`data-<version>`) and runs the diagnostics there;
2. copies `Projects` to `<exports folder>-projects-before-<version>`. Both
   versions share the real `Projects` folder, and a newer app may convert
   projects, so this copy is the way back. It needs that much free space;
   `--no-backup` skips it;
3. copies the app's own data (project list, settings, gallery) from the old
   install. Logs, crash reports and Unity's window settings are not copied;
4. points `data_dir` and `installer` in the config at the new install.

A failure before step 4 leaves the config, and so the menu entry, on the current
install; fix the cause and run it again. The old install is never changed or
removed. To go back, set `data_dir` in the config to its path. Models you saved
inside the old install rather than in Documents are listed at the end; copy them
out before deleting it.

## Validate without a scanner

```sh
python3 scripts/creality.py diagnose
python3 scripts/creality.py smoke
```

Diagnose checks a compiled 256-element Windows OpenCL kernel result on the named
GPU, an OpenGL rendered pixel, and a synthetic Media Foundation source. Synthetic
identity is clearly labelled and is not scanner detection. Smoke starts the
installed app for 35 seconds, checks the Unity log for Direct3D/HomeState, then
terminates only this sandbox's Wine session. A successful smoke test establishes
startup, not responsiveness or scanning. These commands expose no scanner and
have no network access. Their temporary windows may appear on your desktop. When a
check fails, diagnose and setup print the reason it gave.
Unity pauses startup while its window is in the background, so smoke can report
NOT CONFIRMED if the window opens without focus; click the window and rerun.

## Launch and normal use

```sh
python3 scripts/creality.py launch --mode usb
python3 scripts/creality.py launch --mode wifi
```

Use one command at a time. USB mode discovers the actual scanner endpoints and
serial, verifies access/ownership, and starts private helper processes. Besides
the Pika, the Creality Sermoon S1, CR-Scan Otter, CR-Scan Raptor and CR-Scan Ferret SE have experimental support that is off by default
(`experimental_scanners` in the config); see [USB.md](USB.md). Its
network namespace is isolated, so it cannot silently fall back to Wi-Fi.
With no usable scanner connected, USB mode opens the app without one and says so (a
desktop notification when started from the menu). The scanner is only looked for
at launch: to scan, close the app, connect the scanner and launch again. A supported
scanner that is connected but cannot be used (missing permissions, busy, or two of them) still
stops the launch with the reason.
See [USB.md](USB.md) for permissions and cross-checkout locking.
Wi-Fi mode shares the host network and exposes no scanner USB nodes. Connect
your scanner network through your normal desktop network tools first; no adapter,
SSID, routing or firewall changes are automated. SDK-provided network discovery
is used; we do not provide a native Wi-Fi protocol implementation.

**Saving exports:** in the app's save dialog, choose **Documents**. That folder
is your exports folder on Linux (`Documents/CrealityScan` by default), and files
appear there immediately. The dialog may first open in the app's install folder
(`C:\Program Files\CrealityScan`); files saved there stay inside the prefix.
To import a model, copy it into the exports folder first. The folder window the
app opens after export is a normal desktop window you can close.

**Projects** are stored in `Projects` inside the same folder, although the app
still shows its usual project paths. On the first launch with this version, the
launcher moves projects already in the prefix there (an instant rename on the
same disk; nothing is copied or deleted) and prints what it moved. Back up that
folder like any other documents. Close the app before moving or renaming
projects there.

Logs and app settings remain under data_dir. Some application logs can contain
scanner network credentials or personal paths; do not publish them unreviewed.
`python3 scripts/creality.py logs` saves the newest USB session's logs (launcher
and app) to one zip file in your home folder, with scanner serial numbers, Wi-Fi
names and passwords, and your home folder path replaced; check it before sharing.
It also includes the logs of the installer or a setup check if its last run failed.
Close the app normally before unplugging or switching launchers. Reliability
limits and hardware acceptance still needed are in LIMITATIONS.md.

To undo, close the app and archive/remove only this newly owned data directory
and source/build folder as desired. Projects and exports are in the exports
folder, outside data_dir, which these scripts never remove. There are
no installed services, changed graphics drivers or shared Proton files to undo.

Inside the sandbox only the required scripts, USB source and build folders are
mounted read-only at
`/run/creality-source`. This avoids Linux's whitespace splitting of LD_PRELOAD
when the checkout path contains spaces. Before running Wine, the wrapper verifies
that each requested x64 helper is already loaded; missing helpers fail the run
instead of silently removing the fixes. This mount alias exists only inside the
private namespace and creates no host `/run` directory.


## Hardened runtime checks

See [SECURITY.md](../SECURITY.md) for the exact mount allowlist and residual risks.
The launcher no longer exposes host home directories. HOME belongs to the new
prefix. The exports folder is the only other writable location.
A nonstandard GPU ICD outside `/etc/OpenCL`, `/usr` or `/opt/rocm` needs a reviewed
mount change; do not restore a whole-host mount to make it visible.

Launches need a local desktop display (`DISPLAY=:N`); the isolated display also
needs `xwayland-satellite` on PATH and a Wayland session. A missing display fails
instead of falling back to the other mode. Wi-Fi retains host networking and has a
weaker boundary than USB. It is refused unless the local config explicitly sets
`"allow_host_network": true` after reviewing SECURITY.md. The default is false.
No network/desktop service settings are changed.

Removal: remove only the newly created data directory and its
`<data-directory-hash>.json` baseline in `~/.local/share/crealityscan-linux/trust/`
(or the checkout's `.local-trust/` for older installs). A prefix without its
baseline is never adopted: `install` refuses it and `setup` moves it aside.

## Adding a new CrealityScan version

Setup accepts only installers listed under `crealityscan` in
`config/versions.lock.json`. Each entry pairs an installer's SHA-256 with the
SHA-256 of the `OrbbecSDK.dll` it installs, and install refuses an SDK that does
not match its installer. The first entry is preferred when several supported
installers are in Downloads. To check a new release before listing it:

1. Install it into a throwaway `data_dir` using the project's sandbox, and record
   the installer and `CrealityScan_Data/Plugins/x86_64/OrbbecSDK.dll` hashes.
2. Compare the new SDK's export names with `src/usb-bridge/sdk-proxy.def`. The
   forwarder resolves by name, so added exports are harmless unless the app
   imports them. A removed or renamed export needs a regenerated `.def` and a
   new helpers release.
3. Check that the SDK still imports every function the bridge hooks (the
   `hooks` table in `src/usb-bridge/device-tree.inc`).
4. Run `install`, `diagnose` and `smoke` on the throwaway config. On a scan with
   the blue-laser fix enabled, the session's `wine.log` shows
   `Blue-laser compatibility: exact program fingerprint matched` only if the
   OpenCL kernel is unchanged; otherwise the fix stays inactive.
