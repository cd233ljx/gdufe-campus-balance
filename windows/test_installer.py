"""Exercise real install/upgrade/uninstall with a separately named QA product.

Run build_installer.py --test-product first. All data is synthetic. The real
application's registry entries, shortcuts, installation and data are untouched.
"""
import configparser
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import winreg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cardsclaim.desktop.store import DesktopStore

NAME = 'GDUFE Campus Balance InstallerTest'
KEY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\GDUFE.CampusBalance.InstallerTest_is1'
RUN = r'Software\Microsoft\Windows\CurrentVersion\Run'


def reg_value(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except FileNotFoundError:
        return None


def known_folder(csidl):
    buffer = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buffer):
        raise OSError('Cannot locate Windows folder')
    return Path(buffer.value)


def main():
    import tomllib
    version = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    package = ROOT / f'build/installer-test/gdufe-campus-balance-v{version}-windows-x64-setup.exe'
    receipt = json.loads(package.with_suffix('.build.json').read_text())
    assert receipt['test_product'] and receipt['sha256'] == hashlib.sha256(package.read_bytes()).hexdigest()
    base = ROOT / 'build/installer-qa'
    base.mkdir(exist_ok=True)
    app = base / '中文 安装目录'
    desktop = known_folder(0x10) / f'{NAME}.lnk'
    menu = known_folder(0x02) / f'{NAME}.lnk'
    data = known_folder(0x1c) / NAME / 'data'
    assert not reg_value(KEY, 'InstallLocation'), 'Uninstall previous QA product before rerunning.'
    assert not desktop.exists() and not menu.exists(), 'QA shortcuts already exist.'
    assert not data.exists(), 'QA data already exists; preserve and inspect it before rerunning.'
    reports = []

    def run(exe, *args, expected=0):
        result = subprocess.run([str(exe), *args], timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
        assert result.returncode == expected, (exe.name, result.returncode)

    def install(*args):
        run(package, '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-',
            f'/DIR={app}', f'/LOG={base / (str(len(reports)) + "-install.log")}', *args)

    def uninstall(*args):
        uninstaller = Path(reg_value(KEY, 'UninstallString').strip('"'))
        assert uninstaller.parent == app
        run(uninstaller, '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', f'/LOG={base / "uninstall.log"}', *args)
        deadline = time.monotonic() + 20
        while uninstaller.exists() and time.monotonic() < deadline:
            time.sleep(.2)

    saved_tasks = base / 'default-tasks.inf'
    install(f'/SAVEINF={saved_tasks}')
    saved = configparser.ConfigParser()
    saved.read(saved_tasks, encoding='latin-1')
    assert set(saved['Setup']['Tasks'].split(',')) == {'desktopicon', 'startup'}
    exe = app / 'gdufe-campus-balance.exe'
    assert exe.exists() and desktop.exists() and menu.exists()
    assert reg_value(KEY, 'DisplayVersion') == version
    assert reg_value(RUN, NAME) == f'"{exe}" --startup'
    parser = configparser.ConfigParser()
    parser.read(app / 'installation.ini', encoding='utf-16')
    assert Path(parser['install']['DataDir']) == data
    assert set(parser['install']) == {'datadir', 'mutexname'}
    reports.append('fresh silent install: Chinese path, both default tasks, HKCU uninstall, marker')

    # Exercise the installed host in --self-check mode, then its actual stdio
    # service with the isolated installer marker. Neither starts a tray or GUI.
    env = os.environ.copy()
    env.pop('CARDSCLAIM_DATA_DIR', None)
    run(exe, '--self-check')
    installed = DesktopStore(data)
    installed.write('preferences', {'guide_seen': True, 'synthetic_test': True})
    installed.write('email', {'enabled': False, 'code': 'synthetic-code'})
    installed.write('history-2026-09-22', [])
    (data / 'network.json').write_text(json.dumps(dict(
        student_id='test', password='synthetic', auto_login=False, check_interval=47)), 'utf-8')
    service = app / 'campus-service/campus-service.exe'
    with subprocess.Popen([str(service), '--desktop', str(os.getpid())], cwd=base, env=env,
                          creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, encoding='utf-8') as process:
        try:
            process.stdin.write('{"op":"snapshot"}\n')
            process.stdin.flush()
            reply = json.loads(process.stdout.readline())
            assert reply['ok'] and reply['data']['network']['interval'] == 47
            assert installed.read('campus-network')['password'] == 'synthetic'
            assert not (data / 'network.json').exists()
            run(package, '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', f'/DIR={app}', expected=1)
            assert process.poll() is None
            reports.append('installed service: existing data, encrypted migration, upgrade blocked while running')
        finally:
            process.stdin.close()
            process.wait(timeout=20)
    preserved = {p.name: p.read_bytes() for p in data.iterdir() if p.is_file()}
    install('/TASKS=')
    assert not desktop.exists() and menu.exists() and reg_value(RUN, NAME) is None
    for name, value in preserved.items():
        assert (data / name).read_bytes() == value
    reports.append('upgrade: unchecked options remove desktop/autostart, encrypted data preserved')
    uninstall()
    deadline = time.monotonic() + 20
    while exe.exists() and time.monotonic() < deadline:
        time.sleep(.2)
    assert not exe.exists() and not desktop.exists() and not menu.exists()
    assert reg_value(KEY, 'DisplayVersion') is None and reg_value(RUN, NAME) is None
    for name, value in preserved.items():
        assert (data / name).read_bytes() == value
    reports.append('uninstall: program/shortcuts/registry removed, data retained by default')

    install()
    for name, value in preserved.items():
        assert (data / name).read_bytes() == value
    reports.append('reinstall: retained data survives')
    # This switch exists only in the isolated QA build; production silent
    # uninstall always preserves data. Exercise the real deletion callback.
    assert data == known_folder(0x1c) / NAME / 'data' and NAME.endswith('InstallerTest')
    uninstall('/TESTPURGEDATA=1')
    # Inno removes the uninstaller before the post-uninstall data cleanup finishes.
    deadline = time.monotonic() + 20
    while data.exists() and time.monotonic() < deadline:
        time.sleep(.2)
    assert not data.exists()
    reports.append('uninstall clear-data choice: synthetic user data removed')
    (base / 'report.json').write_text(json.dumps({'ok': True, 'checks': reports}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(reports, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
