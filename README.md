# Sentinel STL Viewer

A free, public-utility 3D STL file viewer hosted by **Sentinel**. Open binary or
ASCII `.stl` models directly in your browser with zero uploads, no build step,
and no dependencies to install — three.js and the optimized C++ WASM analyzer
are vendored in `lib/`, so it works fully offline. The static page includes canonical metadata, a sitemap, and
Schema.org application, organization, and FAQ data for search-engine discovery.

- **Live Web App (Cloudflare Pages):** <https://sentinel-stl-viewer.pages.dev/>
- **Source Repository:** <https://github.com/PeterJFrancoIII/sentinel-stl-viewer>

See **[PURPOSE.md](PURPOSE.md)** for what the program is for and why it is
designed the way it is.

## Run it

ES modules require a web server (`file://` will not work). From this folder:

```
python -m http.server 8000
```

Then open <http://localhost:8000>.

A demo cube loads immediately so you can confirm the renderer works before
opening your own file. A sample model (`dev/test_cube.stl`, 20 mm, watertight)
is included for smoke-testing; regenerate it with `python dev/make_test_stl.py`.

## Use it

- **Open a model** — click the panel or drag an `.stl` onto the window.
- **Rotate** — left-drag. **Pan** — right-drag. **Zoom** — scroll wheel or pinch.
- `F` fit to screen · `R` reset view · `W` toggle wireframe · `Space` auto-rotate ·
  arrow keys nudge the rotation in fine increments.

The panel offers four shading modes (solid, matcap, wireframe, points), a colour
picker, a feature-edge overlay, a ground grid, and rotate/zoom speed sliders.
Models are auto-centred and scaled to a fixed view size; the reported dimensions
are always in the file's own units, and "Copy dimensions" puts them on your
clipboard in one click.

**Offline after the first visit:** a small service worker caches the complete
application, including the vendored Three.js and C++ WASM analyzer. Subsequent
visits work without a network connection; opened STL files are still never
uploaded or stored. HTML updates are fetched from the network when available.
The cache version is bumped with application releases, and worker/WASM assets
are revalidated so returning visitors receive the current optimized build.

**Background C++ inspection:** opened and dropped STL files are parsed, checked,
and measured by the production C++ analyzer running as optimized WebAssembly in
a dedicated worker. The interface stays responsive during large-file inspection;
no file is uploaded. Binary STL parsing reads directly from the worker's input
buffer, avoiding a full-file copy; ASCII parsing and the JavaScript fallback are
unchanged. The built-in demo and older browsers without worker support use the
development JavaScript path.

**Efficient rendering:** feature edges are extracted only when the existing
edge-highlight option is enabled, and the viewer redraws only when the camera,
model, display settings, or overlays change. Auto-rotate and camera transitions
continue to animate normally. STL files and inspection results are never sent to
a backend.

**Mesh health:** every model is checked for the defects a slicer cares about —
watertightness, holes (boundary edges), non-manifold edges, duplicate triangles,
degenerate (zero-area) triangles, and flipped faces. The result appears under
the model stats: green when healthy, amber for minor issues, red for holes or
non-manifold geometry, with a breakdown of each defect found.

**Print metrics:** watertight meshes report enclosed volume and surface area in
model units. Metrics are marked unavailable when the mesh has holes, duplicate
triangles, non-manifold edges, degenerates, or inconsistent winding. STL files
do not store units, so no millimetre or metre assumption is made.

**Distance measurement:** enable **Measure distance**, then click two points on
the model. A line connects the points and the distance appears in model units.
Left-drag still orbits; only a stationary click places a measurement point.
**Clear measurement** removes the points and overlay.

**Remembered settings:** your shading mode, colour, overlays, grid, rotation
speed and clipping settings are saved in your browser and restored next time.
Only settings are stored — your models never leave your machine.

**Sectioning:** enable "Clipping planes" to cut the model along X, Y, or Z with
the three sliders. Each slider keeps the half-space below its value, so dragging
a slider to its minimum reveals the interior. Useful for inspecting walls, holes,
or internal geometry.

**Screenshot:** "Save screenshot (PNG)" captures the current viewport (including
any active section cut) and downloads it as a PNG.

**Inspection report:** "Save inspection report (JSON)" downloads the loaded
model's name, original-unit dimensions, triangle count, mesh-health results, and
print metrics. Unreliable print values are omitted and their reliability reason
is retained. The report is created locally in the browser; the model is not
uploaded.

**Related projects:** the collapsible About section links to Sentinel's official
site, BTCB2 mining pool, simulated Exchange (no real funds), viewer repository,
and Sentinel Wallet repository. The Organization metadata uses the same verified
destinations.

## Deploying

The site root is this directory, excluding `dev/`. Upload `index.html`, `sw.js`,
`lib/`, `assets/`, `robots.txt`, `sitemap.xml`, `manifest.webmanifest`, and `_headers`
to Cloudflare Pages or any static host (GitHub Pages, Netlify, S3, nginx). There
is no server-side code to configure, because every calculation runs in the
visitor's browser.

### Automatic deploys (GitHub Actions)

Every push to `main` automatically stages `dist/` (the files above, excluding
`dev/`) and deploys to Cloudflare Pages via `.github/workflows/deploy.yml`.
This requires two repository secrets, set once:

