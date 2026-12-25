# C++ Production Version

This is the **production** implementation of the STL viewer's mesh-health
analysis, per `GOVERNANCE.md`. The dev version (`index.html` + `dev/`) is the
source of truth for behaviour; this directory mirrors its *validated* logic in
C++ for compilation to WebAssembly and deployment to the website.

## What it does

`src/mesh_health.cpp` implements the same analysis as `analyzeMesh()` in
`index.html`:

- **Watertightness** — every edge shared by exactly two triangles
- **Boundary edges** — edges used by one triangle (holes)
- **Non-manifold edges** — edges used by three or more triangles
- **Duplicate triangles** — identical quantised corners in any winding
- **Degenerate triangles** — zero area (repeated or collinear vertices)
- **Flipped triangles** — winding disagrees with the stored facet normal
- **Print metrics** — enclosed volume and surface area in original model units,
  plus a reliability verdict requiring watertightness, no duplicate triangles,
  and consistent directed-edge winding
- **JSON inspection reports** — model name, original-unit dimensions, triangle
  count, complete mesh-health results, and print metrics. Unreliable print
  values are serialized as null with the reliability reason retained.

It parses both binary and ASCII STL (auto-detected) with no external
dependencies — standard C++17 only. Binary parsing reads directly from the
caller's byte buffer, avoiding a full-file copy; ASCII retains the stream parser.
The binary parser checks its triangle count against the supplied byte length
before allocating.

## Building and testing (native)

The parity harness (`test/test_mesh_health.cpp`) asserts that the C++ verdicts
and metrics match the shared expected values in `test/expected_verdicts.h`,
which mirror `dev/reference_health.py`. The healthy, defective, open flipped,
and watertight-but-inconsistently-wound fixtures all exercise the same rules as
the browser suite. Each fixture also checks the complete JSON inspection-report
schema; two additional raw-buffer checks cover empty and truncated binary inputs.
The current suite contains 14 checks.

With CMake:

```sh
cmake -S cpp -B cpp/build
cmake --build cpp/build
ctest --test-dir cpp/build --output-on-failure
```

On Windows with Visual Studio Build Tools (no CMake required):

```sh
python cpp/run_cpp_tests.py
```

Both must print `0 failed`. Any divergence between the C++ and the reference
is a bug in whichever drifted (GOVERNANCE.md Rule 3).

## Fixtures

| Fixture | Location | Purpose |
| --- | --- | --- |
| `test_cube.stl` | `dev/` | healthy closed cube (ASCII) |
| `broken_cube.stl` | `dev/` | hole + duplicate + degenerate (binary) |
| `flipped_probe.stl` | `cpp/test/` | winding vs normal disagreement |
| `inconsistent_cube.stl` | `dev/` | watertight mesh with inconsistent directed-edge winding |

Expected verdicts are regenerated with:

```sh
python dev/reference_health.py --json dev/test_cube.stl dev/broken_cube.stl cpp/test/flipped_probe.stl dev/inconsistent_cube.stl
python dev/reference_health.py --metrics-json dev/test_cube.stl dev/broken_cube.stl cpp/test/flipped_probe.stl dev/inconsistent_cube.stl
```

## WebAssembly build (deployment)

The hosted site is served as static files; the C++ version is compiled to WASM
with [Emscripten](https://emscripten.org) so the same analysis runs in the
browser without a backend (Rule 4 — the user's machine does all computation).

```sh
# On the Mjolnir development machine, the pinned SDK lives outside the repo.
python cpp/build_wasm.py
```

`build_wasm.py` uses Emscripten SDK 4.0.0 at `D:/Local_LLMs/emsdk` by default;
set the `EMSDK` environment variable to use another activated location. It builds
`-O3` output into `lib/wasm/`. Those two artifacts are committed so GitHub Actions
can deploy the same optimized production build without installing a toolchain.

The resulting `.wasm` + JS glue is loaded by the site in place of (or
alongside) the JavaScript analyzer. Emscripten is a **build-time** dependency
only — end users never install it.

## Promotion checklist (GOVERNANCE.md Rule 2)

A feature may be ported here only when:

1. it is implemented and passing its checks in the dev version,
2. its behaviour is described in `PURPOSE.md` or `GOVERNANCE.md`, and
3. a test fixture exists in `dev/` (or `cpp/test/`) exercising it.

Then: port → add the C++ harness case → run both suites → they must match.

## Deployment automation

The website itself is deployed by `.github/workflows/deploy.yml` on every push
to `main` (stages `dist/`, uploads via Wrangler, verifies HTTP 200). This
deploys the production static site. STL parsing, mesh health, print metrics, and
inspection reports run through the optimized C++ WASM worker in `lib/wasm/`.
The initial demo and legacy fallback retain the development JavaScript analyzer.
The workflow verifies that the worker, glue, and WASM artifacts are staged before
upload. See `README.md` for the required repository secrets.

## Performance verification

The browser test suite checks lazy feature-edge creation and on-demand rendering.
For a larger local benchmark, `python dev/.edge-test-profile/optimization_benchmark.py`
generates a synthetic 320,000-triangle binary STL in memory and reports three
end-to-end load times and standalone edge-extraction timings. It uses headless
Edge and starts its own HTTP server; it is a development probe, not a production
dependency. Timing varies by machine and browser, so compare repeated runs on the
same host rather than treating a single result as a fixed target.

## Search discovery and related projects

`index.html`, `robots.txt`, and `sitemap.xml` are deployable static files and
provide search-engine discovery without a backend. The Organization metadata
and visible About links use only verified destinations: Sentinel's official
site, its BTCB2 mining pool, its simulated Exchange (no real funds), this
repository, and `Sentinel-Node-Wallet-XBT-BTCB2`.

Search indexing itself still requires submission and review in Google Search
Console and Bing Webmaster Tools.