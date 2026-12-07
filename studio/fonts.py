"""Installed font families plus the app's licensed, bundled Pretendard."""
from functools import lru_cache
import os
from pathlib import Path
import re
import shutil
from PIL import ImageFont
from .store import Invalid

BUNDLED = Path(__file__).resolve().parents[1] / 'assets' / 'fonts'

@lru_cache(maxsize=1)
def _fonts():
    result = {}
    paths = list(BUNDLED.glob('*.ttf'))
    if os.name == 'nt':
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts') as key:
                    for index in range(winreg.QueryInfoKey(key)[1]):
                        _, filename, _ = winreg.EnumValue(key, index)
                        if not isinstance(filename, str):
                            continue
                        path = Path(filename)
                        if not path.is_absolute():
                            base = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'
                            if hive == winreg.HKEY_CURRENT_USER:
                                base = Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft/Windows/Fonts'
                            path = base / path
                        paths.append(path)
            except OSError:
                continue
    for path in paths:
        if path.suffix.lower() not in ('.ttf', '.otf', '.ttc') or not path.is_file():
            continue
        try:
            family, face = ImageFont.truetype(str(path), 16).getname()
            if not family or len(family) > 100 or any(c in family for c in ',\r\n'):
                continue
            if family not in result or face.lower() in ('regular', 'normal', 'book'):
                result[family] = path
        except (OSError, ValueError):
            continue
    # Keep the verified app copy even if a different system version exists.
    if (BUNDLED / 'Pretendard-Regular.ttf').is_file():
        result['Pretendard'] = BUNDLED / 'Pretendard-Regular.ttf'
    return result

def font_catalog():
    return [{'family': family, 'bundled': path.parent == BUNDLED}
            for family, path in sorted(_fonts().items(), key=lambda x: (x[0] != 'Pretendard', x[0].casefold()))]

def validate_font(family):
    if not isinstance(family, str) or family not in _fonts():
        raise Invalid('이 PC에서 사용할 수 있는 글꼴을 선택해 주세요.')
    return family

def font_file(family):
    return _fonts()[validate_font(family)]

def prepare_render_fonts(family, directory):
    """The chosen font as prepare_render_font leaves it, and beside it the bundled heavier faces of Pretendard
    (Bold for bold captions, Black for headlines), so a render can ask for them by name."""
    target = prepare_render_font(family, directory)
    for face in BUNDLED.glob('Pretendard-*.ttf'):
        if face.name != 'Pretendard-Regular.ttf':
            shutil.copy2(face, Path(directory) / face.name)
    return target

def prepare_render_font(family, directory):
    source = font_file(family)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / ('selected' + source.suffix.lower())
    shutil.copy2(source, target)
    return target
