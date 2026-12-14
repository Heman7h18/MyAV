#!/bin/bash
# builds aoa_w3_proof against the main application's AoA code (read only: objects go to ./build)
set -e
cd "$(dirname "$0")"
A=$HOME/MAIN_APP_V6
AOA=$A/AOA/original/df-scan-track-cpp/df_core
mkdir -p build
for s in geometry df_music assign df_scan_track; do
  [ build/$s.o -nt $AOA/src/$s.cpp ] || g++ -std=c++17 -O2 -DNDEBUG -I$AOA/include -isystem $AOA/third_party/eigen -c $AOA/src/$s.cpp -o build/$s.o
done
g++ -std=c++17 -O2 -Wall -I$AOA/include -isystem $AOA/third_party/eigen -c $A/AOA/aoa_bridge/src/aoa_engine.cpp -o build/aoa_engine.o
g++ -std=c++17 -O2 -Wall -I$A/AOA/aoa_bridge/src -I$AOA/include -isystem $AOA/third_party/eigen -I$A/cpp/src/sched -I$A/cpp/src/common \
    aoa_w3_proof.cpp build/aoa_engine.o build/geometry.o build/df_music.o build/assign.o build/df_scan_track.o -lfftw3f -o build/aoa_w3_proof
echo "built build/aoa_w3_proof"
