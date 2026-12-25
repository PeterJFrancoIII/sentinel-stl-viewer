"""Functional test suite for the STL viewer.

Drives a headless Edge (via the DevTools protocol) against the live page and
asserts on real behaviour: rendering, camera framing, all four shading modes,
colour changes, edge overlay, grid/auto-rotate toggles, view presets, fit/reset,
clipping planes, interactive measurement, print metrics, demo geometry
correctness, loading an STL via the file picker (including the ?file= path),
mesh-health reports, JSON inspection-report export, arrow-key nudges, the copy
dimensions button, related-project links, localStorage preference persistence,
and a complete offline reload.

Usage:
  1. Ensure the server is running:  python -m http.server 8000
  2. python test_viewer.py

Exits 0 if every test passes, 1 otherwise.
"""
import asyncio
import json
import math
import os
import shutil
import subprocess
import sys
import time
import urllib.request

import websockets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reference_health

# The health summary contains U+2713/U+2717; force UTF-8 so piping the output
# through a cp1252 console does not crash the run.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
BASE = "http://127.0.0.1:8000"
HERE = os.path.dirname(os.path.abspath(__file__))
SITE_ROOT = os.path.dirname(HERE)  # the deployed site (index.html + lib/)
PROFILE_DIR = os.path.join(HERE, ".edge-test-profile")
DEBUG_PORT = 9333

PASS, FAIL = 0, 0
failures = []


def check(name, ok, detail=""):
    global PASS, FAIL
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {name}" + (f"  ({detail})" if detail else ""))
    if ok:
        PASS += 1
    else:
        FAIL += 1
        failures.append(name)


# ---------------------------------------------------------------------------
# Minimal DevTools client
# ---------------------------------------------------------------------------
class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.next_id = 0
        self.pending = {}

    @classmethod
    async def connect(cls, url):
        ws = await websockets.connect(url, max_size=32 * 1024 * 1024)
        return cls(ws)

    async def send(self, method, **params):
        self.next_id += 1
        mid = self.next_id
        future = asyncio.get_running_loop().create_future()
        self.pending[mid] = future
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        try:
            msg = await asyncio.wait_for(future, timeout=15)
        except asyncio.TimeoutError:
            raise RuntimeError(f"{method} timed out")
        if "error" in msg:
            raise RuntimeError(f"{method}: {msg['error']}")
        return msg.get("result", {})

    async def evaluate(self, expression, await_promise=False):
        r = await self.send(
            "Runtime.evaluate",
            expression=expression,
            returnByValue=True,
            awaitPromise=await_promise,
        )
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("text", "eval error"))
        return r.get("result", {}).get("value")

    async def eval_js(self, expression):
        """Evaluate `expression` (a function expression) in the page and
        return its result as JSON. The function is invoked immediately."""
        r = await self.send(
            "Runtime.evaluate",
            expression=f"JSON.stringify(({expression})())",
            returnByValue=True,
        )
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise RuntimeError(
                d.get("exception", {}).get("description")
                or d.get("text", "eval error")
                or json.dumps(d)
            )
        raw = r.get("result", {}).get("value")
        return json.loads(raw) if raw else None

    async def screenshot(self, path):
        r = await self.send("Page.captureScreenshot", format="png")
        import base64
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(r["data"]))
        return path


async def wait_for_server(timeout=10):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            opener.open(BASE + "/index.html", timeout=2).read(16)
            return True
        except Exception:
            await asyncio.sleep(0.3)
    return False


async def main():
    if not await wait_for_server():
        print(f"Server not reachable at {BASE}. Start it with: python -m http.server 8000")
        return 1

    # Launch headless Edge with a temp profile and a fixed debug port.
    proc = subprocess.Popen([
        EDGE,
        "--headless=new",
        "--remote-debugging-port=%d" % DEBUG_PORT,
        "--user-data-dir=%s" % PROFILE_DIR,
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-gpu",
        "--enable-unsafe-swiftshader",
        "--window-size=1280,800",
        "about:blank",
    ])

    # Wait for the DevTools endpoint.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    targets = None
    for _ in range(40):
        try:
            with opener.open(f"http://127.0.0.1:{DEBUG_PORT}/json/list", timeout=2) as r:
                targets = json.loads(r.read())
            break
        except Exception:
            await asyncio.sleep(0.25)
    if targets is None:
        proc.kill()
        print("Edge DevTools endpoint never came up.")
        return 1

    page = next((t for t in targets if t["type"] == "page"), None)
    if page is None:
        proc.kill()
        print("No page target found.")
        return 1

    cdp = await CDP.connect(page["webSocketDebuggerUrl"])

    # Capture console errors and unhandled exceptions for the final check.
    page_errors = []

    # The persistent test profile caches index.html between runs; a fresh
    # profile dir (deleted before each run) keeps us on current source.
    # NOTE: Network.enable stalls in this environment, so it is not used.

    async def pump_events():
        try:
            async for raw in cdp.ws:
                msg = json.loads(raw)
                if "id" in msg and "method" not in msg:
                    fut = cdp.pending.pop(msg["id"], None)
                    if fut is not None and not fut.done():
                        fut.set_result(msg)
                    continue
                method = msg.get("method", "")
                if method == "Runtime.exceptionThrown":
                    d = msg["params"]["exceptionDetails"]
                    page_errors.append(d.get("exception", {}).get("description")
                                       or d.get("text", "error"))
                elif method == "Runtime.consoleAPICalled":
                    if msg["params"]["type"] == "error":
                        args = msg["params"].get("args", [])
                        text = " ".join(a.get("value", a.get("description", ""))
                                        for a in args)
                        page_errors.append(text)
                elif method == "Log.entryAdded":
                    e = msg["params"]["entry"]
                    if e.get("level") == "error":
                        page_errors.append(e.get("text", ""))
        except Exception:
            pass

    # The pump must own ws.recv() from the very first message onward.
    pump = asyncio.create_task(pump_events())

    try:
        await cdp.send("Page.enable")
        await cdp.send("Runtime.enable")
        await cdp.send("Log.enable")
        await run_tests(cdp, page_errors)
    finally:
        pump.cancel()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    print(f"\n{PASS} passed, {FAIL} failed")
    if failures:
        print("Failed: " + ", ".join(failures))
    return 1 if FAIL else 0


