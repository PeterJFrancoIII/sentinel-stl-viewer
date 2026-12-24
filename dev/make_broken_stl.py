"""Generate a deliberately BROKEN STL for testing mesh-health detection.

The fixture is a cube with one triangle removed, which leaves:
  - 2 boundary edges (the hole)          -> not watertight
  - 1 degenerate-ish check passes
  - everything else clean

Run:  python make_broken_stl.py
Writes broken_cube.stl next to this script (in dev/, gitignored at runtime
when copied to the site root by the test suite).
"""
import struct

S = 10.0

corners = [
    (-S, -S, -S), (S, -S, -S), (-S, S, -S), (S, S, -S),
    (-S, -S, S), (S, -S, S), (-S, S, S), (S, S, S),
]


def c(x, y, z):
    return corners[x * 4 + y * 2 + z]


FACES = [
    (c(1, 0, 0), c(1, 0, 1), c(1, 1, 1), c(1, 1, 0)),  # +x
    (c(0, 0, 0), c(0, 1, 0), c(0, 1, 1), c(0, 0, 1)),  # -x
    (c(0, 1, 0), c(1, 1, 0), c(1, 1, 1), c(0, 1, 1)),  # +y
    (c(0, 0, 0), c(0, 0, 1), c(1, 0, 1), c(1, 0, 0)),  # -y
    (c(0, 0, 1), c(0, 1, 1), c(1, 1, 1), c(1, 0, 1)),  # +z
    (c(0, 0, 0), c(1, 0, 0), c(1, 1, 0), c(0, 1, 0)),  # -z
]


def cross(u, w):
    return (u[1] * w[2] - u[2] * w[1],
            u[2] * w[0] - u[0] * w[2],
            u[0] * w[1] - u[1] * w[0])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def normal(a, b, cc):
    n = cross(sub(b, a), sub(cc, a))
    m = sum(t * t for t in n) ** 0.5
    return tuple(t / m for t in n) if m else (0.0, 0.0, 0.0)


def main():
    tris = []
    for a, b, cc, d in FACES:
        tris.append((a, b, cc))
        tris.append((a, cc, d))

    # Remove ONE triangle (the second half of the +x face) to open a hole.
    removed = tris.pop(1)
    assert removed is not None

    # Add a duplicate of another triangle to exercise duplicate detection.
    tris.append(tris[0])

    # Add a degenerate (zero-area) triangle: three identical vertices.
    tris.append((c(0, 0, 0), c(0, 0, 0), c(1, 0, 0)))

    with open("broken_cube.stl", "wb") as fh:
        fh.write(b"broken test cube".ljust(80, b"\0"))
        fh.write(struct.pack("<I", len(tris)))
        for a, b, cc in tris:
            n = normal(a, b, cc)
            fh.write(struct.pack("<12fH", *n, *a, *b, *cc, 0))

    print(f"broken_cube.stl: {len(tris)} triangles "
          f"(1 removed -> hole, 1 duplicate, 1 degenerate)")


if __name__ == "__main__":
    main()