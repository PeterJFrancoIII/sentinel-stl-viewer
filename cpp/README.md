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
dependencies — standard C++17 only.

## Building and testing (native)

The parity harness (`test/test_mesh_health.cpp`) asserts that the C++ verdicts
and metrics match the shared expected values in `test/expected_verdicts.h`,
which mirror `dev/reference_health.py`. The healthy, defective, open flipped,
and watertight-but-inconsistently-wound fixtures all exercise the same rules as
the browser suite. Each fixture also checks the complete JSON inspection-report
schema; the current suite contains 12 checks.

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
emcmake cmake -S cpp -B cpp/build-wasm
cmake --build cpp/build-wasm
```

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
currently deploys the **dev version's** static site. The C++ WASM artefact is
not yet compiled or deployed; promoting that integration is a separate release.
The production C++ sources and native parity harness are maintained now so the
next WASM release can use the validated implementation without a second rewrite.
See `README.md` for the required repository secrets.

## Search discovery and related projects

`index.html`, `robots.txt`, and `sitemap.xml` are deployable static files and
provide search-engine discovery without a backend. The Organization metadata
and visible About links use only verified destinations: Sentinel's official
site, its BTCB2 mining pool, its simulated Exchange (no real funds), this
repository, and `Sentinel-Node-Wallet-XBT-BTCB2`.

Search indexing itself still requires submission and review in Google Search
Console and Bing Webmaster Tools.