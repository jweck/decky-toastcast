"""Build out/live-alerts.zip with one top-level folder, as Decky expects."""
import pathlib
import zipfile

root = pathlib.Path(__file__).resolve().parent.parent
files = [root / n for n in ("main.py", "plugin.json", "package.json", "LICENSE", "README.md", "dist/index.js")]
files += sorted((root / "py_modules").rglob("*.py"))
target = root / "out" / "live-alerts.zip"
target.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    for file in files:
        archive.write(file, pathlib.Path("live-alerts") / file.relative_to(root))
print(target)
