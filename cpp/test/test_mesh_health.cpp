// test_mesh_health.cpp — C++ parity harness for the production version.
//
// Enforces GOVERNANCE.md Rule 3: the C++ implementation must produce
// identical verdicts to the dev version on the same STL fixtures. Expected
// verdicts live in expected_verdicts.h, which mirrors the output of
// dev/reference_health.py; the browser suite asserts the same numbers
// against the live page, so any drift fails one of the two harnesses.
//
// Usage:
//   test_mesh_health [fixture.stl ...]
// With no arguments it checks the repo's fixtures (dev/test_cube.stl and
// dev/broken_cube.stl, resolved relative to this executable's location).
//
// Exit code 0 = every fixture matches, 1 = divergence or error.
#include "../src/mesh_health.h"
#include "expected_verdicts.h"

#include <cmath>
#include <cstdio>
#include <iostream>
#include <string>
#include <vector>

namespace {

int g_pass = 0, g_fail = 0;

void check(const char* name, bool ok, const std::string& detail) {
    std::cout << (ok ? "[PASS] " : "[FAIL] ") << name;
    if (!detail.empty()) std::cout << "  (" << detail << ")";
    std::cout << "\n";
    if (ok) ++g_pass; else ++g_fail;
}

// Locate a fixture by trying the given candidate paths in order.
std::string resolve_fixture(const std::vector<std::string>& candidates) {
    for (const std::string& p : candidates) {
        std::FILE* f = std::fopen(p.c_str(), "rb");
        if (f) { std::fclose(f); return p; }
    }
    return {};
}

} // namespace

int main(int argc, char** argv) {
    std::vector<std::string> fixtures;
    for (int i = 1; i < argc; ++i) fixtures.push_back(argv[i]);
    if (fixtures.empty()) {
        // Try each fixture in several locations: the repo-root-relative path
        // (cwd = repo root, how the Python runner invokes it), the
        // build-relative path, and the in-tree path.
        auto resolve = [](const char* name) {
            const std::vector<std::string> cands = {
                std::string("dev/") + name,
                std::string("../dev/") + name,
                std::string("../../dev/") + name,
                std::string("cpp/test/") + name,
                std::string("../test/") + name,
                std::string("../../test/") + name,
            };
            return resolve_fixture(cands);
        };
        for (const char* name : {"test_cube.stl", "broken_cube.stl",
                                 "flipped_probe.stl", "inconsistent_cube.stl"}) {
            const std::string p = resolve(name);
            if (p.empty()) {
                std::cerr << "Could not locate " << name << ".\n";
                return 1;
            }
            fixtures.push_back(p);
        }
    }

    std::cout << "STL Viewer — C++ parity harness\n";
    std::cout << "Fixtures: " << fixtures.size() << "\n\n";

    for (const std::string& path : fixtures) {
        std::string error;
        std::vector<sentinel::Triangle> triangles;
        if (!sentinel::load_stl(path, triangles, error)) {
            check(path.c_str(), false, error);
            continue;
        }
        const sentinel::MeshHealth h = sentinel::analyze_mesh(triangles);
        const sentinel::MeshMetrics m = sentinel::calculate_metrics(triangles, h);
        const std::string base = path.substr(path.find_last_of("/\\") + 1);
        const sentinel_test::Expected* exp = sentinel_test::expected_for(base);
        if (!exp) {
            std::fprintf(stderr, "no expected verdicts for %s\n", base.c_str());
            ++g_fail;
            continue;
        }
        const std::string label = base + ": matches the shared reference verdicts";
        check(label.c_str(), h == *exp, sentinel::to_json(h));
        auto close_enough = [&](double actual, double expected) {
            return std::fabs(actual - expected) <= 1e-6 * (std::fabs(expected) + 1.0);
        };
        const bool metrics_ok = m.reliable == exp->metrics_reliable
                             && close_enough(m.volume, exp->volume)
                             && close_enough(m.surface_area, exp->surface_area);
        const std::string metrics_label = base + ": print metrics match the shared reference";
        check(metrics_label.c_str(), metrics_ok, sentinel::to_json(m));

        const sentinel::InspectionReport report = sentinel::make_inspection_report(
            base, triangles, h, m);
        const std::string report_json = sentinel::to_json(report);
        const bool report_ok =
            report_json.find("\"format\":\"sentinel-stl-inspection-report\"") != std::string::npos
            && report_json.find("\"model\":{\"name\":") != std::string::npos
            && report_json.find("\"dimensions\":{\"x\":20,\"y\":20,\"z\":") != std::string::npos
            && report_json.find("\"triangles\":" + std::to_string(h.triangles)) != std::string::npos
            && report_json.find("\"meshHealth\":{") != std::string::npos
            && report_json.find("\"printMetrics\":{\"reliable\":") != std::string::npos
            && (report_json.find("\"volume\":null,\"surfaceArea\":null") != std::string::npos
                ? !m.reliable
                : m.reliable);
        const std::string report_label = base + ": JSON inspection report matches dev schema";
        check(report_label.c_str(), report_ok, report_json);
    }

    // The raw-buffer parser must reject empty and truncated binary inputs
    // without reading past the supplied buffer or allocating a huge triangle
    // vector from an unchecked header count.
    std::string parse_error;
    std::vector<sentinel::Triangle> parsed;
    const bool empty_rejected = !sentinel::parse_stl_bytes(nullptr, 0, parsed, parse_error)
                             && parsed.empty() && !parse_error.empty();
    check("empty raw buffer is rejected safely", empty_rejected, parse_error);

    std::vector<unsigned char> truncated(84, 0);
    truncated[80] = 1;
    const bool truncated_rejected = !sentinel::parse_stl_bytes(
        truncated.data(), truncated.size(), parsed, parse_error);
    check("truncated binary STL is rejected safely", truncated_rejected && parsed.empty(),
          parse_error);

    std::cout << "\n" << g_pass << " passed, " << g_fail << " failed\n";
    return g_fail ? 1 : 0;
}