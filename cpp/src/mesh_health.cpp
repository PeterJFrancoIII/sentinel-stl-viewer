// mesh_health.cpp — production implementation. Mirrors index.html's
// analyzeMesh(): quantise vertices to a relative grid, count edge usage,
// detect holes / non-manifold edges / duplicates / degenerates / flips.
#include "mesh_health.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <limits>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace sentinel {
namespace {

std::string json_string(const std::string& value);

// A quantised vertex key. Grid scale is relative to the model's own extent,
// exactly like the JS version (q = 1e5 / maxDim).
struct VertexKey {
    int64_t x, y, z;
    bool operator==(const VertexKey& o) const {
        return x == o.x && y == o.y && z == o.z;
    }
};

struct VertexKeyHash {
    std::size_t operator()(const VertexKey& k) const {
        // FNV-1a over the three coordinates; cheap and well-distributed.
        std::size_t h = static_cast<std::size_t>(1469598103934665603ull);
        auto mix = [&h](int64_t v) {
            unsigned char bytes[8];
            std::memcpy(bytes, &v, 8);
            for (unsigned char b : bytes) {
                h ^= b;
                h *= static_cast<std::size_t>(1099511628211ull);
            }
        };
        mix(k.x); mix(k.y); mix(k.z);
        return h;
    }
};

struct EdgeKey {
    VertexKey a, b; // sorted so (u,v) and (v,u) hash alike
    bool operator==(const EdgeKey& o) const {
        return a == o.a && b == o.b;
    }
};

struct EdgeKeyHash {
    std::size_t operator()(const EdgeKey& e) const {
        return VertexKeyHash{}(e.a) * 31 + VertexKeyHash{}(e.b);
    }
};

struct TriKey {
    // Three quantised corners, sorted — duplicates in any winding match.
    VertexKey v[3];
    bool operator==(const TriKey& o) const {
        return v[0] == o.v[0] && v[1] == o.v[1] && v[2] == o.v[2];
    }
};

struct TriKeyHash {
    std::size_t operator()(const TriKey& t) const {
        return VertexKeyHash{}(t.v[0]) * 31 * 31
             + VertexKeyHash{}(t.v[1]) * 31
             + VertexKeyHash{}(t.v[2]);
    }
};

std::array<float, 3> sub(const float* a, const float* b) {
    return {a[0] - b[0], a[1] - b[1], a[2] - b[2]};
}

std::array<float, 3> cross(const std::array<float, 3>& u,
                           const std::array<float, 3>& w) {
    return {u[1] * w[2] - u[2] * w[1],
            u[2] * w[0] - u[0] * w[2],
            u[0] * w[1] - u[1] * w[0]};
}

float dot(const std::array<float, 3>& a, const std::array<float, 3>& b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

float length(const std::array<float, 3>& a) {
    return std::sqrt(dot(a, a));
}

bool looks_ascii(const unsigned char* data, size_t size) {
    // Binary STLs start with an 80-byte header that may say "solid", so the
    // ASCII check looks for the facet/vertex keywords in the first block.
    // A binary STL's triangle count (bytes 80-83) must also be consistent
    // with the file size, or the file is not a well-formed binary STL.
    const size_t n = std::min<size_t>(size, 512);
    std::string head;
    head.reserve(n);
    for (size_t i = 0; i < n; ++i) {
      head.push_back(static_cast<char>(std::tolower(data[i])));
    }

    if (head.find("facet") == std::string::npos
        || head.find("vertex") == std::string::npos) {
        return false;
    }
    if (size >= 84) {
        const unsigned char* p = data;
        const uint64_t count = static_cast<uint64_t>(p[80])
                             | (static_cast<uint64_t>(p[81]) << 8)
                             | (static_cast<uint64_t>(p[82]) << 16)
                             | (static_cast<uint64_t>(p[83]) << 24);
        // A plausible binary STL holds exactly 84 + 50*count bytes.
        if (size == 84 + count * 50) return false;
    }
    return true;
}

bool parse_ascii(const std::string& data, std::vector<Triangle>& out) {
    std::istringstream in(data);
    std::string line;
    bool in_facet = false;
    Triangle cur;
    int vertex_i = 0;
    while (std::getline(in, line)) {
        std::istringstream ls(line);
        std::string word;
        ls >> word;
        if (word == "facet") {
            // Token layout: "facet" "normal" <nx> <ny> <nz>
            std::string kw;
            ls >> kw; // the literal word "normal"
            float n[3];
            ls >> n[0] >> n[1] >> n[2];
            cur = Triangle{};
            cur.nx = n[0]; cur.ny = n[1]; cur.nz = n[2];
            in_facet = true;
            vertex_i = 0;
        } else if (word == "vertex" && in_facet) {
            float p[3];
            ls >> p[0] >> p[1] >> p[2];
            float* dst = vertex_i == 0 ? &cur.ax
                        : vertex_i == 1 ? &cur.bx : &cur.cx;
            dst[0] = p[0]; dst[1] = p[1]; dst[2] = p[2];
            ++vertex_i;
        } else if (word == "endfacet") {
            out.push_back(cur);
            in_facet = false;
        }
    }
    return !out.empty();
}

bool parse_binary(const unsigned char* data, size_t size, std::vector<Triangle>& out) {
    if (size < 84) return false;
    const unsigned char* p = data;
    auto u32 = [&](size_t off) {
        return static_cast<uint32_t>(p[off])
             | (static_cast<uint32_t>(p[off + 1]) << 8)
             | (static_cast<uint32_t>(p[off + 2]) << 16)
             | (static_cast<uint32_t>(p[off + 3]) << 24);
    };
    auto f32 = [&](size_t off) {
        float f;
        std::memcpy(&f, p + off, 4);
        return f;
    };
    const uint64_t count = u32(80);
    // Check the count before allocating so malformed headers cannot exhaust
    // memory. Exact-size files remain accepted, including standard STL files.
    if (count > (size - 84) / 50) return false;
    out.resize(count);
    for (uint64_t i = 0; i < count; ++i) {
        const size_t off = 84 + i * 50;
        Triangle& t = out[i];
        t.nx = f32(off); t.ny = f32(off + 4); t.nz = f32(off + 8);
        t.ax = f32(off + 12); t.ay = f32(off + 16); t.az = f32(off + 20);
        t.bx = f32(off + 24); t.by = f32(off + 28); t.bz = f32(off + 32);
        t.cx = f32(off + 36); t.cy = f32(off + 40); t.cz = f32(off + 44);
    }
    return true;
}

struct MeshBounds {
    float min[3] = {std::numeric_limits<float>::max(),
                    std::numeric_limits<float>::max(),
                    std::numeric_limits<float>::max()};
    float max[3] = {-std::numeric_limits<float>::max(),
                    -std::numeric_limits<float>::max(),
                    -std::numeric_limits<float>::max()};
};

void include_triangle(MeshBounds& bounds, const Triangle& t) {
    const float pts[9] = {t.ax, t.ay, t.az, t.bx, t.by, t.bz,
                          t.cx, t.cy, t.cz};
    for (int i = 0; i < 3; ++i) {
        for (int j = 0; j < 3; ++j) {
            const float v = pts[i * 3 + j];
            bounds.min[j] = std::min(bounds.min[j], v);
            bounds.max[j] = std::max(bounds.max[j], v);
        }
    }
}

double max_dimension(const MeshBounds& bounds) {
    return std::max(
        {static_cast<double>(bounds.max[0] - bounds.min[0]),
         static_cast<double>(bounds.max[1] - bounds.min[1]),
         static_cast<double>(bounds.max[2] - bounds.min[2]), 1e-9});
}

VertexKey vertex_key(const float* v, double q) {
    VertexKey k;
    k.x = static_cast<int64_t>(std::lround(v[0] * q));
    k.y = static_cast<int64_t>(std::lround(v[1] * q));
    k.z = static_cast<int64_t>(std::lround(v[2] * q));
    return k;
}

int compare_keys(const VertexKey& u, const VertexKey& v) {
    if (u.x != v.x) return u.x < v.x ? -1 : 1;
    if (u.y != v.y) return u.y < v.y ? -1 : 1;
    if (u.z != v.z) return u.z < v.z ? -1 : 1;
    return 0;
}

} // namespace

bool parse_stl_bytes(const void* data, size_t size, std::vector<Triangle>& out,
                     std::string& error) {
    if (!data || size == 0) {
        error = "empty STL file";
        return false;
    }
    const auto* bytes = static_cast<const unsigned char*>(data);
    out.clear();
    if (looks_ascii(bytes, size)) {
        // Only ASCII input needs a string for the stream-based parser.
        const std::string text(reinterpret_cast<const char*>(bytes), size);
        if (!parse_ascii(text, out)) {
            error = "no triangles found in STL";
            return false;
        }
        return true;
    }
    if (!parse_binary(bytes, size, out)) {
        error = "malformed binary STL";
        return false;
    }
    return true;
}

bool load_stl(const std::string& path, std::vector<Triangle>& out,
              std::string& error) {
    std::ifstream file(path, std::ios::binary);
    if (!file) {
        error = "cannot open " + path;
        return false;
    }
    std::ostringstream ss;
    ss << file.rdbuf();
    const std::string data = ss.str();
    if (!parse_stl_bytes(data.data(), data.size(), out, error)) {
        error += " in " + path;
        return false;
    }
    return true;
}

MeshHealth analyze_mesh(const std::vector<Triangle>& triangles) {
    MeshHealth h;
    h.triangles = triangles.size();
    if (triangles.empty()) {
        h.watertight = false;
        return h;
    }

    // Extent of the whole model, so the quantisation grid is relative to it.
    MeshBounds bounds;
    for (const Triangle& t : triangles) include_triangle(bounds, t);
    const double max_dim = max_dimension(bounds);
    const double q = 1e5 / max_dim; // ~1e-5 of the model extent per cell

    auto key_of = [&](const float* v) { return vertex_key(v, q); };

    std::unordered_map<EdgeKey, uint32_t, EdgeKeyHash> edges;
    std::unordered_set<TriKey, TriKeyHash> seen;
    bool any_normals = false;
    for (const Triangle& t : triangles) any_normals = any_normals || t.has_normal;
    h.no_normals = !any_normals;

    for (const Triangle& t : triangles) {
        const float a[3] = {t.ax, t.ay, t.az};
        const float b[3] = {t.bx, t.by, t.bz};
        const float c[3] = {t.cx, t.cy, t.cz};
        const std::array<float, 3> n = cross(sub(b, a), sub(c, a));

        // Degenerate: zero area.
        if (length(n) < 1e-9 * max_dim * max_dim) ++h.degenerate_triangles;

        // Duplicate: same three quantised corners in any order.
        VertexKey raw[3] = {key_of(a), key_of(b), key_of(c)};
        TriKey tk{raw[0], raw[1], raw[2]};
        std::sort(std::begin(tk.v), std::end(tk.v),
                  [](const VertexKey& u, const VertexKey& v) {
                      return compare_keys(u, v) < 0;
                  });
        if (!seen.insert(tk).second) ++h.duplicate_triangles;

        // Winding vs stored normal. Matches the JS threshold exactly:
        // |n|^2 > 0.5 (n is the unit-length stored normal) and n . winding < 0.
        if (t.has_normal) {
            const std::array<float, 3> fn = {t.nx, t.ny, t.nz};
            if (dot(fn, fn) > 0.5f && dot(n, fn) < 0) ++h.flipped_triangles;
        }

        // Edge usage: the triangle's own edges (a-b, b-c, c-a).
        for (int i = 0; i < 3; ++i) {
            const VertexKey& u = raw[i];
            const VertexKey& v = raw[(i + 1) % 3];
            if (u == v) continue; // degenerate edge, skipped (as in the JS)
            EdgeKey e;
            e.a = compare_keys(u, v) <= 0 ? u : v;
            e.b = (e.a == u) ? v : u;
            ++edges[e];
        }
    }

    for (const auto& [e, count] : edges) {
        if (count == 1) ++h.boundary_edges;
        else if (count > 2) ++h.non_manifold_edges;
    }
    h.watertight = h.boundary_edges == 0 && h.non_manifold_edges == 0
                && h.degenerate_triangles == 0;
    return h;
}

MeshMetrics calculate_metrics(const std::vector<Triangle>& triangles,
                              const MeshHealth& health) {
    MeshMetrics result;
    if (triangles.empty()) return result;

    MeshBounds bounds;
    for (const Triangle& t : triangles) include_triangle(bounds, t);
    const double max_dim = max_dimension(bounds);
    const double q = 1e5 / max_dim;

    // Each shared edge must be traversed once in each direction. Unlike stored
    // facet normals, this also detects reversed winding in normal-less STLs.
    struct Direction {
        VertexKey a, b;
        bool operator==(const Direction& o) const {
            return a == o.a && b == o.b;
        }
    };
    struct DirectionHash {
        std::size_t operator()(const Direction& d) const {
            return VertexKeyHash{}(d.a) * 31 + VertexKeyHash{}(d.b);
        }
    };
    std::unordered_map<Direction, int, DirectionHash> directed;
    double signed_volume = 0.0;
    for (const Triangle& t : triangles) {
        const std::array<float, 3> a = {t.ax, t.ay, t.az};
        const std::array<float, 3> b = {t.bx, t.by, t.bz};
        const std::array<float, 3> c = {t.cx, t.cy, t.cz};
        const std::array<float, 3> n = cross(sub(b.data(), a.data()), sub(c.data(), a.data()));
        const double area2 = length(n);
        result.surface_area += area2 / 2.0;
        const std::array<float, 3> bc = cross(b, c);
        signed_volume += static_cast<double>(dot(a, bc)) / 6.0;

        if (area2 < 1e-9 * max_dim * max_dim) continue;
        const VertexKey keys[3] = {vertex_key(a.data(), q), vertex_key(b.data(), q),
                                   vertex_key(c.data(), q)};
        for (int j = 0; j < 3; ++j) {
            const VertexKey& from = keys[j];
            const VertexKey& to = keys[(j + 1) % 3];
            if (from == to) continue;
            Direction d{from, to};
            if (compare_keys(from, to) > 0) std::swap(d.a, d.b);
            int& total = directed[d];
            total += compare_keys(from, to) < 0 ? 1 : -1;
        }
    }

    bool consistent = !directed.empty();
    for (const auto& [edge, total] : directed) {
        if (total != 0) { consistent = false; break; }
    }
    result.reliable = health.watertight && health.duplicate_triangles == 0 && consistent;
    result.volume = std::abs(signed_volume);
    result.reason = result.reliable ? ""
        : "Print metrics require a watertight, consistently wound mesh without duplicate triangles.";
    return result;
}

MeshHealth inspect_stl(const std::string& path, std::string& error) {
    std::vector<Triangle> tris;
    if (!load_stl(path, tris, error)) return MeshHealth{};
    return analyze_mesh(tris);
}

MeshMetrics inspect_metrics(const std::string& path, std::string& error) {
    std::vector<Triangle> tris;
    if (!load_stl(path, tris, error)) return MeshMetrics{};
    return calculate_metrics(tris, analyze_mesh(tris));
}

std::string to_json(const MeshHealth& h) {
    std::ostringstream os;
    os << "{\"triangles\":" << h.triangles
       << ",\"watertight\":" << (h.watertight ? "true" : "false")
       << ",\"boundaryEdges\":" << h.boundary_edges
       << ",\"nonManifoldEdges\":" << h.non_manifold_edges
       << ",\"duplicateTriangles\":" << h.duplicate_triangles
       << ",\"degenerateTriangles\":" << h.degenerate_triangles
       << ",\"flippedTriangles\":" << h.flipped_triangles
       << ",\"noNormals\":" << (h.no_normals ? "true" : "false") << "}";
    return os.str();
}

std::string metrics_json(const MeshMetrics& m) {
    std::ostringstream os;
    os << std::setprecision(17)
       << "{\"reliable\":" << (m.reliable ? "true" : "false")
       << ",\"volume\":" << m.volume
       << ",\"surfaceArea\":" << m.surface_area
       << ",\"units\":\"model units\",\"reason\":" << json_string(m.reason) << "}";
    return os.str();
}

std::string to_json(const MeshMetrics& m) {
    return metrics_json(m);
}

namespace {

std::string json_string(const std::string& value) {
    std::ostringstream os;
    os << '"';
    for (unsigned char c : value) {
        switch (c) {
            case '"': os << "\\\""; break;
            case '\\': os << "\\\\"; break;
            case '\b': os << "\\b"; break;
            case '\f': os << "\\f"; break;
            case '\n': os << "\\n"; break;
            case '\r': os << "\\r"; break;
            case '\t': os << "\\t"; break;
            default:
                if (c < 0x20) {
                    os << "\\u00" << std::hex << std::setw(2)
                       << std::setfill('0') << static_cast<int>(c)
                       << std::dec << std::setfill(' ');
                } else os << static_cast<char>(c);
        }
    }
    os << '"';
    return os.str();
}

} // namespace

MeshBuffers make_mesh_buffers(const std::vector<Triangle>& triangles) {
    MeshBuffers buffers;
    buffers.positions.reserve(triangles.size() * 9);
    buffers.normals.reserve(triangles.size() * 9);
    for (const Triangle& t : triangles) {
        buffers.positions.insert(buffers.positions.end(),
            {t.ax, t.ay, t.az, t.bx, t.by, t.bz, t.cx, t.cy, t.cz});
        buffers.normals.insert(buffers.normals.end(),
            {t.nx, t.ny, t.nz, t.nx, t.ny, t.nz, t.nx, t.ny, t.nz});
        buffers.has_normals = buffers.has_normals || t.has_normal;
    }
    return buffers;
}

InspectionReport make_inspection_report(const std::string& model_name,
                                        const std::vector<Triangle>& triangles,
                                        const MeshHealth& health,
                                        const MeshMetrics& metrics) {
    InspectionReport report;
    report.model_name = model_name;
    report.health = health;
    report.metrics = metrics;
    if (triangles.empty()) return report;

    MeshBounds bounds;
    for (const Triangle& t : triangles) include_triangle(bounds, t);
    for (int i = 0; i < 3; ++i)
        report.dimensions[i] = static_cast<double>(bounds.max[i] - bounds.min[i]);
    return report;
}

std::string to_json(const InspectionReport& report) {
    std::ostringstream os;
    os << std::setprecision(17)
       << "{\"format\":\"sentinel-stl-inspection-report\",\"version\":1"
       << ",\"model\":{\"name\":" << json_string(report.model_name)
       << ",\"units\":\"model units (STL does not store units)\"}"
       << ",\"dimensions\":{\"x\":" << report.dimensions[0]
       << ",\"y\":" << report.dimensions[1]
       << ",\"z\":" << report.dimensions[2]
       << ",\"units\":\"model units\"}"
       << ",\"triangles\":" << report.health.triangles
       << ",\"meshHealth\":{"
       << "\"watertight\":" << (report.health.watertight ? "true" : "false")
       << ",\"boundaryEdges\":" << report.health.boundary_edges
       << ",\"nonManifoldEdges\":" << report.health.non_manifold_edges
       << ",\"duplicateTriangles\":" << report.health.duplicate_triangles
       << ",\"degenerateTriangles\":" << report.health.degenerate_triangles
       << ",\"flippedTriangles\":" << report.health.flipped_triangles
       << ",\"noNormals\":" << (report.health.no_normals ? "true" : "false") << "}"
       << ",\"printMetrics\":{\"reliable\":"
       << (report.metrics.reliable ? "true" : "false");
    if (report.metrics.reliable) {
        os << ",\"volume\":" << report.metrics.volume
           << ",\"surfaceArea\":" << report.metrics.surface_area;
    } else {
        os << ",\"volume\":null,\"surfaceArea\":null";
    }
    os << ",\"units\":\"model units\",\"reason\":"
       << json_string(report.metrics.reliable ? ""
          : "Print metrics require a watertight, consistently wound mesh without duplicate triangles.")
       << "}}";
    return os.str();
}

} // namespace sentinel
