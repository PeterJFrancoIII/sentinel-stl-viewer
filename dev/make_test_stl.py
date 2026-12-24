"""Generate a small, valid ASCII STL (a closed cube) for smoke-testing the viewer.

Run:  python make_test_stl.py
Writes test_cube.stl next to this script.
"""
import struct
from collections import Counter

S = 10.0  # half-size, so the cube is 20 units across

# corners[i*4 + j*2 + k] -> (x, y, z)
corners = [
    (-S, -S, -S), (S, -S, -S), (-S, S, -S), (S, S, -S),
    (-S, -S, S), (S, -S, S), (-S, S, S), (S, S, S),
]
# index helper: (x, y, z) each 0 or 1
def c(x, y, z):
    return corners[x * 4 + y * 2 + z]

# Each face: 4 corners in counter-clockwise order as seen from outside.
FACES = [
    (c(1, 0, 0), c(1, 0, 1), c(1, 1, 1), c(1, 1, 0)),  # +x
    (c(0, 0, 0), c(0, 1, 0), c(0, 1, 1), c(0, 0, 1)),  # -x
    (c(0, 1, 0), c(1, 1, 0), c(1, 1, 1), c(0, 1, 1)),  # +y
    (c(0, 0, 0), c(0, 0, 1), c(1, 0, 1), c(1, 0, 0)),  # -y
    (c(0, 0, 1), c(0, 1, 1), c(1, 1, 1), c(1, 0, 1)),  # +z
    (c(0, 0, 0), c(1, 0, 0), c(1, 1, 0), c(0, 1, 0)),  # -z
]


def cross(u, w):
    return (
        u[1] * w[2] - u[2] * w[1],
        u[2] * w[0] - u[0] * w[2],
        u[0] * w[1] - u[1] * w[0],
    )


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def normal(a, b, cc):
    n = cross(sub(b, a), sub(cc, a))
    mag = sum(t * t for t in n) ** 0.5
    if mag == 0:
        raise ValueError("degenerate triangle")
    return tuple(t / mag for t in n)


def triangles():
    """Split each quad into two triangles."""
    for a, b, cc, d in FACES:
        yield (a, b, cc)
        yield (a, cc, d)


def main():
    tris = list(triangles())

    # --- self-checks: watertight, outward winding, correct volume ---
    edges = Counter()
    for a, b, cc in tris:
        for u, v in ((a, b), (b, cc), (cc, a)):
            edges[tuple(sorted((u, v)))] += 1
    bad = [e for e, n in edges.items() if n != 2]
    assert not bad, f"{len(bad)} non-manifold edges"

    volume = 0.0
    for a, b, cc in tris:
        volume += (
            a[0] * (b[1] * cc[2] - b[2] * cc[1])
            - a[1] * (b[0] * cc[2] - b[2] * cc[0])
            + a[2] * (b[0] * cc[1] - b[1] * cc[0])
        ) / 6.0
    expected = (2 * S) ** 3
    assert abs(volume - expected) < 1e-6, f"volume {volume} != {expected}"

    # --- write ASCII STL ---
    out = ["solid test_cube\n"]
    for a, b, cc in tris:
        n = normal(a, b, cc)
        out.append(
            "  facet normal %.6f %.6f %.6f\n    outer loop\n"
            "      vertex %.6f %.6f %.6f\n"
            "      vertex %.6f %.6f %.6f\n"
            "      vertex %.6f %.6f %.6f\n    endloop\n  endfacet\n"
            % (
                n[0], n[1], n[2],
                a[0], a[1], a[2],
                b[0], b[1], b[2],
                cc[0], cc[1], cc[2],
            )
        )
    out.append("endsolid test_cube\n")

    with open("test_cube.stl", "w", encoding="ascii") as fh:
        fh.write("".join(out))

    print(f"test_cube.stl: {len(tris)} triangles, watertight, volume {volume:.0f}")
    # also confirm the binary reader path would work on a binary variant
    assert struct.calcsize("<12fH") == 50


if __name__ == "__main__":
    main()