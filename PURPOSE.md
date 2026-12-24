# STL Viewer — Purpose & Design

## Purpose

A browser-based 3D viewer for **STL files** (the standard mesh format used by
3D printing and CAD). It lets a user open a model, inspect it from any angle in
real time, and export a screenshot — with no software to install and no account
required.

It exists to answer a simple question quickly: *"What does this STL look
like?"* — without opening a full CAD package.

## What it does

- **Loads STL files** — binary or ASCII, auto-detected. Open by click or
  drag-and-drop.
- **Real-time 3D viewing** — orbit (left-drag), pan (right-drag), zoom (wheel
  or pinch), with inertial damping.
- **Four shading modes** — solid, matcap (soft, low-glare), wireframe, and
  points, for reading geometry under different lighting conditions.
- **Inspection aids** — adjustable material colour, a feature-edge overlay, a
  ground grid for scale, and auto-rotate.
- **Sectioning** — clipping planes on X, Y and Z to cut into the model and
  inspect walls, holes and internal geometry.
- **Standard views** — front/back/left/right/top/bottom/iso presets, plus
  fit-to-screen and reset.
- **Export** — save the current viewport as a PNG.
- **Keyboard shortcuts** — `F` fit, `R` reset, `W` wireframe, `Space` rotate.

Models are auto-centred and scaled to a consistent view size, while reported
dimensions always remain in the file's own units.

## Architecture: the user's computer does all the work

This is a **purely static site**. There is no backend, no database, no build
step, and no server-side computation. Every calculation happens locally in the
visitor's browser:

| Task | Where it runs |
| --- | --- |
| Reading the STL file | Browser `FileReader` |
| Parsing binary/ASCII STL | Browser (JavaScript, `STLLoader.js`) |
| Geometry processing (centring, scaling, normals) | Browser (three.js, on the GPU/CPU) |
| Rendering and camera math | Browser (WebGL) |
| Section clipping | Browser (WebGL clipping planes) |
| PNG export | Browser (canvas → PNG, downloaded locally) |

**Consequences of this design:**

- **Privacy** — the model never leaves the user's machine. Nothing is uploaded.
- **Cost & scale** — hosting is a few static files; traffic cost is negligible
  regardless of user count, because the server never processes a model.
- **Portability** — it runs on any machine with a modern browser. Heavy models
  are limited only by the user's own hardware, not by a server tier.
- **Offline capable** — three.js is vendored in `lib/`, so once the files are
  present the viewer needs no network access at all.

## Deployment

The site root is this directory's contents, minus the `dev/` folder:

```
index.html          the viewer (UI + all application code)
lib/
  three.module.min.js   vendored three.js r160
  OrbitControls.js      camera controls (patched to import the local bundle)
  STLLoader.js          STL loader (auto-detects binary and ASCII)
```

Upload these to any static host — GitHub Pages, Netlify, Cloudflare Pages,
S3, nginx, or a plain file share. No server configuration, no environment
variables, no dependencies to install.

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
| `test_viewer.py` | Full functional suite (46 checks) driving headless Edge over the DevTools protocol. |
| `make_test_stl.py` | Generates a sample watertight cube with self-checks. |
| `test_cube.stl` | A 20 mm cube for smoke-testing. |

Run from `dev/`:

```
python check_viewer.py   # static checks
python test_viewer.py    # functional suite (needs Edge + the websockets package)
```

The viewer exposes a small inert `window.__viewer` hook (camera, controls,
mesh, materials, clip planes) that the test suite reads to assert on exact
state rather than guessing from pixels.

## Known limitations

- **Large files** — parsing runs on the main thread, so a very large STL blocks
  the UI briefly while it loads. There is no worker or progressive loader.
  Rendering itself is a single draw call, so hundreds of thousands of triangles
  are fine.
- **Section cuts are hollow** — clipping shows the inside of the shell, not a
  capped solid face. Capping would require CSG or stencil-buffer techniques.
- **Two-sided shading** — faces render `DoubleSide` with recomputed normals so
  that STLs with missing or inconsistent winding display correctly; the
  trade-off is that genuinely thin sheets can look slightly flat.
- **Single object** — multi-solid ASCII STLs are merged into one mesh rather
  than becoming separately selectable objects.
- **No measurement** — there is no dimensioning, annotation, or re-export tool.

## Licence / attribution

Built on [three.js](https://threejs.org) r160 (MIT), vendored unmodified apart
from the import-path patch noted above.