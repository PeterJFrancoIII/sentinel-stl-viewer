# Production build for the C++ version (GOVERNANCE.md).
#
# Native build (parity harness):  cmake -S cpp -B cpp/build && cmake --build cpp/build
# WASM build (deployment):        see cpp/README.md (requires Emscripten)
cmake_minimum_required(VERSION 3.16)
project(sentinel_stl_viewer_cpp CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(MSVC)
  add_compile_options(/W4 /utf-8)
else()
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

add_library(mesh_health STATIC src/mesh_health.cpp)
target_include_directories(mesh_health PUBLIC src)

enable_testing()
add_executable(test_mesh_health test/test_mesh_health.cpp)
target_link_libraries(test_mesh_health PRIVATE mesh_health)
add_test(NAME parity COMMAND test_mesh_health)