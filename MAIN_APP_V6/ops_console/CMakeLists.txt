# ops_console: the Operations tab - monitoring, DF requests (Approve), the DF run, AoA results, channel on/off, bandwidth
# settings and module switches in ONE window (user 2026-12-01). Reads the existing feeds only; see src/main.cpp.
#   cmake -S . -B build -DCMAKE_PREFIX_PATH=$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr && cmake --build build
cmake_minimum_required(VERSION 3.16)
project(OpsConsole CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
find_package(Qt6 REQUIRED COMPONENTS Widgets Network)
add_executable(ops_console src/main.cpp src/ops_window.cpp src/polar.cpp)
target_include_directories(ops_console PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../DF/include)   # DF packet format (header only)
target_link_libraries(ops_console PRIVATE Qt6::Widgets Qt6::Network)
target_compile_options(ops_console PRIVATE -Wall -Wextra)
get_filename_component(QT6_LIBDIR "${Qt6_DIR}/../.." ABSOLUTE)
set_target_properties(ops_console PROPERTIES BUILD_RPATH "${QT6_LIBDIR}")
