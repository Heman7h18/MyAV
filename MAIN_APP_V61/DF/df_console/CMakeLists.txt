# df_console: the operator's DF window (DF plan 2026-12-21) - MON <-> DF switch, priority, request queue, current run, STOP.
# Talks only to df_gate's control port (5812), the DF scheduler's status port (5804) and its sub port (5803, the AZ / EL
# answers); see src/main.cpp.
#   cmake -S . -B build -DCMAKE_PREFIX_PATH=$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr && cmake --build build
cmake_minimum_required(VERSION 3.16)
project(DfConsole CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
find_package(Qt6 REQUIRED COMPONENTS Widgets Network)
add_executable(df_console src/main.cpp src/df_console.cpp src/sky_view.cpp)
target_link_libraries(df_console PRIVATE Qt6::Widgets Qt6::Network)
target_include_directories(df_console PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../include)   # DF packet format (header only)
target_compile_options(df_console PRIVATE -Wall -Wextra)
get_filename_component(QT6_LIBDIR "${Qt6_DIR}/../.." ABSOLUTE)
set_target_properties(df_console PROPERTIES BUILD_RPATH "${QT6_LIBDIR}")
