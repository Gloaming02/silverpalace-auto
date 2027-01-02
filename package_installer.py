"""Package the portable install tree into the one-file installer (same scheme as package_release.py).

The launcher stub (setup_launcher.py, PyInstaller --onefile) is put in front of a zip of the install tree;
on first run the launcher lets the user pick an install folder, unpacks the zip there and starts the app.
Run from build_installer.ps1:
    python package_installer.py <version> <stage dir> <launcher.exe> <out dir> <payload.zip> [<repo>]
"""
from pathlib import Path
import shutil
import sys
from zipfile import ZIP_DEFLATED, ZipFile

EXE_NAME = 'SilverPalace 自动助手.exe'
ZIP_NAME = 'SilverPalace自动助手-后台子会话版-%s.zip'

REQUIRED = (
    'app/app.pyw', 'app/bg.py', 'app/campaign.py', 'app/session/01_enter.ps1', 'app/session/cleanup_uninstall.ps1',
    'host/SilverPalaceSessionHost.exe', 'python/pythonw.exe', 'python/python311.dll',
    'python/Lib/site-packages/cv2/cv2.pyd', 'python/Lib/site-packages/onnxruntime/capi/onnxruntime.dll',
    'python/Lib/site-packages/onnxocr/models/ppocrv6/small/det/det.onnx',
    'python/Lib/site-packages/onnxocr/models/ppocrv6/small/rec/rec.onnx',
    'README_后台子会话.md', '使用说明.txt', '创建桌面快捷方式.cmd', '清理后台和卸载.cmd',
)
FORBIDDEN_PREFIX = ('setup/', 'tests_data/', 'app/tests_data/', 'python/Lib/ensurepip/', 'python/Lib/idlelib/',
                    'python/Lib/lib2to3/', 'python/Lib/site-packages/pip/', '.git/', '.github/')
FORBIDDEN_TEXT = ('__pycache__', 'opencv_videoio_ffmpeg', 'cache/onnxruntime/')
REPO_SKIP = {'.git', 'build', 'dist', 'dist_public', 'tests_data'}
REPO_SKIP_PATHS = ('session/host/bin/', 'session/host/obj/', 'session/host/publish_sc/', 'session/host/cache/')


def validate(names):
    missing = [r for r in REQUIRED if r not in names]
    if missing:
        raise ValueError('Install tree is missing: %s' % missing)
    bad = [n for n in names if n.startswith(FORBIDDEN_PREFIX) or any(t in n for t in FORBIDDEN_TEXT)
           or n.lower().endswith(('.pyc', '.log', '.tmp'))]
    if bad:
        raise ValueError('Unexpected release contents: %s' % bad[:10])


def package(version, stage, launcher, outdir, payload, repo=None):
    stage, launcher, outdir, payload = map(Path, (stage, launcher, outdir, payload))
    outdir.mkdir(parents=True, exist_ok=True)
    paths = sorted(p for p in stage.rglob('*') if p.is_file())
    names = [p.relative_to(stage).as_posix() for p in paths]
    validate(names)
    payload.parent.mkdir(parents=True, exist_ok=True)

    with ZipFile(payload, 'w', ZIP_DEFLATED, compresslevel=6) as z:
        for path, name in zip(paths, names):
            z.write(path, name)

    exe = outdir / EXE_NAME
    with exe.open('wb') as out:
        for part in (launcher, payload):
            with part.open('rb') as src:
                shutil.copyfileobj(src, out)

    # The shareable zip keeps the layout described in 使用说明.txt:
    # SilverPalaceAuto\ (install tree) + silverpalace-auto\ (sources) + the three top-level files.
    archive = outdir / (ZIP_NAME % version)
    extra = []
    if repo is not None:
        repo = Path(repo)
        for p in sorted(repo.rglob('*')):
            if not p.is_file():
                continue
            rel = p.relative_to(repo)
            name = rel.as_posix()
            if rel.parts[0] in REPO_SKIP or '__pycache__' in rel.parts or name.startswith(REPO_SKIP_PATHS):
                continue
            extra.append(('silverpalace-auto/' + name, p))
    for doc in ('使用说明.txt', '创建桌面快捷方式.cmd', '清理后台和卸载.cmd'):
        extra.append((doc, stage / doc))
    with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=6) as z:
        for path, name in zip(paths, names):
            z.write(path, 'SilverPalaceAuto/' + name)
        for name, path in extra:
            z.write(path, name)

    expected_zip = ['SilverPalaceAuto/' + n for n in names] + [n for n, _ in extra]
    for item, expected in ((payload, names), (exe, names), (archive, expected_zip)):
        with ZipFile(item) as z:
            if z.namelist() != expected or z.testzip() is not None:
                raise ValueError('Archive integrity failure: %s' % item)
        print('%s: %.2f MB (%d files)' % (item.name, item.stat().st_size / 1_000_000, len(expected)))
    return exe, archive


if __name__ == '__main__':
    if len(sys.argv) not in (6, 7):
        raise SystemExit('usage: package_installer.py <version> <stage> <launcher.exe> <out dir> <payload.zip> [<repo>]')
    package(*sys.argv[1:])