import sys
sys.path.insert(0, '/home/avgarde-imsi-2/MyAV/v6/rtl/resamp/model')
import resamp_model as M
for name, r in (('r080', 0.8), ('r051', 0.51), ('r072', 0.72)):
    H = M.design_taps(r)
    with open(f'taps_{name}.hex', 'w') as f:
        for row in H:
            for v in row: f.write('%07x\n' % (v & 0x1FFFFFF))
    x = [(100 * k, -50 * k) for k in range(300)]
    out, ns = M.resample(x, H, M.step_of(r))
    with open(f'model_{name}.txt', 'w') as f:
        for i, q in out: f.write(f'{i} {q}\n')
    print(name, 'step %08x' % M.step_of(r), 'outputs', len(out), 'sat', ns)
with open('stim.hex', 'w') as f:
    for k in range(300): f.write('%04x%04x\n' % ((100 * k) & 0xFFFF, (-50 * k) & 0xFFFF))