| Secret | Value |
| --- | --- |
| `CLOUDFLARE_API_TOKEN` | A Cloudflare API token with `Pages: Edit` permission |
| `CLOUDFLARE_ACCOUNT_ID` | `01281ee8963a5e80fd55a2bed9a1dcec` |

Set them with `gh secret set CLOUDFLARE_API_TOKEN` (or in the GitHub repo
settings under *Secrets and variables → Actions*). The workflow also runs on
manual dispatch (*Actions → Deploy to Cloudflare Pages → Run workflow*).

### Manual deploy (Wrangler)

To deploy to Cloudflare Pages via Wrangler:

```bash
rm -rf dist && mkdir -p dist
cp index.html sw.js robots.txt sitemap.xml manifest.webmanifest _headers dist/
cp -R lib assets dist/
npx -y wrangler@latest pages deploy dist --project-name sentinel-stl-viewer --branch main
```

## Files

| Path | Purpose |
| --- | --- |
| `index.html` | The viewer (UI + all application code). **Deployed.** |
| `sw.js` | Offline cache for the complete static application. **Deployed.** |
| `lib/three.module.min.js` | Vendored three.js r160. **Deployed.** |
| `lib/OrbitControls.js` | Camera controls, patched to import the local bundle. **Deployed.** |
| `lib/STLLoader.js` | Development JavaScript STL loader. **Deployed as fallback.** |
| `lib/stl-worker.js` | Dedicated worker for production C++ STL inspection. **Deployed.** |
| `lib/wasm/` | Optimized Emscripten glue and C++ WebAssembly analyzer. **Deployed.** |
| `cpp/build_wasm.py` | Reproducible pinned-Emscripten production build. Dev/build only. |
| `PURPOSE.md` | What the program is for and its design rationale. |
| `GOVERNANCE.md` | The two-version (dev / production) model and promotion rules. |
| `cpp/` | Production version: C++ mesh analysis, WASM build, parity tests. |
| `dev/check_viewer.py` | Static sanity checks on the viewer. Dev only. |
| `dev/test_viewer.py` | Full functional test suite driving a headless browser. Dev only. |
| `dev/reference_health.py` | Python mirror of mesh analysis and print metrics; expected values for both suites. Dev only. |
| `dev/make_test_stl.py` | Generates the sample cube, with watertightness/volume checks. Dev only. |
| `dev/make_broken_stl.py` | Generates the defective cube used by the health-report tests. Dev only. |
| `dev/test_cube.stl` | Sample 20 mm cube for smoke-testing. Dev only. |
| `dev/broken_cube.stl` | Defective cube (hole, duplicate, degenerate) for health tests. Dev only. |
| `dev/inconsistent_cube.stl` | Watertight cube with one reversed face for winding/metrics tests. Dev only. |

## Checks

Three levels of verification are available. Run them from inside `dev/`.

**Static** — `python check_viewer.py` verifies that every `getElementById`
target exists in the markup, that the script's brackets balance, that the
vendored imports resolve, that the demo geometry is well-formed, and that the
service worker includes every required application artifact.

**Functional** — `python test_viewer.py` drives a headless Microsoft Edge over
the DevTools protocol against the live page and asserts on real behaviour:
rendering output (via WebGL pixel readback), orbit/zoom/pan, all four shading
modes, the colour picker, edge overlay, grid and auto-rotate, view presets,
fit/reset, keyboard shortcuts (including arrow-key nudges), clipping planes,
loading a binary STL through the file picker, loading an ASCII STL via `?file=`,
the mesh-health report (healthy, broken, and flipped fixtures), copy dimensions,
`localStorage` preference persistence, print metrics and winding validation,
interactive measurement with real pointer drag/click checks, viewport resizing,
and absence of console errors. It also checks verified related-project links,
JSON report content/downloads, the production C++ worker path, and a complete
reload with the browser network disabled. Lazy edge creation and on-demand
rendering have dedicated regression checks. The current suite contains 89 checks.
It requires
the site to be served on port 8000, plus Edge and the
`websockets` Python package. It starts its own browser instance, so it will not
disturb an already-open window; screenshots of each run are written to
`dev/.shots/`.

**C++ parity** — `python ../cpp/run_cpp_tests.py` builds the production C++
analyzer with MSVC and asserts it reaches the same verdicts and JSON report
schema as the dev version on the shared fixtures (GOVERNANCE.md Rule 3). The
current suite contains 14 checks, including empty and truncated raw-buffer
inputs. See `cpp/README.md`.

The viewer exposes a small `window.__viewer` hook (camera, controls, mesh,
materials, clip planes, latest health/metrics, model/report state, and
measurement state) which the test suite reads to assert on exact state rather
than guessing from pixels. It is inert during normal use.

## Notes

- Large meshes: STL parsing and mesh analysis run in a worker. Creating the
  Three.js geometry and feature edges still takes time on the main thread;
  rendering remains a single draw call. There is no progressive loader.
- Faces are shaded `DoubleSide` and normals are recomputed from the geometry, so
  STLs with missing or inconsistent face winding still display correctly.
- Not supported: multiple objects per file as separate nodes (multi-solid ASCII
  STLs are merged into one mesh), colour/material attributes, automatic mesh
  repair, STL unit metadata, or dimensioned-model export. STL has no unit field,
  so JSON reports explicitly label all values as model units.
- Section clipping is cosmetic only — the cut face is hollow (you see the inside
  of the shell, not a solid cap). For a capped cross-section you'd need CSG or
  stencil-buffer capping, which is not implemented.