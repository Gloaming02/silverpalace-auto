# Builds dist\SilverPalace\SilverPalace.exe (one folder; zip it for a release).
# Needs: pip install pyinstaller rapidocr_onnxruntime opencv-python numpy pillow mss
param([switch]$Public)
$d = $PSScriptRoot
# -Public: use the original icon_public.ico (for releases). Otherwise a local icon.ico wins if you made one.
$ico = if (-not $Public -and (Test-Path "$d\icon.ico")) { "$d\icon.ico" } else { "$d\icon_public.ico" }
$icon = '--icon', $ico, '--add-data', "$ico;."
$dist = if ($Public) { "$d\dist_public" } else { "$d\dist" }
$hidden = 'coffee','campaign','clicker','pilot','auto','market','strategy','advise','game','look','capture','recog','act','score' | % { '--hidden-import'; $_ }
$ex = 'torch','torchvision','torchaudio','tensorflow','tensorboard','matplotlib','pandas','scipy','IPython','jupyter','notebook',
      'sympy','sklearn','transformers','paddle','numba','llvmlite','pyarrow','PyQt5','PyQt6','PySide6','pytest','setuptools' | % { '--exclude-module'; $_ }
python -m PyInstaller --noconfirm --windowed --name SilverPalace --distpath $dist --workpath "$d\build" --specpath "$d\build" `
  --paths $d --paths "$d\coffee" @hidden @ex --collect-all rapidocr_onnxruntime `
  --add-data "$d\templates;templates" --add-data "$d\cards.json;." --add-data "$d\ocr.ps1;." --add-data "$d\ocr_server.ps1;." `
  --add-data "$d\coffee\ui.npz;." @icon "$d\app.pyw"
