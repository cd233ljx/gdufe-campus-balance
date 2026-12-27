"""Include dependency notices with the local Windows portable build."""
from importlib.metadata import distribution
import json
from pathlib import Path
import shutil
import subprocess
import sys

root=Path(sys.argv[1])/"THIRD-PARTY-LICENSES"
root.mkdir(exist_ok=True)
rows=[]
def copy(source, folder):
    folder.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(source,folder/source.name)

for package in ("aiohttp aiohappyeyeballs aiosignal attrs frozenlist greenlet idna multidict "
                "playwright propcache pyee typing-extensions yarl pyinstaller").split():
    d=distribution(package)
    rows.append(f"{package} {d.version}")
    for file in d.files or ():
        p=Path(d.locate_file(file))
        if p.is_file() and p.name.lower().startswith(("license","copying","notice")):
            copy(p,root/"python"/package/p.parent.name)
copy(Path(sys.base_prefix)/"LICENSE.txt",root/"python")
host=subprocess.check_output(["rustc","-vV"],text=True).split("host: ")[1].splitlines()[0]
tree=json.loads(subprocess.check_output(["cargo","metadata","--offline","--format-version","1",
               "--manifest-path","src-tauri/Cargo.toml","--filter-platform",host]))
for p in tree["packages"]:
    path=Path(p["manifest_path"]).parent
    name=p["name"]+"-"+p["version"]
    rows.append(name+" "+str(p.get("license") or ""))
    for f in path.iterdir():
        if f.is_file() and f.name.lower().startswith(("license","copying","notice")):
            copy(f,root/"rust"/name)
# Traverse the installed runtime graph. Layout under pnpm is resolved relative
# to each package, including nested dependencies and scoped package names.
seen = set()
todo = [Path("node_modules") / name for name in json.loads(Path("package.json").read_text(encoding="utf-8"))["dependencies"]]
while todo:
    mod = todo.pop().resolve()
    if mod in seen:
        continue
    seen.add(mod)
    pkg = json.loads((mod / "package.json").read_text(encoding="utf-8"))
    name, version = pkg["name"], pkg["version"]
    rows.append(f"{name} {version}")
    for f in mod.iterdir():
        if f.is_file() and f.name.lower().startswith(("license", "notice", "copying")):
            copy(f, root / "frontend" / (name.replace("/", "-") + "-" + version))
    for dep in pkg.get("dependencies", {}):
        for parent in (mod, *mod.parents):
            child = parent / "node_modules" / dep
            if (child / "package.json").is_file():
                todo.append(child)
                break
        else:
            raise RuntimeError(f"Missing frontend dependency {dep} for {name}")
(root/"INDEX.txt").write_text("\n".join(sorted(set(rows))),encoding="utf-8")
