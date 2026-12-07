$ErrorActionPreference = 'Stop'
$aionAppRoot = $PSScriptRoot
Push-Location (Join-Path $aionAppRoot 'web')
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Interface build failed.' }
} finally { Pop-Location }
Push-Location $aionAppRoot
try {
    # The engine is this PC's official (signed) Python with the app's source beside it; tools/build_engine.py says why it
    # is not one frozen exe. The game runner gets its fixed hash seed from its environment (studio/pygame_game.py).
    & '.\.venv\Scripts\python.exe' -B tools\build_engine.py
    if ($LASTEXITCODE -ne 0) { throw 'Engine build failed.' }
} finally { Pop-Location }
Push-Location (Join-Path $aionAppRoot 'desktop')
try {
    npm run package
    if ($LASTEXITCODE -ne 0) { throw 'Desktop packaging failed.' }
} finally { Pop-Location }
