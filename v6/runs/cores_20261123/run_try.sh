#!/bin/bash
# Retry wrapper for run_cores.sh (2026-11-25): runs the step as <tag>_try1, _try2, ... while it exits 3 (= the host's
# --queue-check exit refused two lanes on one interrupt CPU / core: a new start gets new UDP ports, so a new chance), at
# most 8 tries. Every other exit code ends the loop and is passed on. The environment (ADDR2, HOSTDEF, HACKRF ...) is
# passed through unchanged. usage: run_try.sh <tag> <run_cores.sh arguments after the tag ...>
TAG=$1; shift
for n in 1 2 3 4 5 6 7 8; do
    bash "$(dirname "$0")/run_cores.sh" "${TAG}_try$n" "$@"; rc=$?
    [ $rc = 3 ] || exit $rc
    echo "== ${TAG}_try$n: two lanes' interrupts on one CPU / core (exit 3) -> new start in 5 s"; sleep 5
done
echo "== $TAG: 8 tries, every one collided"; exit 3
