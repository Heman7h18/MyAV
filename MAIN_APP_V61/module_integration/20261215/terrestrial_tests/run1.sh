#!/bin/bash
# run1.sh VEC OUT [lock 0|1]: the decoder's offline test mode on the DMR band
M=$HOME/MAIN_APP_V61/modules/terrestrial
source $HOME/MAIN_APP_V61/runtime/env.sh >/dev/null 2>&1
export LD_LIBRARY_PATH=$M/third_party/gr-dsd/lib:$LD_LIBRARY_PATH
SECURECOM_TERR_TEST_BAND=${BAND:-dmr} SECURECOM_TERR_TEST_IN=$1 SECURECOM_TERR_TEST_OUT=$2 SECURECOM_TERR_LOCK=${3:-1} \
  timeout 300 ${DEC:-$M/backend/build/terr_decoder/securecom_terr_decoder} > $2.log 2>&1
echo "exit $?"
