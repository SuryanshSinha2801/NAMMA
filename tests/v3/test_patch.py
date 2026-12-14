"""The patched model must be a drop-in replacement: patch_ply reads gsplat 1.5.3's own PLY layout (gsplat.exporter.splat2ply_bytes,
copied here byte for byte) into gsplat's tensors and writes the identical file back."""
import os, sys
from io import BytesIO
import numpy as np, pytest
torch = pytest.importorskip('torch')                  # the laptop has no PyTorch; GitHub's runner tests this (fast.yml)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final'))
from patch_ply import read_ply, write_ply


def gsplat_ply_bytes(means, scales, quats, opacities, sh0, shN):          # gsplat 1.5.3 export_splats(format='ply')
    sh0 = sh0.squeeze(1); shN = shN.permute(0, 2, 1).reshape(means.shape[0], -1)
    b = BytesIO(); b.write(b"ply\nformat binary_little_endian 1.0\n"); b.write(f"element vertex {means.shape[0]}\n".encode())
    for c in 'xyz': b.write(f"property float {c}\n".encode())
    for i, d in enumerate([sh0, shN]):
        for j in range(d.shape[1]): b.write(f"property float {'f_dc' if i == 0 else 'f_rest'}_{j}\n".encode())
    b.write(b"property float opacity\n")
    for i in range(3): b.write(f"property float scale_{i}\n".encode())
    for i in range(4): b.write(f"property float rot_{i}\n".encode())
    b.write(b"end_header\n")
    b.write(torch.cat([means, sh0, shN, opacities[:, None], scales, quats], 1).float().numpy().astype('<f4').tobytes())
    return b.getvalue()


def test_roundtrip(tmp_path):
    torch.manual_seed(0); n, K = 257, 15
    s = dict(means=torch.randn(n, 3), scales=torch.randn(n, 3), quats=torch.randn(n, 4), opacities=torch.randn(n),
             sh0=torch.randn(n, 1, 3), shN=torch.randn(n, K, 3))
    raw = gsplat_ply_bytes(**s); f = tmp_path / 'm.ply'; f.write_bytes(raw)
    r = read_ply(str(f))
    for k in s: assert torch.equal(r[k], s[k].float()), k
    assert write_ply(r, str(tmp_path / 'w.ply')) == n
    assert (tmp_path / 'w.ply').read_bytes() == raw


def test_drops_broken_rows(tmp_path):
    n = 10; s = dict(means=torch.zeros(n, 3), scales=torch.zeros(n, 3), quats=torch.ones(n, 4), opacities=torch.zeros(n),
                     sh0=torch.zeros(n, 1, 3), shN=torch.zeros(n, 3, 3))
    s['means'][4, 1] = float('nan')
    assert write_ply(s, str(tmp_path / 'w.ply')) == 9
    assert read_ply(str(tmp_path / 'w.ply'))['shN'].shape == (9, 3, 3)
