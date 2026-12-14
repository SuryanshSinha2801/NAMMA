"""The splat model file of gsplat 1.5.3 (examples/simple_trainer.py --save-ply -> gsplat.exporter.splat2ply_bytes): float PLY,
columns x y z, f_dc_0..2, f_rest_0..K*3-1 (channel-major: all K of red, then green, then blue), opacity (logit), scale_0..2 (log),
rot_0..3 (w x y z, unnormalised). Read into gsplat's tensors (sh0 (N,1,3), shN (N,K,3)) and written back in the same layout,
so a patched model is a drop-in replacement for the old one (patch_train.py, tests/v3/test_patch.py)."""
import numpy as np, torch


def read_ply(path, dev='cpu'):
    with open(path, 'rb') as f:
        head = []
        while True:
            l = f.readline().decode().strip(); head.append(l)
            if l == 'end_header': break
        n = int(next(h for h in head if h.startswith('element vertex')).split()[-1]); props = [h.split()[-1] for h in head if h.startswith('property')]
        assert all(h.startswith('property float ') for h in head if h.startswith('property')), 'expected a float PLY (gsplat export)'
        a = np.frombuffer(f.read(n * 4 * len(props)), dtype='<f4').reshape(n, len(props))
    col = {p: i for i, p in enumerate(props)}; rest = sorted([p for p in props if p.startswith('f_rest_')], key=lambda s: int(s[7:]))
    K = len(rest) // 3; g = lambda names: torch.tensor(a[:, [col[p] for p in names]].copy(), device=dev)
    return dict(means=g(['x', 'y', 'z']), sh0=g(['f_dc_0', 'f_dc_1', 'f_dc_2'])[:, None, :],
                shN=g(rest).reshape(n, 3, K).permute(0, 2, 1).contiguous() if K else torch.zeros(n, 0, 3, device=dev),
                opacities=g(['opacity'])[:, 0], scales=g(['scale_0', 'scale_1', 'scale_2']), quats=g(['rot_0', 'rot_1', 'rot_2', 'rot_3']))

def write_ply(s, path):
    n = s['means'].shape[0]; K = s['shN'].shape[1]
    cols = [s['means'], s['sh0'][:, 0], s['shN'].permute(0, 2, 1).reshape(n, -1), s['opacities'][:, None], s['scales'], s['quats']]
    a = torch.cat([c.detach().float() for c in cols], 1).cpu().numpy().astype('<f4')
    ok = np.isfinite(a).all(1); a = a[ok]
    names = ['x', 'y', 'z'] + [f'f_dc_{i}' for i in range(3)] + [f'f_rest_{i}' for i in range(K * 3)] + ['opacity'] + [f'scale_{i}' for i in range(3)] + [f'rot_{i}' for i in range(4)]
    with open(path, 'wb') as f:
        f.write(('ply\nformat binary_little_endian 1.0\n' + f'element vertex {len(a)}\n' + ''.join(f'property float {p}\n' for p in names) + 'end_header\n').encode())
        f.write(a.tobytes())
    return int(len(a))

