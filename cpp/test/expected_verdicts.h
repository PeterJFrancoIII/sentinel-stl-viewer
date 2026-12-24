// expected_verdicts.h — shared expected results for the parity harness.
//
// These are the verdicts computed by dev/reference_health.py (the Python
// mirror of the dev version's analyzer) for the fixtures in dev/. They are
// also asserted independently by dev/test_viewer.py against the live browser,
// so a divergence anywhere in the chain shows up as a failure.
//
// Regenerate with:  python dev/reference_health.py dev/test_cube.stl dev/broken_cube.stl
#pragma once

#include "../src/mesh_health.h"

#include <cstdint>
#include <string>
#include <unordered_map>

namespace sentinel_test {

struct Expected {
    uint64_t triangles;
    bool watertight;
    uint64_t boundary_edges;
    uint64_t non_manifold_edges;
    uint64_t duplicate_triangles;
    uint64_t degenerate_triangles;
    uint64_t flipped_triangles;
    bool no_normals;
};

// Fixture file name -> expected verdict. Unknown fixtures get nullptr.
inline const Expected* expected_for(const std::string& base_name) {
    static const std::unordered_map<std::string, Expected> table = {
        // dev/test_cube.stl — closed ASCII cube, 12 triangles.
        {"test_cube.stl", {12, true, 0, 0, 0, 0, 0, false}},
        // dev/broken_cube.stl — binary cube with a hole (2 boundary edges),
        // 3 non-manifold edges around the hole, plus 1 duplicate and
        // 1 degenerate triangle appended. 13 triangles.
        {"broken_cube.stl", {13, false, 2, 3, 1, 1, 0, false}},
        // cpp/test/flipped_probe.stl — two triangles whose stored normals
        // disagree with their winding (flipped), left open (not watertight).
        {"flipped_probe.stl", {2, false, 4, 0, 0, 0, 2, false}},
    };
    auto it = table.find(base_name);
    return it == table.end() ? nullptr : &it->second;
}

} // namespace sentinel_test

// Defined in namespace sentinel so argument-dependent lookup finds it at
// the call site (MeshHealth's associated namespace).
namespace sentinel {

inline bool operator==(const MeshHealth& h, const sentinel_test::Expected& e) {
    return h.triangles == e.triangles
        && h.watertight == e.watertight
        && h.boundary_edges == e.boundary_edges
        && h.non_manifold_edges == e.non_manifold_edges
        && h.duplicate_triangles == e.duplicate_triangles
        && h.degenerate_triangles == e.degenerate_triangles
        && h.flipped_triangles == e.flipped_triangles
        && h.no_normals == e.no_normals;
}

} // namespace sentinel