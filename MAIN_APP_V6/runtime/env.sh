# MAIN_APP_V6 module runtime (2026-12-03): the libraries the modules were built against on the other PC (Ubuntu 22.04,
# GNU Radio 3.10.1, boost 1.74) that this PC lacks. runtime/lib holds ONLY those (copies / links: GNU Radio 3.10.1 + boost 1.74
# from the conda env sdr_env, fmt 8 from conda-forge, itpp 8 / glfw 3 / osmocore 22 from the Ubuntu archive, gr-dsd and
# kissfft from the transfer package, gr-gsm rebuilt here); everything else (Qt, libstdc++, ...) stays this PC's own.
RT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export LD_LIBRARY_PATH="$RT/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
