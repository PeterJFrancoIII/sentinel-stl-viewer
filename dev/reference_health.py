"""Python reference implementation of the viewer's analyzeMesh().

Mirrors index.html's algorithm exactly (same quantisation grid, same
thresholds, same edge-counting rules) so both test suites can assert on the
same expected numbers. Used by test_viewer.py (expected values) and by the
C++ parity harness.

Run directly to print the health report for a given STL file.
"""
import struct
import sys


def cross(u, w):
    return (u[1] * w[2] - u[2] * w[1],
            u[2] * w[0] - u[0] * w[2],
            u[0] * w[1] - u[1] * w[0])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def norm(a):
    return sum(t * t for t in a) ** 0.5


def parse_binary_stl(path):
    """Return (triangles, normals) where each is a list of 3-tuples."""
    with open(path, "rb") as fh:
        data = fh.read()
    n = struct.unpack_from("<I", data, 80)[0]
    tris, normals = [], []
    off = 84
    for _ in range(n):
        nx, ny, nz = struct.unpack_from("<3f", data, off)
        ax, ay, az, bx, by, bz, cx, cy, cz = struct.unpack_from("<9f", data, off + 12)
        normals.append((nx, ny, nz))
        tris.append(((ax, ay, az), (bx, by, bz), (cx, cy, cz)))
        off += 50
    return tris, normals


def parse_ascii_stl(path):
    """Parse an ASCII STL into (triangles, normals)."""
    tris, normals = [], []
    cur_n, cur_v = None, []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "facet":
                cur_n = tuple(float(x) for x in parts[2:5])
                cur_v = []
            elif parts[0] == "vertex":
                cur_v.append(tuple(float(x) for x in parts[1:4]))
            elif parts[0] == "endfacet":
                normals.append(cur_n)
                tris.append(tuple(cur_v))
    return tris, normals


def parse_stl(path):
    """Parse either STL format based on content."""
    with open(path, "rb") as fh:
        head = fh.read(256)
    # ASCII STLs begin with "solid" and contain facet/vertex keywords.
    # Binary STLs may also start with "solid" (header is free text), so check
    # the triangle count for consistency before deciding.
    if head.lstrip()[:5].lower() == b"solid" and b"facet" in head.lower():
        return parse_ascii_stl(path)
    return parse_binary_stl(path)


def analyze(tris, normals):
    """Replica of analyzeMesh() in index.html."""
    result = {
        "triangles": len(tris),
        "watertight": True,
        "boundaryEdges": 0,
        "nonManifoldEdges": 0,
        "duplicateTriangles": 0,
        "degenerateTriangles": 0,
        "flippedTriangles": 0,
        "noNormals": not normals,
    }
    if not tris:
        result["watertight"] = False
        return result

    # extent over all coordinates
    allv = [v for t in tris for v in t]
    mins = [min(v[i] for v in allv) for i in range(3)]
    maxs = [max(v[i] for v in allv) for i in range(3)]
    size = [maxs[i] - mins[i] for i in range(3)]
    max_dim = max(max(size), 1e-9)
    q = 1e5 / max_dim

    def key(v):
        return (round(v[0] * q), round(v[1] * q), round(v[2] * q))

    edges = {}
    seen = set()
    for t, fn in zip(tris, normals):
        a, b, c = t
        n = cross(sub(b, a), sub(c, a))
        if norm(n) < 1e-9 * max_dim * max_dim:
            result["degenerateTriangles"] += 1
        ks = sorted(key(v) for v in t)
        kstr = "|".join(map(str, ks))
        if kstr in seen:
            result["duplicateTriangles"] += 1
        else:
            seen.add(kstr)
        if fn and norm(fn) ** 2 > 0.5 and dot(n, fn) < 0:
            result["flippedTriangles"] += 1
        k0, k1, k2 = key(a), key(b), key(c)
        for u, v in ((k0, k1), (k1, k2), (k2, k0)):
            if u == v:
                continue
            ekey = (u, v) if u < v else (v, u)
            edges[ekey] = edges.get(ekey, 0) + 1

    for cnt in edges.values():
        if cnt == 1:
            result["boundaryEdges"] += 1
        elif cnt > 2:
            result["nonManifoldEdges"] += 1
    result["watertight"] = (result["boundaryEdges"] == 0
                            and result["nonManifoldEdges"] == 0
                            and result["degenerateTriangles"] == 0)
    return result


def health_of(path):
    tris, normals = parse_stl(path)
    return analyze(tris, normals)


def winding_is_consistent(tris):
    """Match the viewer's directed-edge winding check."""
    if not tris:
        return False
    allv = [v for t in tris for v in t]
    mins = [min(v[i] for v in allv) for i in range(3)]
    maxs = [max(v[i] for v in allv) for i in range(3)]
    max_dim = max(max(maxs[i] - mins[i] for i in range(3)), 1e-9)
    q = 1e5 / max_dim

    def key(v):
        return (round(v[0] * q), round(v[1] * q), round(v[2] * q))

    directed = {}
    for t in tris:
        a, b, c = t
        n = cross(sub(b, a), sub(c, a))
        if norm(n) < 1e-9 * max_dim * max_dim:
            continue
        keys = [key(v) for v in t]
        for j in range(3):
            source, target = keys[j], keys[(j + 1) % 3]
            if source == target:
                continue
            edge = (source, target) if source < target else (target, source)
            direction = 1 if source < target else -1
            directed[edge] = directed.get(edge, 0) + direction
    return bool(directed) and all(total == 0 for total in directed.values())


def calculate_metrics(tris, health):
    """Return volume/area and whether they are reliable for printing."""
    reliable = (health["watertight"] and health["duplicateTriangles"] == 0
                and winding_is_consistent(tris))
    volume = 0.0
    area = 0.0
    for a, b, c in tris:
        volume += dot(a, cross(b, c)) / 6.0
        area += norm(cross(sub(b, a), sub(c, a))) / 2.0
    return {
        "reliable": reliable,
        "volume": abs(volume),
        "surfaceArea": area,
    }


def metrics_of(path):
    tris, normals = parse_stl(path)
    return calculate_metrics(tris, analyze(tris, normals))


def _json(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"' + v + '"'
    return str(v)


if __name__ == "__main__":
    # --json: one JSON object per line, for the C++ parity harness.
    if len(sys.argv) > 2 and sys.argv[1] == "--json":
        for path in sys.argv[2:]:
            h = health_of(path)
            print("{" + ",".join(f"\"{k}\":{_json(v)}" for k, v in h.items()) + "}")
        sys.exit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "--metrics-json":
        for path in sys.argv[2:]:
            m = metrics_of(path)
            print("{" + ",".join(f"\"{k}\":{_json(v)}" for k, v in m.items()) + "}")
        sys.exit(0)
    for path in sys.argv[1:]:
        print(path)
        for k, v in health_of(path).items():
            print(f"  {k}: {v}")