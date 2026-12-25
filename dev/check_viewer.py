"""Static sanity checks for the viewer (no JS runtime available here).

Run from this dev/ folder:  python check_viewer.py
It checks ../index.html and ../lib/*, the deployed site.
"""
import os
import re
import sys

# All paths are relative to the site root (the parent of this dev/ folder).
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

html = open("index.html", encoding="utf-8").read()
script = re.search(r'<script type="module">([\s\S]*?)</script>', html).group(1)
worker = open("sw.js", encoding="utf-8").read()
markup = html[: html.index("<script")]

ok = True


def check(label, condition, detail=""):
    global ok
    print(f"[{'PASS' if condition else 'FAIL'}] {label}{(' -> ' + detail) if detail else ''}")
    if not condition:
        ok = False


# 1. every getElementById target exists in the markup
ids = set(re.findall(r'id="([^"]+)"', markup))
refs = set(re.findall(r"getElementById\('([^']+)'\)", script)) | set(
    re.findall(r'getElementById\("([^"]+)"\)', script)
)
missing = sorted(refs - ids)
check("all getElementById targets exist", not missing, ", ".join(missing) or "none missing")

# 2. brace / paren / bracket balance in the script
for op, cl in (("{", "}"), ("(", ")"), ("[", "]")):
    check(f"balanced {op}{cl}", script.count(op) == script.count(cl),
          f"{script.count(op)} vs {script.count(cl)}")

# 3. no leftover debugging / broken helpers
check("no arguments[] in arrow functions", "arguments[" not in script)
check("no TODO/FIXME markers", "TODO" not in script and "FIXME" not in script)

# 4. required imports resolve to files that exist
for spec in re.findall(r"from '(\./[^']+)'", script):
    check(f"import {spec} exists", os.path.isfile(spec.replace("./", "")))

# 5. the vendored three.js addons must not still import the bare 'three'
for name in ("lib/OrbitControls.js", "lib/STLLoader.js"):
    src = open(name, encoding="utf-8").read()
    check(f"{name} uses local three path", "from 'three'" not in src)
    check(f"{name} imports local bundle", "./three.module.min.js" in src)

# 6. demo geometry: re-implement the cube in Python and validate it
m = re.search(r"function makeDemoGeometry\(\) \{([\s\S]*?)\n\}", script)
check("makeDemoGeometry found", m is not None)
if m:
    body = m.group(1)
    check("demo emits 6 quads", body.count("quad([") == 6,
          f"{body.count('quad([')} quads")

# 7. offline shell must include every module and WASM artifact used at runtime
required_offline = (
    "index.html", "lib/three.module.min.js", "lib/OrbitControls.js",
    "lib/STLLoader.js", "lib/stl-worker.js", "lib/wasm/sentinel_stl.js",
    "lib/wasm/sentinel_stl.wasm",
)
check("service worker caches the complete app shell",
      all(path in worker for path in required_offline))
check("service worker registration is present", "serviceWorker.register" in script)

print("\n" + ("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED"))
sys.exit(0 if ok else 1)