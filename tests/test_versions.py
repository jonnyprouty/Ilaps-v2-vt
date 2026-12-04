"""Version numbers (run from the Ilaps folder: ilaps/bin/python -m unittest discover tests)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))
import ilaps_version as v  # noqa: E402


class Versions(unittest.TestCase):

    def test_parse_and_compare(self):
        self.assertEqual(v.version_tuple('0.3.1'), (0, 3, 1))
        self.assertEqual(v.version_tuple('0.10.0+local'), (0, 10, 0))
        self.assertLess(v.version_tuple('0.2.12'), v.version_tuple('0.3.0'))
        self.assertLess(v.version_tuple('0.3.9'), v.version_tuple('0.3.10'))

    def test_installed_imgms_is_new_enough(self):
        self.assertFalse(v.imgms_outdated(), f'installed imgMS {v.imgms_version()} < {v.REQUIRED_IMGMS}')


if __name__ == '__main__':
    unittest.main()
