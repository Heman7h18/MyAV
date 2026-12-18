2026-12-17 drone module (final_drone_v1.zip, coordinated-wideband git 14d03db) + MAIN_APP integration incl. the radio time / stale data
fixes. Rebuild on a fresh zip: copy coordinated-wideband to <dir>/drone, then in <dir>: patch -p0 < drone.patch (dry-run on a fresh
copy 2026-12-17: 0 failed hunks), then drone/build_this_pc.sh. Details: ORIGIN_drone.txt. Supersedes 20261215/drone.patch.
Core / host parts of the same change are in git: MAIN_APP_V61 cpp/src (V6Radio radio time, module server stale drop, lane park on
release, time_per_read) and MyAV v61/host (indexed stream header v2 with the X310 radio time).
