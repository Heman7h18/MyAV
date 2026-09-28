#!/bin/bash
export CONDA_SHLVL=0
source /home/avgarde/miniconda3/etc/profile.d/conda.sh
conda activate sdr_env
exec gnuradio-companion "$@"
