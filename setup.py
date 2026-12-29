"""Optional C++ extension. Install still succeeds if a compiler is missing."""

from __future__ import annotations

from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext as _build_ext

try:
    from pybind11.setup_helpers import Pybind11Extension, build_ext as _pybind_build
except ImportError:
    Pybind11Extension = None  # type: ignore[misc, assignment]
    _pybind_build = _build_ext


class OptionalBuildExt(_pybind_build):  # type: ignore[misc]
    def build_extension(self, ext) -> None:
        try:
            super().build_extension(ext)
        except Exception as exc:
            print(f"GIG optional extension {ext.name} not built (explicit native mode unavailable):", exc)
            self._failed_extensions = getattr(self, "_failed_extensions", set()) | {ext.name}

    def build_extensions(self) -> None:
        super().build_extensions()
        failed = getattr(self, "_failed_extensions", set())
        self.extensions = [ext for ext in self.extensions if ext.name not in failed]


ext_modules = [
    # A private C ABI library loaded through ctypes, not a Python module. The
    # platform-tagged filename ensures wheels never mix host architectures.
    Extension("gig.native._rolling", ["src/cpp/rolling.cpp"], language="c++",
              extra_compile_args=["-std=c++20", "-O3", "-Wall", "-Wextra", "-Werror"]),
    Extension("gig.native._replay", ["src/cpp/order_replay.cpp"], language="c++",
              extra_compile_args=["-std=c++20", "-O3", "-Wall", "-Wextra", "-Werror"]),
]
if Pybind11Extension is not None:
    ext_modules += [
        Pybind11Extension(
            "gig._speed",
            ["src/cpp/speed.cpp"],
            cxx_std=20,
        )
    ]

setup(
    ext_modules=ext_modules,
    cmdclass={"build_ext": OptionalBuildExt},
)
