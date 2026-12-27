"""Silent check of the release folder and a freshly extracted ZIP."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import tomllib
import zipfile

def verify(folder):
    for name in ("gdufe-campus-balance.exe","campus-service/campus-service.exe",
                 "campus-service/_internal/playwright/driver/node.exe",
                 "THIRD-PARTY-LICENSES/INDEX.txt","LICENSE","README.md"):
        if not (folder/name).is_file():
            raise RuntimeError(f"Missing {name}")
    subprocess.run([str(folder/"gdufe-campus-balance.exe"),"--self-check"], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW, cwd=folder, timeout=35)

source=Path(sys.argv[1]).resolve()
root = Path(__file__).resolve().parents[2]
desktop = root / 'desktop-tauri'
versions = {
    tomllib.loads((root / 'pyproject.toml').read_text('utf-8'))['project']['version'],
    tomllib.loads((desktop / 'src-tauri/Cargo.toml').read_text('utf-8'))['package']['version'],
    json.loads((desktop / 'src-tauri/tauri.conf.json').read_text('utf-8'))['version'],
    json.loads((desktop / 'package.json').read_text('utf-8'))['version'],
}
if len(versions) != 1:
    raise SystemExit('Inconsistent desktop versions')
def git(*args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()

info = dict(version=versions.pop(), commit=git('rev-parse', 'HEAD'),
            dirty=bool(git('status', '--porcelain')), platform='windows-x64', desktop='tauri')
(source / 'build-info.json').write_text(json.dumps(info, indent=2), encoding='utf-8')
verify(source)
if '--stage' in sys.argv:
    sys.exit(0)
archive=source.parent/(source.name+".zip")
with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
    for file in sorted(source.rglob("*")):
        if file.is_file():
            z.write(file, file.relative_to(source.parent))
with tempfile.TemporaryDirectory() as td, zipfile.ZipFile(archive) as z:
    z.extractall(td)
    verify(Path(td)/source.name)
    print("Verified", len(z.namelist()),"files,",archive.stat().st_size,"bytes")
