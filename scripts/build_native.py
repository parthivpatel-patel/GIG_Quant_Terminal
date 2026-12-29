"""Build the optional local C ABI kernels. Never runs during package import."""

import os
import subprocess
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    for source, target in (("rolling", "_rolling"), ("order_replay", "_replay")):
        built = root / f"src/gig/native/{target}.so"
        subprocess.run([os.environ.get("CXX", "c++"), "-std=c++20", "-O3", "-fPIC", "-shared",
                        "-Wall", "-Wextra", "-Werror", str(root / f"src/cpp/{source}.cpp"), "-o", str(built)], check=True)
        print(built)


if __name__ == "__main__":
    main()
