"""OS-released exclusive lock; a second app cannot corrupt a shared data root."""
import os
from pathlib import Path


class InstanceLock:
    def __init__(self, data_root):
        root = Path(data_root)
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / '.instance.lock'
        self.file = None

    def acquire(self):
        self.file = self.path.open('a+b')
        if self.file.seek(0, os.SEEK_END) == 0:
            self.file.write(b'0')
            self.file.flush()
        self.file.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            self.file = None
            raise RuntimeError('이 프로젝트 폴더를 사용하는 Creator Studio가 이미 실행 중입니다. 기존 실행 창을 사용하거나 먼저 종료해 주세요.') from None
        return self

    def close(self):
        if self.file:
            self.file.close()
            self.file = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *args):
        self.close()
