"""Package only the tested runtime. Run from build.ps1 -Public."""
from pathlib import Path
import shutil
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
DIST = ROOT / 'dist_public'
BUILD = ROOT / 'build'
MODELS = {'det/det.onnx', 'rec/rec.onnx'}
EXCLUDED = {'simulate', 'evaluate_ocr', 'evaluate_scenarios', 'audit_hands',
            'rapidocr_onnxruntime', 'test_scenarios', 'test_recog'}


def validate(files, modules):
    models = {p for p in files if p.lower().endswith('.onnx')}
    expected = {'SilverPalace/_internal/onnxocr/models/ppocrv6/small/' + p for p in MODELS}
    if models != expected:
        raise ValueError(f'Unexpected OCR models: {models ^ expected}')
    if not any(p.endswith('/ppocrv6_dict.txt') for p in files):
        raise ValueError('Missing PP-OCRv6 dictionary')
    unwanted = [p for p in files if 'opencv_videoio_ffmpeg' in p.lower()
                or 'rapidocr_onnxruntime' in p or '/tests_data/' in p or p.endswith('.log')]
    bad_modules = EXCLUDED.intersection(n.partition('.')[0] for n in modules)
    if unwanted or bad_modules:
        raise ValueError(f'Unexpected release contents: {unwanted} {bad_modules}')


def package(version):
    from PyInstaller.archive.readers import ZlibArchiveReader
    modules = ZlibArchiveReader(str(BUILD / 'SilverPalace' / 'PYZ-00.pyz')).toc
    paths = sorted(f for f in (DIST / 'SilverPalace').rglob('*')
                   if f.is_file() and 'cache' not in f.relative_to(DIST).parts)
    names = [p.relative_to(DIST).as_posix() for p in paths]
    validate(names, modules)
    archive = DIST / f'SilverPalace-v{version}-win64.zip'
    exe = DIST / f'SilverPalace-v{version}.exe'
    with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=9) as z:
        for path, name in zip(paths, names):
            z.write(path, name)
    with exe.open('wb') as out:
        for path in (BUILD / 'launch' / 'SilverPalace.exe', archive):
            with path.open('rb') as src:
                shutil.copyfileobj(src, out)
    for item in (archive, exe):
        with ZipFile(item) as z:
            if z.namelist() != names or z.testzip() is not None:
                raise ValueError(f'Archive integrity failure: {item}')
        print(f'{item.name}: {item.stat().st_size / 1_000_000:.2f} MB')


if __name__ == '__main__':
    package(sys.argv[1])
