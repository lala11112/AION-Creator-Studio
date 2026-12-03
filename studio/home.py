"""The home screen's own engine side: a light state reply, connecting a game, and the clip the home TV plays."""
from pathlib import Path

from .capture import unity_root

PACKAGE_JSON = Path('Packages') / 'com.haijak.aion-capture' / 'package.json'


def local_dir(path):
    """True when path is a folder on this PC. A network path is refused by its spelling alone: merely opening
    \\host\share makes Windows sign in to that host."""
    if not isinstance(path, str) or not path or path.startswith(('\\', '//')):
        return False
    try:
        return Path(path).is_dir()
    except (OSError, ValueError):
        return False


class HomeService:
    def __init__(self, studio, tools=None):
        self.studio = studio
        self.tools = tools

    def state(self):
        """What the home screen draws from. It must come back at once: no AI status, no fal totals, no look at the
        game's git state or the materials folder (the screen asks for those afterwards)."""
        series = self.studio.series.state()
        active = next((s for s in series['items'] if s['id'] == series['activeId']), None)
        game = None
        if active and active.get('gameProjectPath'):
            folder_ok = local_dir(active['gameProjectPath'])
            game = {'seriesId': active['id'], 'folderOk': folder_ok,
                    'packageOk': folder_ok and (unity_root(active['gameProjectPath']) / PACKAGE_JSON).is_file(),
                    'clip': None, 'job': None}
        return {'series': series, 'projects': self.studio.store.list(), 'game': game}
