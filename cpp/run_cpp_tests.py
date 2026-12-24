"""Build and run the C++ parity harness with MSVC (Windows).

Equivalent to: cmake -S cpp -B cpp/build && cmake --build cpp/build && ctest
but without requiring cmake on PATH — it invokes vcvars64 + cl directly, so it
works on any machine with VS Build Tools installed.

Usage:  python cpp/run_cpp_tests.py
Exit code 0 = build succeeded and every parity check passed.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BUILD = os.path.join(HERE, "build", "msvc")

VCCONF = [
    r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat",
    r"C:\Program Files\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat",
]


def find_vcvars():
    for p in VCCONF:
        if os.path.isfile(p):
            return p
    sys.exit("vcvars64.bat not found — install VS Build Tools with the C++ workload.")


def short(path):
    """8.3 short path — avoids every quoting problem with spaces in paths.
    Returns the input unchanged when short names are disabled on the volume."""
    import ctypes
    buf = ctypes.create_unicode_buffer(260)
    n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 260)
    return buf.value if n and n < len(path) else path


def main():
    os.makedirs(BUILD, exist_ok=True)
    vcvars = find_vcvars()
    src = os.path.join(HERE, "src", "mesh_health.cpp")
    test = os.path.join(HERE, "test", "test_mesh_health.cpp")
    exe = os.path.join(BUILD, "test_mesh_health.exe")
    objdir = short(os.path.join(BUILD, ""))

    # Write a batch file: passing a quoted `call` through cmd /c gets mangled
    # by some shells, so the command lives in a file instead. Running cl from
    # inside build/ with relative source paths keeps every argument space-free,
    # which sidesteps the batch-file quoting problems entirely.
    bat = os.path.join(BUILD, "_build.bat")
    rel_src = os.path.relpath(src, BUILD).replace(os.sep, "\\\\")
    rel_test = os.path.relpath(test, BUILD).replace(os.sep, "\\\\")
    with open(bat, "w", encoding="ascii") as fh:
        fh.write(f'@echo off\ncall "{vcvars}" >nul\n')
        fh.write(f'cd /d "{BUILD}"\n')
        fh.write(f'cl /nologo /std:c++17 /W4 /utf-8 /EHsc '
                 f'/Fo: ./ {rel_src} {rel_test} /Fe:{os.path.basename(exe)}\n')

    r = subprocess.run(["cmd", "/c", bat], capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    if r.returncode != 0 or not os.path.isfile(exe):
        print("BUILD FAILED")
        return 1

    print("\n--- parity harness ---")
    r = subprocess.run([exe], capture_output=True, text=True, cwd=ROOT)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    if r.returncode != 0:
        print("PARITY FAILED")
        return 1

    print("\nC++ PRODUCTION VERSION: build + parity OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())