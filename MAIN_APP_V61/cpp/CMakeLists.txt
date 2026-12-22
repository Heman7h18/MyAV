cmake_minimum_required(VERSION 3.16)
project(mon_cpp LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
add_compile_options(-Wall -Wextra -Wno-unused-parameter)

# ---- toolchain (see toolchain/make_devroot.sh): private Qt5 dev root. MAIN_APP_V6: no UHD in this build (the USRP is owned
#      by rx_channelize_v6 --mainapp; mon_scheduler talks to it over ZeroMQ) ----
set(MON_DEVROOT "${CMAKE_SOURCE_DIR}/devroot" CACHE PATH "private Qt5 dev root")
list(APPEND CMAKE_PREFIX_PATH "${MON_DEVROOT}/lib/x86_64-linux-gnu/cmake")

find_package(Threads REQUIRED)
find_library(FFTW3F fftw3f REQUIRED)
find_library(ZMQ_LIB zmq REQUIRED)
find_path(ZMQ_INC zmq.h REQUIRED)

# ---- common library: plan, DSP, wire protocol, module buffers, dashboard feed (MAIN_APP_V6: no detector) ----
# ---- AGC (2026-12-21): the AGC team's agc_core (AGC/agc_core, unchanged) for the agreed packet formats; the AGC itself runs in
#      AGC/agc_service, connected to the core's AGC port like the AoA (src/agclink/agc_link.cpp, AGC/include/agc_wire.hpp) ----
set(MON_AGC_DIR "${CMAKE_SOURCE_DIR}/../AGC")
add_subdirectory("${MON_AGC_DIR}/agc_core" agc_core)

add_library(mon_common STATIC
  src/common/net.cpp
  src/common/plan.cpp
  src/common/dsp.cpp
  src/common/module_server.cpp
  src/common/feed_server.cpp
  src/common/scheduler.cpp
  src/agclink/agc_link.cpp)
target_include_directories(mon_common PUBLIC src/common src/agclink "${MON_AGC_DIR}/include")
target_link_libraries(mon_common PUBLIC ${FFTW3F} Threads::Threads agc_core)

# ---- DF (2026-11-25): the DF Freq Scheduler (MAIN_APP/DF) runs inside mon_scheduler, sharing the radio via DfLink ----
set(MON_DF_DIR "${CMAKE_SOURCE_DIR}/../DF")
add_library(df_sched STATIC "${MON_DF_DIR}/src/df_scheduler.cpp")
target_include_directories(df_sched PUBLIC "${MON_DF_DIR}/include" "${MON_DF_DIR}/src")
target_link_libraries(df_sched PUBLIC Threads::Threads)
add_library(mon_app STATIC src/sched/app.cpp src/dflink/df_link.cpp)   # mon_scheduler's body + the DF link
target_include_directories(mon_app PUBLIC src/sched src/dflink)
target_link_libraries(mon_app PUBLIC mon_common df_sched)

# ---- scheduler (the product, MAIN_APP_V6): the v6 channelizer image through rx_channelize_v6 --mainapp (V6Radio) ----
add_executable(mon_scheduler src/sched/main.cpp src/sched/v6_radio.cpp)
add_executable(mon_supervisor src/sched/supervisor.cpp)
target_include_directories(mon_scheduler PRIVATE "${ZMQ_INC}")
target_link_libraries(mon_scheduler PRIVATE mon_app mon_common "${ZMQ_LIB}")

# ---- reference module client (shows the ready-to-receive handshake) ----
add_executable(mon_module_example src/module/mon_module_example.cpp)
target_link_libraries(mon_module_example PRIVATE mon_common)

# ---- Qt dashboard ----
include(src/dash/dash.cmake)

# ---- tests (TEST ONLY: synthetic IQ; never part of the product) ----
enable_testing()
add_subdirectory(tests)

# MAIN_APP_V6: the B210 GNSS test transmitter (UHD) is in ../legacy_stock/ and not built
