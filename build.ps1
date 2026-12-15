# Builds dist\SilverPalace\SilverPalace.exe (one folder; zip it for a release).
# Needs: pip install pyinstaller rapidocr_onnxruntime opencv-python numpy pillow mss
$d = $PSScriptRoot
$icon = if (Test-Path "$d\icon.ico") { '--icon', "$d\icon.ico", '--add-data', "$d\icon.ico;." } else { @() }  # icon.ico is local, not committed
$hidden = 'coffee','campaign','clicker','pilot','auto','market','strategy','advise','game','look','capture','recog','act','score' | % { '--hidden-import'; $_ }
$ex = 'torch','torchvision','torchaudio','tensorflow','tensorboard','matplotlib','pandas','scipy','IPython','jupyter','notebook',
      'sympy','sklearn','transformers','paddle','numba','llvmlite','pyarrow','PyQt5','PyQt6','PySide6','pytest','setuptools' | % { '--exclude-module'; $_ }
python -m PyInstaller --noconfirm --windowed --name SilverPalace --distpath "$d\dist" --workpath "$d\build" --specpath "$d\build" `
  --paths $d --paths "$d\coffee" @hidden @ex --collect-all rapidocr_onnxruntime `
  --add-data "$d\templates;templates" --add-data "$d\cards.json;." --add-data "$d\ocr.ps1;." --add-data "$d\ocr_server.ps1;." `
  --add-data "$d\coffee\ui.npz;." @icon "$d\app.pyw"
