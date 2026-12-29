$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$version = python -c "from version import VERSION; from release import check_version; check_version(VERSION); print(VERSION)"
if($LASTEXITCODE){throw 'Invalid version'}
$out=Join-Path (Split-Path $PSScriptRoot) 'FreezeScope-build'
$python=Join-Path $out 'venv\Scripts\python.exe'
if(!(Test-Path $python)){python -m venv "$out\venv"}
& $python -m pip install --disable-pip-version-check pyinstaller==6.22.3
if($LASTEXITCODE){throw 'pip failed'}
& $python -m PyInstaller --noconfirm --clean --onedir --windowed --name FreezeScope --icon "$PSScriptRoot\scope.ico" --add-data "$PSScriptRoot\scope.ico:." --distpath "$out\dist" --workpath "$out\work" --specpath "$out" --exclude-module PIL --noupx app.py
if($LASTEXITCODE){throw 'Build failed'}
$dir=Join-Path $out 'dist\FreezeScope'
Copy-Item README.md,README.ru.md,LICENSE,CHANGELOG.md,PLATFORMS.md -Destination $dir
Copy-Item images -Destination $dir -Recurse
$base=& $python -c 'import sys; print(sys.base_prefix)'
Copy-Item "$base\LICENSE.txt" "$dir\PYTHON-LICENSE.txt"

Copy-Item "$base\tcl\tk8.6\license.terms" "$dir\TK-LICENSE.txt"
Compress-Archive -Path $dir -DestinationPath "$out\FreezeScope-$version-win-x64.zip" -Force
