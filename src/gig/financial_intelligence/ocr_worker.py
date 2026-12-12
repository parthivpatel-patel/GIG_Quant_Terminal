"""Exec the offline English Tesseract reader with bounded resources and fixed arguments."""
import os
import resource

if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    resource.setrlimit(resource.RLIMIT_AS, (384*1024*1024, 384*1024*1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    binary = "/usr/bin/tesseract"
    os.execve(binary, [binary, "stdin", "stdout", "--tessdata-dir", "/usr/share/tesseract-ocr/5/tessdata",
                       "-l", "eng", "--oem", "1", "--psm", "6", "tsv"],
              {"LC_ALL": "C.UTF-8", "OMP_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1"})
