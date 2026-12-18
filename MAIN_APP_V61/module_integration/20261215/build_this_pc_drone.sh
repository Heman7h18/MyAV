#!/usr/bin/env bash
# 2026-12-15: final_drone_v1 (FPV lock-in needs find_package(nlohmann_json): the transfer devroot's config, NLOHMANN_JSON_DIR).
# DIY (dronedet) needs SQLite3: no libsqlite3-dev here -> sqlite3.h 3.46.0 (sdr_env) in build_pkgconfig/sqlite + the system libsqlite3.so.0 (3.46.1).
# Build the drone module (rf_monitor_gui + its DJI native worker / turbo library) on THIS PC (Ubuntu 26.04, GCC 15), 2026-12-04.
# The transfer copy was built on another PC: its binary had that PC's folder compiled in (PROJECT_ROOT_DIR = /home/shankar/...),
# so the data folder, logs and the ML classifier failed here. This rebuild compiles this folder in.
#   ./build_this_pc.sh            # configures + builds in build/ (run_drone.sh starts build/rf_monitor_gui)
# This PC has no libglfw3-dev / nlohmann-json3-dev, so:
#   - GLFW: build_pkgconfig/glfw3.pc = the GLFW 3.2 public header vendored with ImGui (the app itself uses only 3.2-level calls;
#     ImGui's 3.3+ extras - per-monitor DPI, gamepad, glfwGetError - are compiled out) + the GLFW 3.4 library the module runs with
#     (MAIN_APP_V6/runtime/lib/libglfw.so.3)
#   - nlohmann JSON 3.10 (header only) vendored in third_party/nlohmann_json/include (from the transfer's cpp_ui_devroot)
#   - kissfft: the module's own third_party/kissfft
# Not solved here: the legacy DJI decoder (src/drones/python/backend.py) runs on CMake's Python3_EXECUTABLE and needs bitarray,
# crcmod, matplotlib and numpy < 2 (src/drones/python/requirements.txt); pass -DPython3_EXECUTABLE=<an interpreter that has them>.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
RT="$(cd "$HERE/../../runtime" && pwd)"
P="$HERE/build_pkgconfig"
mkdir -p "$P"
ln -sfn "$RT/lib/libglfw.so.3" "$P/libglfw.so"
cat > "$P/glfw3.pc" <<EOF
Name: glfw3
Description: GLFW 3.2 header (third_party/imgui) + GLFW 3.4 library (MAIN_APP_V6/runtime/lib)
Version: 3.2.1
Cflags: -I$HERE/third_party/imgui/examples/libs/glfw/include
Libs: -L$P -lglfw
EOF
J="$HERE/third_party/nlohmann_json/include"
[ -f "$J/nlohmann/json.hpp" ] || { echo "missing $J/nlohmann/json.hpp"; exit 1; }
if [ -f "$HERE/build/CMakeCache.txt" ] && ! grep -q "CMAKE_HOME_DIRECTORY:INTERNAL=$HERE\$" "$HERE/build/CMakeCache.txt"; then
  echo "build/ was configured for another folder: moving it to build_other_pc_$(date +%Y%m%d_%H%M%S)"
  mv "$HERE/build" "$HERE/build_other_pc_$(date +%Y%m%d_%H%M%S)"
fi
PKG_CONFIG_PATH="$P:$HERE/third_party/kissfft/pkgconfig" cmake -S "$HERE" -B "$HERE/build" -DCMAKE_BUILD_TYPE=Release \
  -DWIFI_JSON_INCLUDE_DIR="$J" "-DCMAKE_CXX_FLAGS=-isystem $J" \
  -Dnlohmann_json_DIR="${NLOHMANN_JSON_DIR:-$HOME/Downloads/MAIN_APP_TRANSFER_20261202/dependencies/cpp_ui_devroot/prefix/usr/lib/cmake/nlohmann_json}" \
  -DSQLite3_INCLUDE_DIR="$P/sqlite/include" -DSQLite3_LIBRARY=/usr/lib/x86_64-linux-gnu/libsqlite3.so.0 \
  -DCYCLO_JSON_INCLUDE="$J" -DRFMON_ENABLE_DIY=ON -DRFMON_ENABLE_LIGHTBRIDGE=ON -DRFMON_ENABLE_WIFI_CYCLO_SHADOW=ON "$@"   # = the team's build (their build/CMakeCache.txt)
nice cmake --build "$HERE/build" --target rf_monitor_gui drone_native_worker rfmon_drone_turbo lightbridge_worker -j"$(nproc)"
echo "built: $HERE/build/rf_monitor_gui (data folder $(strings "$HERE/build/rf_monitor_gui" | grep -m1 "^$HERE\$"))"
