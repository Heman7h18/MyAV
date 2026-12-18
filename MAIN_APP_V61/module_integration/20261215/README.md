# Downstream modules swapped in on 2026-12-15 (MAIN_APP_V61)

`modules/` is git-ignored (third-party trees, multi-GB). This folder records what MAIN_APP changed on top of each delivered zip,
so the integration can be re-applied to a fresh copy of the same zip:

| module | delivered as | our changes |
|---|---|---|
| terrestrial | Terrestrial_Search_2026-12-14.zip | `terrestrial.patch` (vs the zip's `terrestrial/`), `ORIGIN_terrestrial.txt`, `build_this_pc_terrestrial.sh`. Also: the zip's `third_party_sources/gr-dsd` -> `third_party/gr-dsd-src` + the zip's own per-instance-filters patch, built into `third_party/gr-dsd` |
| drone | final_drone_v1.zip (`coordinated-wideband`, git 14d03db) | `drone.patch` (src / CMake / run + build scripts / df_request vs the zip), `ORIGIN_drone.txt`, `build_this_pc_drone.sh` |
| gnss | gnss-desktop-v3.zip | `gnss.patch` (DF angle port 5558 -> 5559), `ORIGIN_gnss.txt` |
| cellular / IMSI | basic_imsi_monitoring_final_ver_2_updated.zip | tracked in git under `modules/cellular` (dashboard ver 2 merge) |

Zip checksums: `SHA256_zips.txt`. Apply: `cd modules && patch -p0 < ../module_integration/20261215/<m>.patch` on a fresh extract
named like the patch paths (check with `--dry-run` first).
