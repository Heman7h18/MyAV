"""crosscheck.py <cpp_dir> <py_dir>
1. Python encodes the sample set; bytes must equal the C++ files in <cpp_dir>.
2. Python decodes every C++ file and re-encodes it byte-identically.
3. Writes the Python bytes to <py_dir> so the C++ decoder can read them back."""
import os
import sys

from sample_set import sample_set
from df_packets import decode, encode

cpp_dir, py_dir = sys.argv[1], sys.argv[2]
bad = 0
for name, body, (req_id, seq, t) in sample_set():
    mine = encode(body, req_id, seq, t)
    with open(os.path.join(cpp_dir, name + ".bin"), "rb") as f:
        theirs = f.read()
    same = mine == theirs
    pkt = decode(theirs)
    again = encode(pkt.body, pkt.hdr.req_id, pkt.hdr.seq, pkt.hdr.time_ns) == theirs
    with open(os.path.join(py_dir, name + ".bin"), "wb") as f:
        f.write(mine)
    ok = same and again
    bad += not ok
    print(f"  {name:<10} {len(mine):4d} bytes  python==C++: {same}  "
          f"python decode+re-encode of C++ bytes: {again}")
print("C++ -> Python cross-check:", "ok" if not bad else f"{bad} FAILED")
sys.exit(1 if bad else 0)
