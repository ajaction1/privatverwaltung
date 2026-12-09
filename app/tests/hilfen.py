import shutil
import tempfile
import unittest

from pv import db


class DatenTest(unittest.TestCase):
    """Jeder Test bekommt einen frischen, leeren Datenordner."""

    def setUp(self):
        self.daten_dir = tempfile.mkdtemp(prefix="pv-test-")
        db.init(self.daten_dir)

    def tearDown(self):
        shutil.rmtree(self.daten_dir, ignore_errors=True)
