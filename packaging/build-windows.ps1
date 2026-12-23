# Builds dist\rfsound (rfsound.exe for the command line, rfsoundw.exe without a window) and the installer.
# Needs Python with pyinstaller, and Inno Setup 6
$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\.."
$version = (Select-String -Path rfsound\__init__.py -Pattern '__version__ = "(.*)"').Matches[0].Groups[1].Value
$opts = "--noconfirm", "--clean", "--paths", ".", "--specpath", "build", "--hidden-import", "rfsound.audio_winmm", "--hidden-import", "rfsound.windows"
python -m PyInstaller @opts --console --name rfsound packaging\rfsound_main.py
if ($LASTEXITCODE) { exit 1 }
python -m PyInstaller @opts --windowed --name rfsoundw packaging\rfsound_main.py
if ($LASTEXITCODE) { exit 1 }
Copy-Item dist\rfsoundw\rfsoundw.exe dist\rfsound\
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found" }
& $iscc "/DVersion=$version" packaging\rfsound.iss
if ($LASTEXITCODE) { exit 1 }
