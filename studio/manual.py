"""Open the usage guide bundled with the interface in the PC's PDF program. Only that one file, never a given path."""
from __future__ import annotations

import os
from pathlib import Path

from .store import Invalid

PDF = 'guide/guide.pdf'


def open_pdf(web_root, opener=None) -> None:
    path = (Path(web_root) / PDF).resolve()
    if not path.is_file():
        raise Invalid('설명서 파일을 찾지 못했어요.')
    opener = opener or getattr(os, 'startfile', None)
    if opener is None:
        raise Invalid('PDF를 열지 못했어요.')
    try:
        opener(str(path))
    except OSError as error:
        raise Invalid('PDF를 열지 못했어요.') from error
