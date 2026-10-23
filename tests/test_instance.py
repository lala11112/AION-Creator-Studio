import tempfile
import unittest
from pathlib import Path
from studio.instance import InstanceLock


class InstanceTests(unittest.TestCase):
    def test_second_instance_blocked_until_original_exits(self):
        (Path(__file__).resolve().parents[1] / '.runtime').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.runtime') as directory:
            with InstanceLock(directory):
                with self.assertRaisesRegex(RuntimeError, '이미 실행'):
                    InstanceLock(directory).acquire()
            with InstanceLock(directory):
                pass


if __name__ == '__main__':
    unittest.main()
