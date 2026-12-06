import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studio import manual
from studio.store import Invalid


class ManualTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.web_root = Path(self.temp.name)
        (self.web_root / 'guide').mkdir()
        self.calls = []

    def opener(self, path):
        self.calls.append(path)

    def make_pdf(self):
        (self.web_root / 'guide' / 'guide.pdf').write_bytes(b'%PDF-1.7\n')

    def test_opens_only_the_bundled_pdf(self):
        self.make_pdf()
        manual.open_pdf(self.web_root, self.opener)
        self.assertEqual(self.calls, [str((self.web_root / 'guide' / 'guide.pdf').resolve())])

    def test_missing_pdf_opens_nothing(self):
        with self.assertRaises(Invalid) as caught:
            manual.open_pdf(self.web_root, self.opener)
        self.assertEqual(str(caught.exception), '설명서 파일을 찾지 못했어요.')
        self.assertEqual(self.calls, [])

    def test_open_failure_is_said_plainly(self):
        self.make_pdf()

        def broken(path):
            raise OSError('no app for .pdf')

        with self.assertRaises(Invalid) as caught:
            manual.open_pdf(self.web_root, broken)
        self.assertEqual(str(caught.exception), 'PDF를 열지 못했어요.')

    def test_no_opener_on_this_system(self):
        self.make_pdf()
        with mock.patch.object(os, 'startfile', create=True):
            del os.startfile
            with self.assertRaises(Invalid) as caught:
                manual.open_pdf(self.web_root)
        self.assertEqual(str(caught.exception), 'PDF를 열지 못했어요.')


if __name__ == '__main__':
    unittest.main()
