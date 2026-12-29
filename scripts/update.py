"""Move an existing setup to a newer pinned CrealityScan without touching the old one.
The new version is installed beside the old install; projects are backed up; the app's
project list, settings and gallery are copied; only then does the config switch over."""
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from common import LOCK, digest
import stateio

APP = 'drive_c/Program Files/CrealityScan'
# The app's own data in each Wine profile. Projects is a link into the exports folder
# (exports.FOLDERS), which both installs share, so it is never copied here.
APP_DATA = ('AppData/Local/Creality/CrealityScan', 'AppData/LocalLow/Creality/CrealityScan')
NOT_CARRIED = {'Logs', 'Diagnostics', 'Backtrace'}
PROJECT_LIST = APP_DATA[0] + '/projects.dat'
MODEL_FILES = {'.stl', '.obj', '.ply', '.3mf', '.obp', '.asc', '.xyz', '.pcd', '.step', '.stp', '.glb', '.fbx'}


def installed_release(c):
    """The pinned release in this data_dir, identified by its original SDK, or None."""
    sdk = c['prefix']/APP/'CrealityScan_Data/Plugins/x86_64/OrbbecSDK-stock.dll'
    if not sdk.is_file():
        return None
    found = digest(sdk)
    return next((r for r in LOCK['crealityscan'] if r['sdk_sha256'] == found), None)


def newer(new, old):
    """The lock lists releases newest first. An install it does not list counts as older."""
    order = LOCK['crealityscan']
    return old is None or order.index(new) < order.index(old)


def staged_config(path, c, installer, version):
    """Write a config for the new install next to the current one, which stays in use until commit()."""
    base = re.sub(r'-\d+(\.\d+)+$', '', c['data_dir'].name)
    raw = json.loads(Path(path).read_text())
    raw.update(installer=str(installer), data_dir=str(c['data_dir'].with_name(f'{base}-{version}')))
    staged = Path(path).with_name('config.update.local.json')
    staged.write_text(json.dumps(raw, indent=2) + '\n')
    return staged


def commit(staged, path):
    os.replace(staged, path)


def profiles(prefix):
    users = Path(prefix)/'drive_c/users'
    return sorted(p.name for p in users.iterdir() if p.name != 'Public' and p.is_dir() and not p.is_symlink())


def in_use(prefix):
    """True once an install has a project list of its own, which an update must not overwrite."""
    users = Path(prefix)/'drive_c/users'
    return users.is_dir() and any((users/name/PROJECT_LIST).exists() for name in profiles(prefix))


def backup_projects(exports_dir, version):
    """Copy Projects beside the exports folder: both versions share it, and a newer app may
    convert projects. Returns the finished copy, or None if there are no projects."""
    source = Path(exports_dir)/'Projects'
    if not source.is_dir() or not any(source.iterdir()):
        return None
    target = Path(exports_dir).with_name(f'{Path(exports_dir).name}-projects-before-{version}')
    if target.exists():
        target = target.with_name(f'{target.name}-{datetime.datetime.now():%Y%m%d-%H%M%S}')
    size = int(subprocess.run(['du', '-sb', '--', str(source)], capture_output=True, text=True, check=True).stdout.split()[0])
    free = shutil.disk_usage(target.parent).free
    if size + 2**30 > free:
        raise RuntimeError(f'Backing up your projects needs {size/2**30:.1f} GB and {target.parent} has {free/2**30:.1f} GB free. '
                           'Free some space, or back up the Projects folder yourself and rerun with --no-backup')
    print(f'Backing up your projects ({size/2**30:.1f} GB) to {target}', flush=True)
    partial = target.with_name(target.name + '.partial')
    if partial.exists():
        shutil.rmtree(partial)  # only ever left by an interrupted run of this function
    subprocess.run(['cp', '-a', '--reflink=auto', '--', str(source), str(partial)], check=True)
    os.rename(partial, target)
    return target


def carry_over(old_prefix, new_prefix):
    """Copy the app's data (project list, settings, gallery) from the old install. Links are
    not followed, and nothing in the old install changes. Returns the number of files copied."""
    count = 0
    for name in profiles(old_prefix):
        for folder in APP_DATA:
            source = Path(old_prefix)/'drive_c/users'/name/folder
            target = Path(new_prefix)/'drive_c/users'/name/folder
            for parent, dirs, files in os.walk(source, followlinks=False):
                here = Path(parent)
                dirs[:] = [d for d in dirs if d not in NOT_CARRIED and not (here/d).is_symlink()]
                for file in files:
                    if (here/file).is_symlink():
                        continue
                    destination = target/(here/file).relative_to(source)
                    stateio.ensure_directory(destination.parent)
                    stateio.copy_file(here/file, destination, replace=True)
                    count += 1
    return count


def stray_models(old_prefix, new_prefix):
    """Models the user saved inside the old install (its save dialog can open there)."""
    root = Path(old_prefix)/'drive_c'
    carried = [root/'users'/name/folder for name in profiles(old_prefix) for folder in APP_DATA]
    found = []
    for parent, dirs, files in os.walk(root, followlinks=False):
        here = Path(parent)
        if here == root:
            dirs[:] = [d for d in dirs if d != 'windows']
        if any(here == c or c in here.parents for c in carried):
            continue
        found += [here/f for f in files if Path(f).suffix.lower() in MODEL_FILES
                  and not (Path(new_prefix)/'drive_c'/(here/f).relative_to(root)).exists()]
    return sorted(found)
