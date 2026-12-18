#!/usr/bin/env bash
# Build the terrestrial module (Terrestrial_Search_2026-12-14, receive mode) on THIS PC, MAIN_APP_V61 2026-12-15.
# GNU Radio 3.10.1 from the conda env sdr_env (= MAIN_APP_V61/runtime/lib at run time), zmq / nlohmann / Qt5 headers from the transfer devroot,
# the patched gr-dsd in third_party/gr-dsd (rebuilt here when missing: needs runtime/root = the libitpp-dev deb), IT++ from runtime/lib.
#   ./build_this_pc.sh     -> backend/build (ingest, bridge, decoder, terr_df_request), ui/build (terr_ui, simple_terrestrial_radios), tools/build/terrestrial_ctl
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
E="${SDR_ENV:-$HOME/miniforge3/envs/sdr_env}"
RT="$(cd "$HERE/../../runtime" && pwd)"
DV="${DEVROOT:-$HOME/Downloads/MAIN_APP_TRANSFER_20261202/dependencies/cpp_ui_devroot/prefix}"
if [ ! -f "$HERE/third_party/gr-dsd/lib/libgnuradio-dsd.so" ]; then
  rm -rf "$HERE/third_party/gr-dsd-src/build"
  cmake -S "$HERE/third_party/gr-dsd-src" -B "$HERE/third_party/gr-dsd-src/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$E" \
    -DCMAKE_INSTALL_PREFIX="$HERE/third_party/gr-dsd" -DENABLE_PYTHON=OFF -DENABLE_DOXYGEN=OFF -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DITPP_INCLUDE_DIR="$RT/root/usr/include" -DITPP_LIBRARY="$RT/lib/libitpp.so.8" -DCMAKE_PROJECT_INCLUDE="$RT/src/pre_python.cmake"
  nice make -C "$HERE/third_party/gr-dsd-src/build" -j"$(nproc)" install
fi
for d in backend ui tools; do
  if [ -f "$HERE/$d/build/CMakeCache.txt" ] && ! grep -q "CMAKE_HOME_DIRECTORY:INTERNAL=$HERE/$d\$" "$HERE/$d/build/CMakeCache.txt"; then rm -rf "$HERE/$d/build"; fi
done
cmake -S "$HERE/backend" -B "$HERE/backend/build" -DCMAKE_BUILD_TYPE=Release -DDEVROOT="$DV" -DGR_PREFIX="$E" \
  -DDSD_LIB="$HERE/third_party/gr-dsd/lib/libgnuradio-dsd.so" -DDSD_INCDIR="$HERE/third_party/gr-dsd/include" -DDSD_SRC_DIR="$HERE/third_party/gr-dsd-src" \
  -DITPP_LIB="$RT/lib/libitpp.so.8" -Wno-dev > /dev/null
nice cmake --build "$HERE/backend/build" -j"$(nproc)"
cmake -S "$HERE/ui" -B "$HERE/ui/build" -DCMAKE_BUILD_TYPE=Release -DDEVROOT="$DV" -Wno-dev > /dev/null
nice cmake --build "$HERE/ui/build" -j"$(nproc)"
cmake -S "$HERE/tools" -B "$HERE/tools/build" -DDEVROOT="$DV" -Wno-dev > /dev/null
nice cmake --build "$HERE/tools/build" -j"$(nproc)"
echo "built in $HERE (backend/build, ui/build, tools/build)"
