// mesh_health.h — production mesh-health analysis for the STL viewer.
//
// C++ port of analyzeMesh() in index.html (the dev version is the source of
// truth per GOVERNANCE.md Rule 5). Same algorithm, same quantisation grid,
// same thresholds — the two must agree on every shared test fixture.
//
// No external dependencies: standard library only. Compiled to WASM with
// Emscripten for the hosted build; compiled natively by the parity harness.
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace sentinel {

// One triangle of a parsed mesh. Vertices are raw model-space coordinates
// (the STL file's own units); normals are the facet normals stored in the
// file, or {0,0,0} when the STL ships none.
struct Triangle {
    float ax, ay, az;
    float bx, by, bz;
    float cx, cy, cz;
    float nx, ny, nz;
    bool has_normal = true;
};

// The verdict produced by analyze_mesh(). Field names and semantics match
// the JavaScript object returned by analyzeMesh() exactly.
struct MeshHealth {
    uint64_t triangles = 0;
    bool watertight = true;
    uint64_t boundary_edges = 0;       // edges used by exactly 1 triangle (holes)
    uint64_t non_manifold_edges = 0;   // edges used by 3+ triangles
    uint64_t duplicate_triangles = 0;
    uint64_t degenerate_triangles = 0; // zero-area (repeated/collinear vertices)
    uint64_t flipped_triangles = 0;    // winding disagrees with stored normal
    bool no_normals = true;            // file shipped no facet normals
};

// Volume and surface area in the STL's original model units. The values are
// calculated even for defective meshes, but `reliable` is false until the
// mesh is watertight, has no duplicate triangles, and has consistent winding.
struct MeshMetrics {
    bool reliable = false;
    double volume = 0.0;
    double surface_area = 0.0;
    std::string reason;
};

// Render-ready, non-indexed geometry in the STL's original coordinates.
struct MeshBuffers {
    std::vector<float> positions;
    std::vector<float> normals;
    bool has_normals = false;
};

// The local JSON export mirrors makeInspectionReport() in the dev version.
// Dimensions are in the STL's original units; print values are omitted by the
// serializer when the metrics are unreliable.
struct InspectionReport {
    std::string model_name;
    std::array<double, 3> dimensions = {0.0, 0.0, 0.0};
    MeshHealth health;
    MeshMetrics metrics;
};

// Parse STL bytes in memory (binary or ASCII, auto-detected).
bool parse_stl_bytes(const void* data, size_t size, std::vector<Triangle>& out,
                     std::string& error);

// Parse an STL file (binary or ASCII, auto-detected). Returns false and
// leaves `error` set on I/O or format problems.
bool load_stl(const std::string& path, std::vector<Triangle>& out,
              std::string& error);

// Analyse a parsed mesh. Pure computation: no I/O, no allocation surprises
// beyond the hash map; O(n) in triangle count.
MeshHealth analyze_mesh(const std::vector<Triangle>& triangles);

// Calculate print metrics using the same reliability rules as the dev UI.
MeshMetrics calculate_metrics(const std::vector<Triangle>& triangles,
                              const MeshHealth& health);

// Convenience: load + analyse in one call.
MeshHealth inspect_stl(const std::string& path, std::string& error);
MeshMetrics inspect_metrics(const std::string& path, std::string& error);

// Serialise health and metrics reports for parity comparison against the
// Python reference (dev/reference_health.py).
// Raw metrics used by the viewer test/state hook. Public JSON reports expose
// null values when print metrics are unreliable.
std::string metrics_json(const MeshMetrics& m);

std::string to_json(const MeshHealth& h);
std::string to_json(const MeshMetrics& m);

MeshBuffers make_mesh_buffers(const std::vector<Triangle>& triangles);

InspectionReport make_inspection_report(const std::string& model_name,
                                        const std::vector<Triangle>& triangles,
                                        const MeshHealth& health,
                                        const MeshMetrics& metrics);
std::string to_json(const InspectionReport& report);

} // namespace sentinel