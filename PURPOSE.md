# STL Viewer — Purpose & Design

## Purpose

A browser-based 3D viewer for **STL files** (the standard mesh format used by
3D printing and CAD). It lets a user open a model, inspect it from any angle in
real time, and export a screenshot or JSON inspection report — with no software
to install and no account required.

It exists to answer a few practical questions quickly: *"What does this STL
look like?", "Is the mesh suitable for printing?", and "How far apart are two
points on its surface?"* — without opening a full CAD package.

## What it does

- **Loads STL files** — binary or ASCII, auto-detected. Open by click or
  drag-and-drop.
- **Real-time 3D viewing** — orbit (left-drag), pan (right-drag), zoom (wheel
  or pinch), with inertial damping.
- **Four shading modes** — solid, matcap (soft, low-glare), wireframe, and
  points, for reading geometry under different lighting conditions.
- **Inspection aids** — adjustable material colour, a feature-edge overlay, a
  ground grid for scale, and auto-rotate.
- **Mesh health report** — every loaded model is checked for the defects a
  slicer cares about: watertightness, boundary edges (holes), non-manifold
  edges, duplicate triangles, degenerate (zero-area) triangles, and flipped
  faces (winding that disagrees with the stored normal). The verdict is shown
  in the model panel: green when healthy, amber for minor issues, red for
  holes or non-manifold geometry, with a per-defect breakdown.
- **Print metrics** — enclosed volume and surface area in the STL's original
  model units. Values are shown only when the mesh is watertight, has no
  duplicate triangles, and has consistent triangle winding; defective meshes
  are marked unreliable instead of presenting a misleading print estimate.
- **Distance measurement** — enable measurement, then click two points on the
  model. The viewer draws a line between them and reports the distance in model
  units. Orbiting still works with left-drag; a stationary click places a point.
- **Sectioning** — clipping planes on X, Y and Z to cut into the model and
  inspect walls, holes and internal geometry.
- **Standard views** — front/back/left/right/top/bottom/iso presets, plus
  fit-to-screen and reset.
- **Copy dimensions** — one click copies the model's bounding-box size (in the
  file's own units) to the clipboard.
- **Export** — save the current viewport as a PNG or download a JSON inspection
  report. The report includes the model name, original-unit dimensions and
  triangle count, mesh-health findings, and print metrics. Defective meshes
  include their reliability reason instead of presenting print values as
  dependable. Reports are generated and downloaded locally with no upload.
- **Keyboard shortcuts** — `F` fit, `R` reset, `W` wireframe, `Space` rotate,
  arrow keys for fine rotation nudges around the current target.
- **Remembered preferences** — shading mode, colour, overlays, grid, rotation
  speed and clipping are stored in `localStorage` and restored on the next
  visit. Only UI state is persisted; models are never saved.
- **Offline after the first visit** — a service worker caches the complete
  static application. Subsequent visits load and inspect STL files without a
  network connection; opened models are not stored by the offline cache.

Models are auto-centred and scaled to a consistent view size, while reported
dimensions always remain in the file's own units.

## Architecture: the user's computer does all the work

This is a **purely static site**. There is no backend, no database, no build
step, and no server-side computation. Every calculation happens locally in the
visitor's browser:

| Task | Where it runs |
| --- | --- |
| Reading the STL file | Browser `FileReader` or `fetch()` |
| Parsing binary/ASCII STL | Production: optimized C++ in WASM inside `stl-worker.js` |
| Mesh health analysis | Production: optimized C++ in WASM inside `stl-worker.js` |
| Print metrics and winding validation | Production: optimized C++ in WASM inside `stl-worker.js` |
| Distance measurement | Browser (three.js `Raycaster`) |
| Geometry processing (centring, scaling, normals) | Browser (three.js, on the GPU/CPU) |
| Feature-edge extraction | Browser, lazily when edge highlight is enabled |
| Rendering and camera math | Browser (WebGL) |
| Section clipping | Browser (WebGL clipping planes) |
| PNG export | Browser (canvas → PNG, downloaded locally) |
| JSON inspection report | Browser (model analysis → JSON `Blob`, downloaded locally) |
| Preference persistence | Browser `localStorage` |
| Offline application cache | Browser Cache API via `sw.js` |

**Consequences of this design:**

- **Efficient local work** — rendering occurs only when the view changes, and
  optional edge geometry is built only when requested. The production C++
  binary parser operates directly on the input buffer, reducing memory copying
  while keeping all computation on the user's computer.
- **Privacy** — the model never leaves the user's machine. Nothing is uploaded.
- **Cost & scale** — hosting is a few static files; traffic cost is negligible
  regardless of user count, because the server never processes a model.
- **Portability** — it runs on any machine with a modern browser. Heavy models
  are limited only by the user's own hardware, not by a server tier.
