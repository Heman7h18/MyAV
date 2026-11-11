"""resolve the Ettus modules a set of top files instantiates (recursively); prints the file list"""
import re, sys
files = [l.strip() for l in open(sys.argv[1]) if l.strip().endswith(('.v', '.sv'))]
mod = {}
for f in files:
    for m in re.finditer(r'^\s*module\s+(\w+)', open(f, errors='ignore').read(), re.M):
        mod.setdefault(m.group(1), f)
KW = set('module if else for begin end case always assign wire reg input output generate function task initial'.split())
def insts(text):
    text = re.sub(r'//.*', '', text); text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    return set(m.group(1) for m in re.finditer(r'^\s*(\w+)\s*(?:#\s*\(|\w+\s*\()', text, re.M)) - KW
need, todo, out = set(), list(sys.argv[2:]), []
while todo:
    f = todo.pop()
    for n in insts(open(f, errors='ignore').read()):
        if n in mod and n not in need:
            need.add(n); out.append(mod[n]); todo.append(mod[n])
print('\n'.join(sorted(set(out))))
