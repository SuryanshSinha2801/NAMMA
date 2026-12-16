"""final/carve.py: the parts that need no graphics device."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final'))
import carve


def test_seeds_stand_on_the_walk_one_metre_up():
    path = np.array([[0, 1.35, 0], [1, 1.35, 0], [2, 1.35, 0], [3, 1.85, 0], [4, 1.85, 0]], float)     # the last two on a 0.5 m stage
    s = carve.seeds(path, eye=1.35, n=3)
    assert np.allclose(s[0], [2, 1.0, 0])                                                 # the middle of the walk first
    assert all(any(np.allclose(q[[0, 2]], p[[0, 2]]) for p in path) for q in s)           # every seed is a point of the walk
    assert any(abs(q[1] - 1.5) < 1e-9 for q in s)                                         # on the stage: 1 m above the stage
    assert len({tuple(q) for q in s}) == len(s) and carve.seeds(np.zeros((0, 3))) == []


def test_frame_is_read_from_where_the_mesh_lies():
    lo, hi = np.array([-16.9, -0.2, -6.8]), np.array([10.0, 4.8, 5.5])                    # the hall: not symmetric in x or y
    assert carve.frame_of(lo, hi, lo, hi)[0] == 'tour'
    a, b = lo * carve.F, hi * carve.F
    fr, share = carve.frame_of(np.minimum(a, b), np.maximum(a, b), lo, hi)
    assert fr == 'file' and share > 0.99
    assert np.allclose(carve.F * carve.F, 1)                                              # the same half turn puts it back
