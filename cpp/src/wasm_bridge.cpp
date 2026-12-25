// Minimal C ABI between the production C++ analyzer and the browser worker.
#include "mesh_health.h"

#include <new>
#include <string>

namespace {
std::string report_json;
std::string metrics_json;
std::string error_json;
sentinel::MeshBuffers mesh_buffers;
}

extern "C" {

// Allocate a persistent input buffer. The caller copies bytes into it.
void* sentinel_alloc(size_t size) {
    return new (std::nothrow) unsigned char[size ? size : 1];
}

void sentinel_free(void* pointer) {
    delete[] static_cast<unsigned char*>(pointer);
}

// Parse and inspect one STL buffer. Returns a JSON inspection report, or an
// empty string after setting the error returned by sentinel_error().
const char* sentinel_inspect(const unsigned char* data, size_t size,
                             const char* model_name) {
    report_json.clear();
    metrics_json.clear();
    error_json.clear();
    mesh_buffers = sentinel::MeshBuffers{};

    std::vector<sentinel::Triangle> triangles;
    if (!sentinel::parse_stl_bytes(data, size, triangles, error_json)) return "";

    const auto health = sentinel::analyze_mesh(triangles);
    const auto metrics = sentinel::calculate_metrics(triangles, health);
    const auto report = sentinel::make_inspection_report(
        model_name ? model_name : "model.stl", triangles, health, metrics);
    report_json = sentinel::to_json(report);
    metrics_json = sentinel::metrics_json(metrics);
    mesh_buffers = sentinel::make_mesh_buffers(triangles);
    return report_json.c_str();
}

const char* sentinel_error() { return error_json.c_str(); }

size_t sentinel_position_count() { return mesh_buffers.positions.size(); }
const float* sentinel_position_data() { return mesh_buffers.positions.data(); }
size_t sentinel_normal_count() { return mesh_buffers.normals.size(); }
const float* sentinel_normal_data() { return mesh_buffers.normals.data(); }
int sentinel_has_normals() { return mesh_buffers.has_normals ? 1 : 0; }
const char* sentinel_metrics_json() { return metrics_json.c_str(); }

// Release the most recent result after the worker has copied its buffers.
void sentinel_clear_result() {
    report_json.clear();
    metrics_json.clear();
    error_json.clear();
    std::vector<float>().swap(mesh_buffers.positions);
    std::vector<float>().swap(mesh_buffers.normals);
    mesh_buffers.has_normals = false;
}

} // extern "C"