async def run_tests(cdp, page_errors):
    # ------------------------------------------------------------------
    # 0. Start from a deterministic state: clear any preferences persisted
    #    by a previous run, then reload so the page boots with defaults.
    # ------------------------------------------------------------------
    await cdp.send("Page.navigate", url=BASE + "/index.html")
    for _ in range(40):
        await asyncio.sleep(0.25)
        if await cdp.evaluate("typeof window.__viewer !== 'undefined'"):
            break
    await cdp.evaluate("localStorage.clear()")
    await cdp.send("Page.navigate", url=BASE + "/index.html")
    for _ in range(40):
        await asyncio.sleep(0.25)
        if await cdp.evaluate("typeof window.__viewer !== 'undefined'"):
            break
    await asyncio.sleep(0.6)

    # ------------------------------------------------------------------
    # 1. Page loads, canvas exists, demo model renders
    # ------------------------------------------------------------------

    # The title is deployment-specific (the hosted build is branded
    # "Sentinel STL Viewer ..."), so assert it mentions the app rather than
    # pinning one exact string.
    title = await cdp.evaluate("document.title")
    check("page loads with correct title",
          "stl viewer" in title.lower(), title)

    has_canvas = await cdp.evaluate("!!document.querySelector('#viewport canvas')")
    check("WebGL canvas is present", has_canvas)

    webgl_ok = await cdp.evaluate(
        "(() => { const c = document.querySelector('#viewport canvas');"
        " return !!(c.getContext('webgl2') || c.getContext('webgl')); })()"
    )
    check("canvas has a live WebGL context", webgl_ok)
    check("disabled edge overlay is created lazily",
          await cdp.eval_js("() => __viewer.edgeLines === null"))
    await asyncio.sleep(0.5)
    idle_frames = await cdp.evaluate("""
        (async () => {
          const start = __viewer.renderFrame;
          await new Promise((resolve) => setTimeout(resolve, 250));
          return __viewer.renderFrame - start;
        })()
    """, await_promise=True)
    check("idle viewer does not redraw continuously", idle_frames == 0,
          f"{idle_frames} redundant frames")

    # The demo cube must be reported in the stats panel.
    stats = await cdp.evaluate("document.getElementById('stats').textContent")
    check("demo model stats shown", "demo: cube" in stats, stats.strip()[:60])
    tri = await cdp.evaluate("document.getElementById('stats').textContent")
    check("demo triangle count is 12", "12" in tri)

    related = await cdp.eval_js("""() => Array.from(
        document.querySelectorAll('#sentinelProjects a'), a => a.href)""")
    expected_projects = {
        "https://sentineldefensetechnologies.co.za/",
        "https://pool.sentineldefensetechnologies.co.za/",
        "https://exchange.sentineldefensetechnologies.co.za/",
        "https://github.com/PeterJFrancoIII/sentinel-stl-viewer",
        "https://github.com/PeterJFrancoIII/Sentinel-Node-Wallet-XBT-BTCB2",
    }
    check("verified Sentinel project links are present",
          isinstance(related, list) and expected_projects.issubset(set(related)),
          str(related))

    demo_report = await cdp.eval_js("() => __viewer.lastReport")
    check("demo inspection report is available",
          isinstance(demo_report, dict) and demo_report.get("model", {}).get("name") == "demo: cube"
          and demo_report.get("dimensions", {}).get("x") == 100
          and abs(demo_report.get("printMetrics", {}).get("volume", 0) - 1000000) < 1e-6
          and demo_report.get("printMetrics", {}).get("surfaceArea") == 60000,
          str(demo_report))

    worker_probe = await cdp.evaluate("""
        (async () => {
          const response = await fetch('/dev/test_cube.stl');
          const buffer = await response.arrayBuffer();
          const worker = new Worker('./lib/stl-worker.js', { type: 'module' });
          const result = await new Promise((resolve) => {
            worker.onmessage = (event) => resolve(event.data);
            worker.onerror = (event) => resolve({ error: event.message });
            worker.postMessage({ id: 1, name: 'probe.stl', buffer }, [buffer]);
          });
          worker.terminate();
          return { error: result.error || null,
                   triangles: result.report?.triangles || null,
                   vertices: result.positions?.length || 0 };
        })()
    """, await_promise=True)
    check("C++ WASM worker parses STL in the background",
          worker_probe and worker_probe.get("triangles") == 12
          and worker_probe.get("vertices") == 108, str(worker_probe))

    # Capture the real browser download through the DevTools protocol.
    download_dir = os.path.join(HERE, ".shots", "downloads")
    os.makedirs(download_dir, exist_ok=True)
    await cdp.send("Browser.setDownloadBehavior", behavior="allow", downloadPath=download_dir, eventsEnabled=True)
    await cdp.evaluate("document.getElementById('reportBtn').click()")
    downloaded_report = None
    for _ in range(30):
        await asyncio.sleep(0.1)
        files = [f for f in os.listdir(download_dir) if f.endswith(".json")]
        if files:
            with open(os.path.join(download_dir, files[0]), encoding="utf-8") as fh:
                downloaded_report = json.load(fh)
            break
    check("inspection report downloads as valid local JSON",
          downloaded_report == demo_report, str(downloaded_report)[:160])
    for name in os.listdir(download_dir):
        if name.endswith((".json", ".crdownload")):
            os.remove(os.path.join(download_dir, name))

    # ------------------------------------------------------------------
    # 2. Rendering actually produces a non-empty frame
    # ------------------------------------------------------------------
    shot_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".shots")
    os.makedirs(shot_dir, exist_ok=True)
    shot1 = await cdp.screenshot(os.path.join(shot_dir, "01-initial.png"))
    size = os.path.getsize(shot1)
    check("initial screenshot captured", size > 5000, f"{size} bytes")

    # Pixel sanity: the frame must contain model pixels (not just background).
    # We sample via an in-page readback of the canvas.
    nonbg = await cdp.evaluate("""
        (() => {
          const c = document.querySelector('#viewport canvas');
          const gl = c.getContext('webgl2') || c.getContext('webgl');
          const w = 200, h = 150;
          const px = new Uint8Array(w * h * 4);
          gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
          let n = 0;
          for (let i = 0; i < px.length; i += 4) {
            // background is 0x16181d = (22,24,29); model is lighter
            if (px[i] > 40 || px[i+1] > 40 || px[i+2] > 45) n++;
          }
          return n;
        })()
    """)
    # The sample is a 200x150 corner of a ~980x800 canvas; the fitted cube
    # covers a modest fraction of it, so require a meaningful but not huge count.
    check("rendered frame contains model pixels", nonbg > 100, f"{nonbg} lit pixels in sample")

    # ------------------------------------------------------------------
    # 3. Camera controls: orbit, zoom, pan change the view
    # ------------------------------------------------------------------
    # Exact camera state is read through the window.__viewer test hook.
    async def cam_state():
        return await cdp.eval_js(
            "() => ({ pos: __viewer.camera.position.toArray(),"
            " tgt: __viewer.controls.target.toArray() })"
        )

    async def drag(dx, dy, button="left", steps=8):
        b = {"left": "left", "right": "right"}[button]
        # The 300px side panel means the canvas centre is not the window centre.
        rect = await cdp.eval_js(
            "() => { const r = document.querySelector('#viewport canvas')"
            ".getBoundingClientRect(); return [r.x + r.width/2, r.y + r.height/2]; }"
        )
        x, y = rect[0], rect[1]
        buttons = 1 if button == "left" else 2  # CDP bitfield: L=1, R=2
        await cdp.send("Input.dispatchMouseEvent", type="mousePressed",
                       x=x, y=y, button=b, buttons=buttons, clickCount=1)
        for i in range(1, steps + 1):
            await cdp.send("Input.dispatchMouseEvent", type="mouseMoved",
                           x=x + dx * i / steps, y=y + dy * i / steps,
                           button=b, buttons=buttons)
        await cdp.send("Input.dispatchMouseEvent", type="mouseReleased",
                       x=x + dx, y=y + dy, button=b, buttons=0, clickCount=1)

    async def lit_pixel_count():
        return await cdp.evaluate("""
            (() => {
              const c = document.querySelector('#viewport canvas');
              const gl = c.getContext('webgl2') || c.getContext('webgl');
              const w = 200, h = 150;
              const px = new Uint8Array(w * h * 4);
              gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
              let n = 0;
              for (let i = 0; i < px.length; i += 4)
                if (px[i] > 40 || px[i+1] > 40 || px[i+2] > 45) n++;
              return n;
            })()
        """)

    before = await cam_state()
    await drag(160, 80)          # orbit
    await asyncio.sleep(0.8)
    after_orbit = await cam_state()
    moved = max(abs(a - b) for a, b in zip(before["pos"], after_orbit["pos"]))
    check("orbit drag rotates the camera", moved > 0.5,
          f"camera moved {moved:.2f} units")

    # Zoom via wheel.
    await cdp.send("Input.dispatchMouseEvent", type="mouseWheel",
                   x=640, y=400, deltaX=0, deltaY=-240)
    await asyncio.sleep(0.8)
    after_zoom = await cam_state()
    import math
    dist_before = math.dist(after_orbit["pos"], after_orbit["tgt"])
    dist_after = math.dist(after_zoom["pos"], after_zoom["tgt"])
    check("wheel zoom moves the camera", abs(dist_after - dist_before) > 0.5,
          f"distance {dist_before:.1f} -> {dist_after:.1f}")

    # Pan via right-drag.
    await drag(90, 0, button="right")
    await asyncio.sleep(0.8)
    after_pan = await cam_state()
    tgt_moved = math.dist(after_zoom["tgt"], after_pan["tgt"])
    check("right-drag pan moves the target", tgt_moved > 0.5,
          f"target moved {tgt_moved:.2f} units")

    # The view must still contain the model after all that.
    check("model still visible after camera moves", (await lit_pixel_count()) > 0)

    # ------------------------------------------------------------------
    # 4. Shading modes
    # ------------------------------------------------------------------
    async def set_select(id_, value):
        await cdp.evaluate(
            f"(() => {{ const s = document.getElementById('{id_}');"
            f" s.value = '{value}'; s.dispatchEvent(new Event('change')); }})()"
        )
        await asyncio.sleep(0.4)

    for mode in ("matcap", "wireframe", "points", "solid"):
        await set_select("materialMode", mode)
        state = await cdp.eval_js(
            "() => ({ meshMat: __viewer.mesh.material.type,"
            " meshVis: __viewer.mesh.visible,"
            " ptVis: __viewer.pointCloud.visible,"
            " ptMat: __viewer.pointCloud.material.type,"
            " shown: __viewer.mesh.visible ? __viewer.mesh.material.type"
            "        : __viewer.pointCloud.material.type })"
        )
        expected = {"solid": "MeshStandardMaterial",
                    "matcap": "MeshMatcapMaterial",
                    "wireframe": "MeshBasicMaterial",
                    "points": "PointsMaterial"}[mode]
        ok = (state["shown"] == expected
              and state["meshVis"] == (mode != "points")
              and state["ptVis"] == (mode == "points"))
        check(f"shading mode '{mode}' shows the right object", ok, str(state))
        check(f"shading mode '{mode}' renders", (await lit_pixel_count()) > 0)

    # ------------------------------------------------------------------
    # 5. Colour picker changes the rendered colour
    # ------------------------------------------------------------------
    def sample_dom_color():
        return cdp.evaluate("""
            (() => {
              const c = document.querySelector('#viewport canvas');
              const gl = c.getContext('webgl2') || c.getContext('webgl');
              const px = new Uint8Array(4);
              gl.readPixels(Math.floor(c.width/2), Math.floor(c.height/2), 1, 1,
                            gl.RGBA, gl.UNSIGNED_BYTE, px);
              return [px[0], px[1], px[2]];
            })()
        """)

    await cdp.evaluate("""
        (() => { const p = document.getElementById('colorPicker');
                 p.value = '#ff0000'; p.dispatchEvent(new Event('input')); })()
    """)
    await asyncio.sleep(0.4)
    red_center = await sample_dom_color()
    check("colour picker tints the model red", red_center[0] > red_center[2] + 20,
          f"center pixel {red_center}")

    await cdp.evaluate("""
        (() => { const p = document.getElementById('colorPicker');
                 p.value = '#8fa8c8'; p.dispatchEvent(new Event('input')); })()
    """)
    await asyncio.sleep(0.3)

    # ------------------------------------------------------------------
    # 6. Edge overlay, grid toggle, auto-rotate
    # ------------------------------------------------------------------
    await cdp.evaluate("""
        (() => { const t = document.getElementById('edgesToggle');
                 t.checked = true; t.dispatchEvent(new Event('change')); })()
    """)
    await asyncio.sleep(0.4)
    n_edges = await lit_pixel_count()
    check("edge overlay renders", n_edges > 0, f"{n_edges} lit pixels")
    check("enabled edge overlay is built on demand",
          await cdp.eval_js("() => !!(__viewer.edgeLines && __viewer.edgeLines.geometry.attributes.position)"))
    reused_edges = await cdp.evaluate("""
        (() => {
          const before = __viewer.edgeLines.geometry;
          const toggle = document.getElementById('edgesToggle');
          toggle.checked = false; toggle.dispatchEvent(new Event('change'));
          toggle.checked = true; toggle.dispatchEvent(new Event('change'));
          return __viewer.edgeLines.geometry === before;
        })()
    """)
    check("edge overlay geometry is reused until the model changes", reused_edges)
    await cdp.evaluate("""
        (() => { const t = document.getElementById('edgesToggle');
                 t.checked = false; t.dispatchEvent(new Event('change')); })()
    """)

    grid_before = await lit_pixel_count()
    await cdp.evaluate("""
        (() => { const t = document.getElementById('gridToggle');
                 t.checked = false; t.dispatchEvent(new Event('change')); })()
    """)
    await asyncio.sleep(0.4)
    grid_after = await lit_pixel_count()
    check("grid toggle changes the frame", grid_before != grid_after,
          f"{grid_before} -> {grid_after}")
    await cdp.evaluate("""
        (() => { const t = document.getElementById('gridToggle');
                 t.checked = true; t.dispatchEvent(new Event('change')); })()
    """)

    rot_before = await cdp.eval_js("() => __viewer.controls.autoRotate")
    await cdp.evaluate("""
        (() => { const t = document.getElementById('rotateToggle');
                 t.checked = true; t.dispatchEvent(new Event('change')); })()
    """)
    await asyncio.sleep(1.2)
    rot_after = await cdp.eval_js("() => __viewer.controls.autoRotate")
    check("auto-rotate toggle engages", rot_before != rot_after, str(rot_after))
    # and actually animates the camera
    p1 = await cdp.eval_js("() => __viewer.camera.position.toArray()")
    await asyncio.sleep(0.8)
    p2 = await cdp.eval_js("() => __viewer.camera.position.toArray()")
    check("auto-rotate animates the camera", math.dist(p1, p2) > 0.05,
          f"moved {math.dist(p1, p2):.3f}")
    await cdp.evaluate("""
        (() => { const t = document.getElementById('rotateToggle');
                 t.checked = false; t.dispatchEvent(new Event('change')); })()
    """)

    # Count lit pixels over the WHOLE canvas. The corner-sampling helper is
    # too fragile for axis-aligned views where the model may not overlap it.
    async def full_lit_count():
        return await cdp.evaluate("""
            (() => {
              const c = document.querySelector('#viewport canvas');
              const gl = c.getContext('webgl2') || c.getContext('webgl');
              const px = new Uint8Array(c.width * c.height * 4);
              gl.readPixels(0, 0, c.width, c.height, gl.RGBA, gl.UNSIGNED_BYTE, px);
              let n = 0;
              for (let i = 0; i < px.length; i += 4)
                if (px[i] > 40 || px[i+1] > 40 || px[i+2] > 45) n++;
              return n;
            })()
        """)

    # ------------------------------------------------------------------
    # 7. View presets + fit + reset
    # ------------------------------------------------------------------
    # Re-fit first so the model is guaranteed on-screen; presets preserve the
    # current camera distance, so a previously panned-away camera would push
    # the model out of frame and make the check meaningless.
    await cdp.evaluate("document.getElementById('fitBtn').click()")
    await asyncio.sleep(1.0)

    for preset in ("front", "top", "iso"):
        await cdp.evaluate(
            f"(() => {{ const s = document.getElementById('viewPreset');"
            f" s.value = '{preset}'; s.dispatchEvent(new Event('change')); }})()"
        )
        await asyncio.sleep(1.0)
        n = await full_lit_count()
        check(f"view preset '{preset}' keeps model visible", n > 0, f"{n} lit pixels")

    await cdp.evaluate("document.getElementById('fitBtn').click()")
    await asyncio.sleep(0.8)
    check("fit-to-screen button works", (await lit_pixel_count()) > 0)

    await cdp.evaluate("document.getElementById('resetBtn').click()")
    await asyncio.sleep(0.8)
    check("reset button works", (await lit_pixel_count()) > 0)

    # ------------------------------------------------------------------
    # 8. Keyboard shortcuts
    # ------------------------------------------------------------------
    # CDP needs the physical key code for non-character keys like arrows;
    # 'text' is invalid there, so only pass it for printable keys.
    KEY_CODES = {"ArrowLeft": 37, "ArrowRight": 39, "ArrowUp": 38,
                 "ArrowDown": 40}

    async def key(k):
        params = {"type": "keyDown", "key": k}
        if k in KEY_CODES:
            params["code"] = {37: "ArrowLeft", 39: "ArrowRight",
                              38: "ArrowUp", 40: "ArrowDown"}[KEY_CODES[k]]
            params["windowsVirtualKeyCode"] = KEY_CODES[k]
            params["nativeVirtualKeyCode"] = KEY_CODES[k]
        else:
            params["text"] = k
        await cdp.send("Input.dispatchKeyEvent", **params)
        up = {"type": "keyUp", "key": k}
        if k in KEY_CODES:
            up["code"] = params["code"]
            up["windowsVirtualKeyCode"] = KEY_CODES[k]
            up["nativeVirtualKeyCode"] = KEY_CODES[k]
        await cdp.send("Input.dispatchKeyEvent", **up)
        await asyncio.sleep(0.4)

    mode_before = await cdp.evaluate("document.getElementById('materialMode').value")
    await key("w")
    mode_after = await cdp.evaluate("document.getElementById('materialMode').value")
    check("'W' toggles wireframe", mode_before != mode_after,
          f"{mode_before} -> {mode_after}")
    await key("w")  # back to solid

    rot_before = await cdp.evaluate("document.getElementById('rotateToggle').checked")
    await key(" ")
    rot_after = await cdp.evaluate("document.getElementById('rotateToggle').checked")
    check("'Space' toggles auto-rotate", rot_before != rot_after)
    await key(" ")

    await key("f")
    await asyncio.sleep(0.8)
    check("'F' fit works", (await lit_pixel_count()) > 0)

    # ------------------------------------------------------------------
    # 9. Clipping planes
    # ------------------------------------------------------------------
    # Face the cut side so removing half the model is visible.
    await cdp.evaluate("""
        (() => { const s = document.getElementById('viewPreset');
                 s.value = 'right'; s.dispatchEvent(new Event('change')); })()
    """)
    await asyncio.sleep(1.0)

    planes_before = await cdp.eval_js("() => __viewer.clipPlanes.map(p => p.constant)")
    clip_full = await full_lit_count()
    await cdp.evaluate("""
        (() => { const t = document.getElementById('clipToggle');
                 t.checked = true; t.dispatchEvent(new Event('change'));
                 const x = document.getElementById('clipX');
                 x.value = '0'; x.dispatchEvent(new Event('input')); })()
    """)
    await asyncio.sleep(0.6)
    planes_after = await cdp.eval_js("() => __viewer.clipPlanes.map(p => p.constant)")
    clip_cut = await full_lit_count()
    check("clipping slider updates plane constants",
          planes_before[0] != planes_after[0], f"{planes_before} -> {planes_after}")
    check("clipping plane at X=0 removes geometry", clip_cut < clip_full,
          f"{clip_full} -> {clip_cut} lit pixels")

    await cdp.evaluate("""
        (() => { const x = document.getElementById('clipX');
                 x.value = '60'; x.dispatchEvent(new Event('input'));
                 const t = document.getElementById('clipToggle');
                 t.checked = false; t.dispatchEvent(new Event('change')); })()
    """)
    await asyncio.sleep(0.4)

    # ------------------------------------------------------------------
    # 10. Load an STL through the file picker (binary + ASCII)
    # ------------------------------------------------------------------
    # Write a small binary STL (a tetrahedron) into the site root so the
    # in-page fetch below can reach it over HTTP.
    import struct
    tetra = os.path.join(SITE_ROOT, ".tetra.stl")
    tris = [
        ((0, 0, 0), (10, 0, 0), (0, 10, 0)),
        ((0, 0, 0), (0, 0, 10), (10, 0, 0)),
        ((0, 0, 0), (0, 10, 0), (0, 0, 10)),
        ((10, 0, 0), (0, 10, 0), (0, 0, 10)),
    ]
    with open(tetra, "wb") as fh:
        # Binary STL layout: 80-byte header, uint32 triangle count, then one
        # 50-byte record per triangle (normal, 3 vertices, uint16 attr count).
        fh.write(b"test tetrahedron".ljust(80, b"\0"))
        fh.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            u = tuple(b[i] - a[i] for i in range(3))
            v = tuple(c[i] - a[i] for i in range(3))
            n = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
            m = sum(t*t for t in n) ** 0.5
            n = tuple(t/m for t in n)
            fh.write(struct.pack("<12fH", *n, *a, *b, *c, 0))

    # The ?file= test below loads test_cube.stl from the site root; copy it
    # there from dev/ so the deployed folder stays free of test fixtures.
    shutil.copyfile(os.path.join(HERE, "test_cube.stl"),
                    os.path.join(SITE_ROOT, "test_cube.stl"))

    # First, prove the loader itself parses a binary STL correctly by running
    # it on the file's bytes in-page (this isolates parse from file I/O).
    parse_result = await cdp.evaluate("""
        (async () => {
          const resp = await fetch('/.tetra.stl');
          const buf = await resp.arrayBuffer();
          const mod = await import('./lib/STLLoader.js');
          const loader = new mod.STLLoader();
          const geo = loader.parse(buf);
          return { bytes: buf.byteLength,
                   tris: geo.attributes.position.count / 3 };
        })()
    """, await_promise=True)
    check("binary STL parses to 4 triangles",
          isinstance(parse_result, dict) and parse_result.get("tris") == 4,
          str(parse_result))

    # Now drive the real file-picker path via CDP.
    doc = await cdp.send("DOM.getDocument")
    node = await cdp.send("DOM.querySelector", nodeId=doc["root"]["nodeId"],
                          selector="#fileInput")
    await cdp.send("DOM.setFileInputFiles",
                   nodeId=node["nodeId"], files=[tetra])
    # setFileInputFiles does not always fire 'change' in headless; call the
    # handler directly with the same File object the input would hold.
    await cdp.evaluate("""
        (() => { const i = document.getElementById('fileInput');
                 if (i.files && i.files.length) {
                   i.dispatchEvent(new Event('change'));
                 } })()
    """)
    await asyncio.sleep(1.5)

    stats2 = await cdp.evaluate("document.getElementById('stats').textContent")
    check("STL loads via file picker", ".tetra.stl" in stats2, stats2.strip()[:70])
    check("tetrahedron reported as 4 triangles", "4" in stats2)
    check("tetrahedron size reported in model units", "10" in stats2,
          stats2.strip()[:80])
    check("tetrahedron renders", (await lit_pixel_count()) > 0)
    engine_state = await cdp.eval_js("() => __viewer.loadState")
    check("production file loads use C++ WASM worker",
          engine_state["engine"] == "cpp-wasm-worker" and not engine_state["pending"],
          str(engine_state))

    shot2 = await cdp.screenshot(os.path.join(shot_dir, "02-tetra.png"))
    check("tetrahedron screenshot captured", os.path.getsize(shot2) > 5000)

    # ------------------------------------------------------------------
    # 11. ?file= query-string loading (ASCII STL)
    # ------------------------------------------------------------------
    await cdp.send("Page.navigate",
                   url=BASE + "/index.html?file=test_cube.stl")
    await asyncio.sleep(2.0)
    stats3 = await cdp.evaluate("document.getElementById('stats').textContent")
    check("?file= loads ASCII STL", "test_cube.stl" in stats3, stats3.strip()[:70])
    check("test cube reported as 12 triangles", "12" in stats3)
    check("test cube renders", (await lit_pixel_count()) > 0)

    shot3 = await cdp.screenshot(os.path.join(shot_dir, "03-test-cube.png"))
    check("test cube screenshot captured", os.path.getsize(shot3) > 5000)

    # ------------------------------------------------------------------
    # 12. Resize handling
    # ------------------------------------------------------------------
    await cdp.send("Emulation.setDeviceMetricsOverride",
                   width=800, height=600, deviceScaleFactor=1, mobile=False)
    await asyncio.sleep(0.6)
    canvas_size = await cdp.evaluate("""
        (() => { const c = document.querySelector('#viewport canvas');
                 return [c.width, c.height]; })()
    """)
    check("canvas resizes with viewport", canvas_size[0] > 0 and canvas_size[1] > 0,
          str(canvas_size))

    # ------------------------------------------------------------------
    # 13. Mesh health report
    # ------------------------------------------------------------------
    # The demo cube is healthy: every check green, no listed problems.
    h_demo = await cdp.eval_js("() => __viewer.lastHealth")
    check("demo cube analysed (12 triangles)",
          isinstance(h_demo, dict) and h_demo.get("triangles") == 12,
          str(h_demo))
    check("demo cube reported watertight",
          h_demo is not None and h_demo.get("watertight") is True)
    ok_demo = await cdp.evaluate(
        "document.getElementById('healthSummary').className")
    txt_demo = await cdp.evaluate(
        "document.getElementById('healthSummary').textContent")
    check("demo health summary styled 'ok' and says watertight",
          "ok" in ok_demo and "watertight" in txt_demo.lower(),
          f"class={ok_demo!r} text={txt_demo!r}")

    # The broken cube fixture (binary STL, generated by make_broken_stl.py):
    # 13 triangles — a hole (boundary edges), one duplicate, one degenerate.
    # Expected counts come from dev/reference_health.py (the Python mirror of
    # the in-page analyzer); load the fixture and assert identical verdicts.
    expected_broken = reference_health.health_of(os.path.join(HERE, "broken_cube.stl"))
    broken = os.path.join(SITE_ROOT, "broken_cube.stl")
    shutil.copyfile(os.path.join(HERE, "broken_cube.stl"), broken)
    doc = await cdp.send("DOM.getDocument")
    node = await cdp.send("DOM.querySelector", nodeId=doc["root"]["nodeId"],
                          selector="#fileInput")
    await cdp.send("DOM.setFileInputFiles",
                   nodeId=node["nodeId"], files=[broken])
    await cdp.evaluate("""
        (() => { const i = document.getElementById('fileInput');
                 if (i.files && i.files.length)
                   i.dispatchEvent(new Event('change')); })()
    """)
    await asyncio.sleep(1.5)

    h_broken = await cdp.eval_js("() => __viewer.lastHealth")
    same = (isinstance(h_broken, dict)
            and all(h_broken.get(k) == v for k, v in expected_broken.items()))
    check("broken cube: JS health matches the Python reference",
          same, f"js={h_broken} ref={expected_broken}")
    check("broken cube reported 13 triangles",
          isinstance(h_broken, dict) and h_broken.get("triangles") == 13)
    check("broken cube flagged as NOT watertight",
          h_broken is not None and h_broken.get("watertight") is False)
    broken_report = await cdp.eval_js("() => __viewer.lastReport")
    expected_broken_report = {
        "format": "sentinel-stl-inspection-report",
        "version": 1,
        "model": {"name": "broken_cube.stl", "units": "model units (STL does not store units)"},
        "dimensions": {"x": 20.0, "y": 20.0, "z": 20.0, "units": "model units"},
        "triangles": expected_broken["triangles"],
        "meshHealth": {k: expected_broken[k] for k in (
            "watertight", "boundaryEdges", "nonManifoldEdges", "duplicateTriangles",
            "degenerateTriangles", "flippedTriangles", "noNormals")},
        "printMetrics": {
            "reliable": False, "volume": None, "surfaceArea": None,
            "units": "model units",
            "reason": "Print metrics require a watertight, consistently wound mesh without duplicate triangles.",
        },
    }
    check("broken fixture JSON report matches the shared reference",
          broken_report == expected_broken_report,
          f"js={broken_report} expected={expected_broken_report}")
    bad_cls = await cdp.evaluate(
        "document.getElementById('healthSummary').className")
    check("broken health summary styled 'bad'", "bad" in bad_cls, bad_cls)
    detail = await cdp.evaluate("document.getElementById('healthDetail').textContent")
    for label in ("boundary", "duplicate", "degenerate"):
        check(f"broken health detail lists '{label}'", label in detail.lower(),
              detail[:80])

    # A healthy STL loaded through the real picker must also show 'ok'.
    await cdp.send("DOM.setFileInputFiles",
                   nodeId=node["nodeId"],
                   files=[os.path.join(SITE_ROOT, "test_cube.stl")])
    await cdp.evaluate("""
        (() => { const i = document.getElementById('fileInput');
                 if (i.files && i.files.length)
                   i.dispatchEvent(new Event('change')); })()
    """)
    await asyncio.sleep(1.5)
    h_cube = await cdp.eval_js("() => __viewer.lastHealth")
    check("test cube reported healthy",
          isinstance(h_cube, dict) and h_cube.get("watertight") is True,
          str(h_cube))
    ok_cls = await cdp.evaluate(
        "document.getElementById('healthSummary').className")
    check("test cube health summary styled 'ok'", "ok" in ok_cls, ok_cls)

    expected_cube = reference_health.metrics_of(os.path.join(HERE, "test_cube.stl"))
    metrics_cube = await cdp.eval_js("() => __viewer.lastMetrics")
    metrics_match = (isinstance(metrics_cube, dict)
                     and metrics_cube.get("reliable") is True
                     and math.isclose(metrics_cube.get("volume", 0), 8000, abs_tol=1e-6)
                     and math.isclose(metrics_cube.get("surfaceArea", 0), 2400, abs_tol=1e-6))
    check("cube print metrics match the reference",
          metrics_match and all(math.isclose(metrics_cube[k], expected_cube[k], abs_tol=1e-6)
                                for k in ("volume", "surfaceArea")),
          f"js={metrics_cube} ref={expected_cube}")
    cube_metrics_text = await cdp.evaluate("document.getElementById('metrics').textContent")
    check("cube metrics are visible in model units",
          "8,000" in cube_metrics_text and "2,400" in cube_metrics_text
          and "units" in cube_metrics_text, cube_metrics_text[:100])

    expected_broken_metrics = reference_health.metrics_of(os.path.join(HERE, "broken_cube.stl"))
    # Reload the broken fixture and verify that raw sums never become a misleading
    # print result when the mesh is defective.
    await cdp.send("DOM.setFileInputFiles",
                   nodeId=node["nodeId"], files=[broken])
    await cdp.evaluate("""
        (() => { const i = document.getElementById('fileInput');
                 if (i.files && i.files.length)
                   i.dispatchEvent(new Event('change')); })()
    """)
    await asyncio.sleep(1.5)
    broken_metrics = await cdp.eval_js("() => __viewer.lastMetrics")
    check("broken cube print metrics are marked unreliable",
          isinstance(broken_metrics, dict) and broken_metrics.get("reliable") is False
          and math.isclose(broken_metrics.get("volume", 0), expected_broken_metrics["volume"], abs_tol=1e-6)
          and broken_metrics.get("units") == "model units"
          and bool(broken_metrics.get("reason"))
          and "unavailable" in (await cdp.evaluate("document.getElementById('metrics').textContent")).lower(),
          str(broken_metrics))

    inconsistent_path = os.path.join(HERE, "inconsistent_cube.stl")
    # Keep the fixture available to the static HTTP server only for this test.
    inconsistent_copy = os.path.join(SITE_ROOT, "inconsistent_cube.stl")
    shutil.copyfile(inconsistent_path, inconsistent_copy)
    await cdp.send("Page.navigate", url=BASE + "/index.html?file=inconsistent_cube.stl")
    await asyncio.sleep(2.0)
    inconsistent_health = await cdp.eval_js("() => __viewer.lastHealth")
    inconsistent_metrics = await cdp.eval_js("() => __viewer.lastMetrics")
    check("inconsistently wound closed mesh marks print metrics unreliable",
          isinstance(inconsistent_health, dict) and inconsistent_health.get("watertight") is True
          and isinstance(inconsistent_metrics, dict) and inconsistent_metrics.get("reliable") is False,
          f"health={inconsistent_health} metrics={inconsistent_metrics}")
    os.remove(inconsistent_copy)

    # Reload the healthy cube for deterministic picking tests. resetView() makes
    # the camera framing synchronous, unlike the animated fit used on file load.
    await cdp.send("Page.navigate", url=BASE + "/index.html?file=test_cube.stl")
    await asyncio.sleep(2.0)
    await cdp.evaluate("document.getElementById('resetBtn').click()")
    await asyncio.sleep(0.5)
    await cdp.evaluate("""
        (() => { const t = document.getElementById('measureToggle');
                 t.checked = true; t.dispatchEvent(new Event('change')); })()
    """)
    first_pick = await cdp.eval_js("() => __viewer.pickMeasurement(0, 0)")
    second_pick = await cdp.eval_js("() => __viewer.pickMeasurement(0.15, 0.1)")
    measured = await cdp.eval_js("() => ({"
        " points: __viewer.measurement.map(p => p.toArray()),"
        " result: document.getElementById('measureResult').textContent,"
        " lineCount: __viewer.scene.children.filter(o => o.isLineSegments && o.renderOrder === 10).length,"
        " pointCount: __viewer.scene.children.filter(o => o.isPoints && o.renderOrder === 11).length })"
    )
    check("measurement picks two points on the model",
          first_pick and second_pick and measured and len(measured["points"]) == 2,
          str(measured))
    if measured and len(measured["points"]) == 2:
        distance = math.dist(*measured["points"]) / (await cdp.eval_js("() => __viewer.modelScale"))
        check("measurement displays distance in original model units",
              "Distance:" in measured["result"] and "model units" in measured["result"]
              and distance > 0, f"distance={distance}")
    else:
        check("measurement displays distance in original model units", False, "missing picks")
    check("measurement creates line and point overlays",
          measured is not None and measured["lineCount"] == 1 and measured["pointCount"] == 1,
          str(measured))
    await cdp.evaluate("document.getElementById('clearMeasureBtn').click()")
    cleared = await cdp.eval_js("() => ({ points: __viewer.measurement.length,"
        " lines: __viewer.scene.children.filter(o => o.isLineSegments && o.renderOrder === 10).length,"
        " result: document.getElementById('measureResult').textContent })")
    check("clear measurement removes points and overlay",
          cleared["points"] == 0 and cleared["lines"] == 0
          and "Click two points" in cleared["result"], str(cleared))

    # A real pointer drag must orbit without accidentally adding a measurement.
    before_drag = await cam_state()
    await drag(120, 60)
    await asyncio.sleep(0.8)
    after_drag = await cam_state()
    drag_points = await cdp.eval_js("() => __viewer.measurement.length")
    check("measurement mode still orbits on drag",
          math.dist(before_drag["pos"], after_drag["pos"]) > 0.5 and drag_points == 0,
          f"points={drag_points}")
    rect = await cdp.eval_js(
        "() => { const r = document.querySelector('#viewport canvas').getBoundingClientRect();"
        " return [r.x + r.width/2, r.y + r.height/2]; }"
    )
    await cdp.send("Input.dispatchMouseEvent", type="mousePressed",
                   x=rect[0], y=rect[1], button="left", buttons=1, clickCount=1)
    await cdp.send("Input.dispatchMouseEvent", type="mouseReleased",
                   x=rect[0], y=rect[1], button="left", buttons=0, clickCount=1)
    await asyncio.sleep(0.4)
    real_click_points = await cdp.eval_js("() => __viewer.measurement.length")
    check("stationary pointer click picks a measurement point", real_click_points == 1,
          f"points={real_click_points}")
    await cdp.evaluate("document.getElementById('clearMeasureBtn').click()")

    # ------------------------------------------------------------------
    # 14. Arrow-key rotation nudges
    # ------------------------------------------------------------------
    await cdp.evaluate("document.getElementById('fitBtn').click()")
    await asyncio.sleep(0.6)
    nudge_before = await cam_state()
    await key("ArrowLeft")
    nudge_after = await cam_state()
    nudge_move = math.dist(nudge_before["pos"], nudge_after["pos"])
    check("ArrowLeft nudges the camera",
          nudge_move > 1e-6, f"moved {nudge_move:.4f} units")
    # A nudge orbits but must not change the orbit distance (pure rotation).
    d0 = math.dist(nudge_before["pos"], nudge_before["tgt"])
    d1 = math.dist(nudge_after["pos"], nudge_after["tgt"])
    check("nudge preserves the orbit radius", abs(d1 - d0) < 1e-3,
          f"{d0:.4f} -> {d1:.4f}")

    # ------------------------------------------------------------------
    # 15. Copy dimensions button
    # ------------------------------------------------------------------
    # Clipboard access is unreliable headlessly; the fallback path (hidden
    # textarea + execCommand) still fires the toast, so assert on the toast.
    await cdp.evaluate("document.getElementById('copyDimsBtn').click()")
    await asyncio.sleep(0.5)
    toast = await cdp.evaluate("""
        (() => { const t = document.getElementById('toast');
                 return { text: t.textContent, shown: t.classList.contains('show') }; })()
    """)
    check("copy dimensions shows a toast with the size",
          toast["shown"] and "Dimensions copied" in toast["text"],
          str(toast))

    # ------------------------------------------------------------------
    # 16. localStorage preferences survive a reload
    # ------------------------------------------------------------------
    await cdp.evaluate("""
        (() => { const s = document.getElementById('materialMode');
                 s.value = 'wireframe'; s.dispatchEvent(new Event('change'));
                 const g = document.getElementById('gridToggle');
                 g.checked = false; g.dispatchEvent(new Event('change'));
                 const t = document.getElementById('edgesToggle');
                 t.checked = true; t.dispatchEvent(new Event('change'));
                 const r = document.getElementById('rotateSpeed');
                 r.value = '7'; r.dispatchEvent(new Event('input'));
                 const p = document.getElementById('colorPicker');
                 p.value = '#ff0000'; p.dispatchEvent(new Event('input'));
                 return localStorage.getItem('sentinel-stl-viewer.prefs.v1'); })()
    """)
    saved = await cdp.evaluate(
        "localStorage.getItem('sentinel-stl-viewer.prefs.v1')")
    check("preferences written to localStorage",
          bool(saved) and "wireframe" in saved, str(saved)[:80])

    await cdp.send("Page.navigate", url=BASE + "/index.html")
    for _ in range(40):
        await asyncio.sleep(0.25)
        if await cdp.evaluate("typeof window.__viewer !== 'undefined'"):
            break
    await asyncio.sleep(1.0)
    restored = await cdp.eval_js(
        "() => ({ mode: __viewer.mesh.material.type,"
        " grid: __viewer.grid.visible,"
        " edges: !!(__viewer.edgeLines && __viewer.edgeLines.visible),"
        " speed: __viewer.controls.autoRotateSpeed })"
    )
    check("shading preference restored after reload",
          restored["mode"] == "MeshBasicMaterial", str(restored))
    check("grid toggle restored after reload", restored["grid"] is False)
    check("edges toggle restored after reload", restored["edges"] is True)
    check("rotate speed restored after reload",
          abs(restored["speed"] - 7.0) < 1e-6, str(restored["speed"]))

    # Clean up the stored preferences so other runs start from defaults.
    await cdp.evaluate("localStorage.removeItem('sentinel-stl-viewer.prefs.v1')")
    await cdp.evaluate("""
        (() => { const s = document.getElementById('materialMode');
                 s.value = 'solid'; s.dispatchEvent(new Event('change'));
                 const g = document.getElementById('gridToggle');
                 g.checked = true; g.dispatchEvent(new Event('change'));
                 const t = document.getElementById('edgesToggle');
                 t.checked = false; t.dispatchEvent(new Event('change'));
                 const r = document.getElementById('rotateSpeed');
                 r.value = '4'; r.dispatchEvent(new Event('input'));
                 const p = document.getElementById('colorPicker');
                 p.value = '#8fa8c8'; p.dispatchEvent(new Event('input')); })()
    """)

    # ------------------------------------------------------------------
    # 17. Offline reload of the complete cached application
    # ------------------------------------------------------------------
    await cdp.send("Page.navigate", url=BASE + "/index.html")
    for _ in range(40):
        await asyncio.sleep(0.25)
        if await cdp.evaluate("typeof window.__viewer !== 'undefined'"):
            break
    offline_ready = await cdp.evaluate("""
        (async () => {
          const registration = await navigator.serviceWorker.ready;
          await new Promise((resolve) => {
            if (navigator.serviceWorker.controller) resolve();
            else navigator.serviceWorker.addEventListener('controllerchange', resolve, { once: true });
          });
          const cache = await caches.open('sentinel-stl-viewer-v2');
          return { active: !!registration.active, controlled: !!navigator.serviceWorker.controller,
                   requests: (await cache.keys()).length };
        })()
    """, await_promise=True)
    check("service worker activates and controls the viewer",
          offline_ready and offline_ready["active"] and offline_ready["controlled"],
          str(offline_ready))
    check("offline shell caches every required application artifact",
          offline_ready and offline_ready["requests"] >= 17, str(offline_ready))

    await cdp.send("Network.enable")
    await cdp.send("Network.emulateNetworkConditions",
                   offline=True, latency=0, downloadThroughput=0, uploadThroughput=0)
    await cdp.send("Page.reload", ignoreCache=True)
    for _ in range(80):
        await asyncio.sleep(0.25)
        if await cdp.evaluate("typeof window.__viewer !== 'undefined'"):
            break
    await asyncio.sleep(0.5)
    offline = await cdp.eval_js("""() => ({
        viewer: !!window.__viewer, controlled: !!navigator.serviceWorker.controller,
        canvas: !!document.querySelector('#viewport canvas'),
        triangles: window.__viewer?.lastReport?.triangles,
    })""")
    check("complete viewer reloads while offline",
          offline and offline["viewer"] and offline["controlled"] and offline["canvas"]
          and offline["triangles"] == 12, str(offline))
    await cdp.send("Network.emulateNetworkConditions",
                   offline=False, latency=0, downloadThroughput=-1, uploadThroughput=-1)

    # ------------------------------------------------------------------
    # 18. No console errors during the whole session
    # ------------------------------------------------------------------
    # The browser auto-requests /favicon.ico, which this static server does not
    # serve; that 404 is environmental, not an application error.
    real_errors = [e for e in page_errors if "favicon" not in e.lower()]
    check("no console errors or unhandled exceptions",
          len(real_errors) == 0, "; ".join(real_errors[:3]) or "clean")

    # ------------------------------------------------------------------
    # 19. Tidy up test fixtures copied into the site root
    # ------------------------------------------------------------------
    for fixture in (".tetra.stl", "test_cube.stl", "broken_cube.stl", "inconsistent_cube.stl"):
        path = os.path.join(SITE_ROOT, fixture)
        if os.path.isfile(path):
            os.remove(path)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))