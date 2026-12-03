"""Native lookup accepts only the package's known source or platform wheel file."""
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gig.native import rolling


class WheelLookupTests(unittest.TestCase):
    def test_source_and_platform_wheel_paths_are_supported_without_system_search(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            package = root / 'package'
            package.mkdir()
            wheel = package / '_rolling.host-abi.so'
            source = package / '_rolling.so'
            # A same-named library outside the package must never be selected.
            (root / '_rolling.so').touch()
            with patch.object(rolling, '__file__', str(package / 'rolling.py')), patch.object(
                    rolling.sysconfig, 'get_config_var', return_value='.host-abi.so'):
                self.assertIsNone(rolling._library_path())
                wheel.touch()
                self.assertEqual(rolling._library_path(), wheel)
                source.touch()
                self.assertEqual(rolling._library_path(), source)
                source.unlink()
                wheel.unlink()
                (package / '_rolling.foreign-abi.so').touch()
                self.assertIsNone(rolling._library_path())

    def test_absent_platform_suffix_keeps_source_build_lookup(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            with patch.object(rolling, '__file__', str(root / 'rolling.py')), patch.object(
                    rolling.sysconfig, 'get_config_var', return_value=None):
                self.assertIsNone(rolling._library_path())
                (root / '_rolling.so').touch()
                self.assertEqual(rolling._library_path(), root / '_rolling.so')

    def test_one_optional_compilation_failure_preserves_other_successful_extensions(self):
        from setuptools import Distribution, Extension

        with patch('setuptools.setup'):
            namespace = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'setup.py'))
        base = namespace['_pybind_build']
        command = namespace['OptionalBuildExt'](Distribution())
        command.extensions = [Extension('failed', ['unused.cpp']), Extension('succeeded', ['unused.cpp'])]
        attempted = []
        def compile_one(self, ext):
            attempted.append(ext.name)
            if ext.name == 'failed':
                raise OSError('injected compiler failure')
        def compile_all(self):
            for ext in self.extensions:
                self.build_extension(ext)
        with patch.object(base, 'build_extension', compile_one), patch.object(base, 'build_extensions', compile_all):
            command.build_extensions()
        self.assertEqual(attempted, ['failed', 'succeeded'])
        self.assertEqual([ext.name for ext in command.extensions], ['succeeded'])
