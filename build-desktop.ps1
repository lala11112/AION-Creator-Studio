$ErrorActionPreference = 'Stop'
$aionAppRoot = $PSScriptRoot
Push-Location (Join-Path $aionAppRoot 'web')
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Interface build failed.' }
} finally { Pop-Location }
Push-Location $aionAppRoot
try {
    # pygame: the game runner imports it by name at run time, which PyInstaller cannot see. hash_seed=0: PyInstaller ignores PYTHONHASHSEED, and a fixed seed is what gives the same video for the same game and scene; seed 0 for the whole packaged engine (server too) is deliberate.
    & '.\.venv\Scripts\python.exe' -m PyInstaller --noconfirm --onedir --console --name AionBackend --add-data 'web/dist;web/dist' --add-data 'assets/fonts;assets/fonts' --add-data 'assets/sfx;assets/sfx' --add-data 'studio/recipe_library.json;studio' --hidden-import pygame --hidden-import studio.pygame_runner --hidden-import studio.pygame_safety --hidden-import math --hidden-import random --hidden-import collections --hidden-import itertools --hidden-import functools --hidden-import heapq --hidden-import bisect --hidden-import colorsys --python-option hash_seed=0 launch.py
    if ($LASTEXITCODE -ne 0) { throw 'Backend build failed.' }
} finally { Pop-Location }
Push-Location (Join-Path $aionAppRoot 'desktop')
try {
    npm run package
    if ($LASTEXITCODE -ne 0) { throw 'Desktop packaging failed.' }
} finally { Pop-Location }
