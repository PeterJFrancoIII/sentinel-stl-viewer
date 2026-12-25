# Code Governance

This document is binding on all changes to this repository. It defines the
two-version model, where each version lives, and the rules for promoting work
between them.

## The two-version model

| | **Development version** | **Production version** |
| --- | --- | --- |
| Language | **Python** (tooling, analysis, test generation) + the browser build under active development | **C++** (compiled to WebAssembly for the website) |
| Location | Repository root: `index.html`, `lib/`, `dev/` | `cpp/` |
| Purpose | Rapid R&D: new features are designed, implemented, and measured here first | Deployment: the optimised artefact served to website visitors |
| Audience | Developers and AI agents making changes | End users of the hosted site |
| Change cadence | Frequent, iterative | Deliberate, released when a dev feature is proven |

### Rule 1 — New features land in the development version first

Every new feature, algorithm, or behaviour change is implemented and validated
in the Python-side development tree (`index.html` + `dev/` tooling) before it
is considered for production. Nothing goes straight to C++.

### Rule 2 — The C++ production version mirrors proven dev behaviour

The C++ version in `cpp/` reimplements the *validated* logic of the dev
version. It is not a place for experiments. A feature is eligible for the C++
port only when:

1. it is implemented and passing its checks in the dev version,
2. its behaviour is described in `PURPOSE.md` or this file, and
3. a test fixture exists that exercises it (in `dev/`).

### Rule 3 — Parity is enforced by shared test fixtures

Both versions are tested against the same STL fixtures and the same expected
results. The dev suite (`dev/test_viewer.py`) is the reference; the C++ build
has its own test harness (`cpp/test/`) that must produce identical verdicts on
the same inputs. Divergence between the two is a bug in whichever drifted.

### Rule 4 — Minimalism is a hard constraint on both versions

Neither version may gain: a backend service, an account system, a build-step
dependency for end users, or a UI control that is not self-explanatory. The
user's machine performs all computation in both versions. See `PURPOSE.md`.

### Rule 5 — The dev version is the source of truth for behaviour

If the two versions disagree about what the program *does* (not performance),
the dev version wins and the C++ version is corrected — unless the dev version
is found to be wrong, in which case both are fixed together and this file is
amended.

## Repository layout

```
index.html            dev version: the viewer (actively developed)
lib/                  vendored three.js (dev + production share these)
dev/                  Python tooling: checks, test suite, fixtures
cpp/                  production version: C++ sources + build + tests
  src/                C++ implementation
  test/               C++ test harness and fixtures
  build/              compiled output (WASM + JS glue), gitignored artefacts
GOVERNANCE.md         this file
PURPOSE.md            what the tool is for and why
README.md             usage and deployment
```

## Promotion workflow

1. **Design** — describe the feature and its acceptance criteria in a commit
   message or issue. Criteria must be testable.
2. **Dev implementation** — implement in `index.html`; add/extend checks in
   `dev/`. All dev tests must pass.
3. **Document** — update `PURPOSE.md` (user-visible behaviour) and this file
   if the governance-relevant structure changed.
4. **Port** — reimplement in `cpp/src/`; add the C++ test harness case using
   the same fixture and expected verdict.
5. **Parity check** — run both suites; verdicts must match exactly.
6. **Release** — build `cpp/` to optimized WASM, commit the artifacts under
   `lib/wasm/`, and deploy the production static site. Heavy computation must
   use the C++ production path; the JavaScript analyzer is retained only for
   the initial demo and legacy-browser fallback. The dev version keeps evolving;
   the production version is frozen at the last promoted commit until the next
   release.

## What is *not* governed

- Vendored `lib/` files are upstream three.js; they are patched only for the
  local import path and otherwise untouched.
- `.gitignore`, `.gitattributes`, and CI configuration follow normal practice.

## Enforcement

Changes that violate this file should be rejected in review. The most common
violations to watch for:

- A feature appearing only in `cpp/` (skipped the dev stage).
- A C++ change with no corresponding dev-stage test fixture.
- New runtime dependencies appearing in either version.
- Server-side computation creeping in (the site must stay static).