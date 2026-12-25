"""Build the optimized C++ STL analyzer for the static browser worker.

Requires Emscripten SDK 4.0.0 in D:/Local_LLMs/emsdk on the development machine.
The SDK is a build-time dependency and is not included in the website deploy.
"""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
EMSDK = Path(os.environ.get("EMSDK", r"D:\Local_LLMs\emsdk"))
EMSCRIPTEN = EMSDK / "upstream" / "emscripten"
OUT = ROOT / "lib" / "wasm"
FUNCTIONS = [
    "_sentinel_alloc", "_sentinel_free", "_sentinel_inspect", "_sentinel_error",
    "_sentinel_position_count", "_sentinel_position_data",
    "_sentinel_normal_count", "_sentinel_normal_data",
    "_sentinel_has_normals", "_sentinel_metrics_json",
    "_sentinel_clear_result", "_malloc", "_free",
]


def main():
    if not (EMSDK / ".emscripten").is_file():
        print(f"Emscripten SDK not activated at {EMSDK}; set EMSDK to its location.")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable, str(EMSCRIPTEN / "em++.py"),
        "-std=c++17", "-O3", "-sWASM=1", "-sMODULARIZE=1",
        "-sEXPORT_ES6=1", "-sENVIRONMENT=worker", "-sALLOW_MEMORY_GROWTH=1",
        "-sEXPORTED_FUNCTIONS=" + ",".join(FUNCTIONS),
        "-sEXPORTED_RUNTIME_METHODS=HEAPU8,UTF8ToString",
        str(ROOT / "cpp" / "src" / "mesh_health.cpp"),
        str(ROOT / "cpp" / "src" / "wasm_bridge.cpp"),
        "-o", str(OUT / "sentinel_stl.js"),
    ]
    environment = dict(os.environ, EM_CONFIG=str(EMSDK / ".emscripten"))
    result = subprocess.run(command, env=environment)
    if result.returncode:
        return result.returncode
    print(f"Built optimized C++ WASM analyzer in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
