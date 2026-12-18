#!/usr/bin/sh
export VOLK_GENERIC=1
export GR_DONT_LOAD_PREFS=1
export srcdir="/home/avgarde/MyAV/dmrforhemanth/gr-dsd-ext/python"
export GR_CONF_CONTROLPORT_ON=False
export PATH="/home/avgarde/MyAV/dmrforhemanth/gr-dsd-ext/build_test/python":"$PATH"
export LD_LIBRARY_PATH="":$LD_LIBRARY_PATH
export PYTHONPATH=/home/avgarde/MyAV/dmrforhemanth/gr-dsd-ext/build_test/test_modules:$PYTHONPATH
/home/avgarde/miniconda3/envs/sdr_env/bin/python /home/avgarde/MyAV/dmrforhemanth/gr-dsd-ext/python/qa_dsd_block_ff.py 