- **Offline capable** — after one successful visit, a service worker caches the
  HTML, vendored three.js, C++ WASM analyzer, and icons. The viewer then reloads
  and inspects local files without network access; opened STL files are never
  added to that cache. HTML uses network-first updates to receive new releases.
- **Responsive large models** — STL parsing and mesh inspection run in a dedicated
  worker, keeping the UI thread available while the model is analyzed. The
  development browser analyzer remains as a legacy fallback and for the demo;
  production STL loads use the optimized C++ implementation.

## Deployment

The site root is this directory's contents, minus the `dev/` folder:

```
index.html             the viewer (UI + all application code)
sw.js                  offline cache for the complete static application
_headers               Cloudflare Pages security and caching headers
robots.txt             search-crawler allow-all and sitemap pointer
sitemap.xml            canonical sitemap and image discovery
manifest.webmanifest   PWA manifest and STL file handler
lib/
  three.module.min.js   vendored three.js r160
  OrbitControls.js      camera controls (patched to import the local bundle)
  STLLoader.js          STL loader (development fallback and demo support)
  stl-worker.js         dedicated background inspection worker
  wasm/
    sentinel_stl.js     optimized Emscripten glue for the C++ analyzer
    sentinel_stl.wasm   compiled production C++ analyzer
```

Upload these to any static host — GitHub Pages, Netlify, Cloudflare Pages,
S3, nginx, or a plain file share. No server configuration, no environment
variables, no dependencies to install.

Deploys to Cloudflare Pages are automated: `.github/workflows/deploy.yml`
runs on every push to `main`, stages the same file list into `dist/`, and
uploads it with Wrangler. It needs two repository secrets
(`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`) and never deploys `dev/`.

Because the page uses ES modules, it must be served over HTTP(S) rather than
opened as a `file://` URL. Any static file server satisfies this.

For local use:

```
python -m http.server 8000
```

then open <http://localhost:8000>.

A demo cube loads on startup so the viewer is never empty, letting a user
confirm rendering works before opening their own file.

## Development & testing

The `dev/` folder holds everything that is *not* part of the deployed site:

| File | Purpose |
| --- | --- |
| `check_viewer.py` | Static checks: DOM IDs resolve, brackets balance, imports resolve, demo geometry is well-formed. |
| `test_viewer.py` | Full functional suite driving headless Edge over the DevTools protocol. |
| `reference_health.py` | Python mirror of the in-page mesh analyzer and metrics; source of expected verdicts, with `--json` and `--metrics-json` modes for the C++ parity harness. |
| `make_test_stl.py` | Generates a sample watertight cube with self-checks. |
| `make_broken_stl.py` | Generates `broken_cube.stl`: a cube with a hole, a duplicate and a degenerate triangle. |
| `test_cube.stl` | A 20 mm cube for smoke-testing. |
| `broken_cube.stl` | A 13-triangle defective cube for health-report testing. |
| `inconsistent_cube.stl` | A watertight cube with one reversed face, used to verify that print metrics reject inconsistent winding. |

Run from `dev/`:

```
python check_viewer.py   # static checks
python test_viewer.py    # functional suite (needs Edge + the websockets package)
```

The viewer exposes a small inert `window.__viewer` hook (camera, controls,
mesh, materials, clip planes, the latest `lastHealth`/`lastMetrics` results,
measurement state, latest model, and latest inspection report) that the test
suite reads to assert on exact state rather than guessing from pixels.

## Two-version model

See `GOVERNANCE.md`. In short: the Python-side tree in `dev/` plus the browser
build under active development is the **development version** (rapid R&D);
`cpp/` is the **production version** (C++, compiled to WebAssembly for the
website). New features land in dev first, are documented here, and are only
then ported to C++ with a matching parity test.

## Known limitations

- **Large files** — STL parsing and analysis run in a worker, but creating the
  Three.js geometry and feature edges still takes time on the main thread.
  Rendering itself is a single draw call, so hundreds of thousands of triangles
  are fine. There is no progressive loader or file-size limit.
- **Section cuts are hollow** — clipping shows the inside of the shell, not a
  capped solid face. Capping would require CSG or stencil-buffer techniques.
- **Two-sided shading** — faces render `DoubleSide` with recomputed normals so
  that STLs with missing or inconsistent winding display correctly; the
  trade-off is that genuinely thin sheets can look slightly flat.
- **Single object** — multi-solid ASCII STLs are merged into one mesh rather
  than becoming separately selectable objects.
- **No automatic repair or unit metadata** — the health report and print
  metrics identify defects but do not repair them. STL files do not store units,
  so measurements, metrics, and JSON reports are labelled as model units rather
  than mm or m. Measurement picks surface points; it does not create annotations
  or re-export a dimensioned model.

## Licence / attribution

Built on [three.js](https://threejs.org) r160 (MIT), vendored unmodified apart
from the import-path patch noted above.