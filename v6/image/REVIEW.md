# v6 block 10 -- review record of the image build scripts (`v6/image/scripts/`)

Fresh-context adversarial reviews, single model (cross-model skipped: HemP's standing preference), 3 cycles (the bound).
Reviewers read only; nothing was built.

## Cycle 1 (14 findings) -- all fixed
1 failed builds left images with flashable names (build dir, `build/usrp_x310_fpga_RFNOC_HG.*`, every `die`) ->
`mark_dnf.sh` on every STOP; 2 heavy-job check wrong both ways -> per-process classification; 3 unbound `irc` under
`set -u` lost the result; 4 stale PASS files reusable -> removed first, Vivado exit codes required; 5 sources not
compared -> image sources must be committed (git clean), md5 re-checked after synthesis and in post-build, copy ==
original except the recorded files; 6 dropped constraints invisible -> check_timing vs v5, constraint critical
warnings vs baseline; 7 closure on non-timing failures -> closure only on "timing constraints are not met"; 8
supervision gaps -> sessions, watchdogs, fd 9 closed in children; 9 scripts editable during the run -> `main()`,
copies run; 10 content by name only -> name + module, per-lane DSP / BRAM minimum; 11 make exit, new image vs every
archived .bin, power check on desktops, archive pollution.

## Cycle 2 (11 findings) -- all fixed
**1 (blocker): the critical-warning check compared a full build log with a synthesis-only baseline: no build could
ever verify** (simulated by the reviewer on the v3 / antsw logs) -> only constraint IDs (12-4739, 12-180, 12-508,
17-55, 18-*, 20-1280), baseline max(v5 synthesis log, antsw full log); checked: v3 / antsw / v5 logs PASS, an injected
`No valid object` line FAILS. 2 record files moved only if ALL existed -> stale `builder.sid` -> moved one by one,
removed before launch, sid confirmed by `ps`; 3 rename before kill; 4 closure / logger unsupervised; 5 TERM deferred
through post-build, archive copy not renamed; 6 any edit of `Makefile.x300.inc` accepted -> must equal the original
with exactly the line-87 edit; 7 the block 8 gate could rewrite the copy mid-build -> shared lock
`v6/image/record/.lock`, generated files md5-checked; 8 xsim classification; 9 theseus sources skipped in the git
check; 10 check_timing keys plural-sensitive; 11 small items.

## Cycle 3 -- "no defect lets a bad image be called verified"; 1 real (a) + 1 (b) + small -- all fixed
1 mid-run heavy checks would throw away a built image because of a GUI click -> wait (log, cap 4 h) instead of STOP;
batch xsim = `-runall` / `-tclbatch` in the argv. 2 untrapped orchestrator death left flashable files -> watchdogs
rename; S0 detects a previous run that died. 3 closure / post-build session ids checked. 4 archive impl copies
renamed after success. 5 DRC check could never pass on an empty rule table. 6 explicit closure-log argument, run log
archived.
**My own slip found while applying cycle 3:** the first watchdog version ran inside the build sessions: after a
SUCCESSFUL run it would have outlived the orchestrator and renamed the verified archive image (and on a real crash it
killed itself before renaming). Watchdogs now run outside the sessions, are killed on a normal exit, and never rename
once RESULT.txt says IMAGE VERIFIED. Not re-reviewed (cycle bound): checked by reading + `bash -n`.
