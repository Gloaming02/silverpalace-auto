# Starts the admin click helper (UAC prompt). Stop with: python act.py quit
$py = (Get-Command python).Source
$script = Join-Path $PSScriptRoot 'clicker.py'
Start-Process -FilePath $py -ArgumentList '-I', "`"$script`"" -Verb RunAs -WindowStyle Minimized
