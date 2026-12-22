cmake_minimum_required(VERSION 3.16)
project(agc_pipeline CXX)
# AGC in the main application (2026-12-21): agc_core (the AGC team's library, unchanged) + agc_service, the program that
# connects to the scheduler's AGC port like the AoA does (include/agc_wire.hpp). Build:
#   cmake -S AGC -B AGC/build && cmake --build AGC/build && ./AGC/build/agc_core/agc_tests
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

# the library with its own tests (agc_tests, 30 tests) and examples
set(AGC_BUILD_TESTS_AND_EXAMPLES ON CACHE BOOL "agc_core tests and examples" FORCE)
add_subdirectory(agc_core)

add_executable(agc_service agc_service/main.cpp)
target_include_directories(agc_service PRIVATE include)
target_link_libraries(agc_service PRIVATE agc_core)
target_compile_definitions(agc_service PRIVATE AGC_ROOT="${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_options(agc_service PRIVATE -Wall -Wextra)
