"""COLMAP OPENCV camera (k1 k2 p1 p2) -> PINHOLE with the principal point exactly in the image centre, for trainers that assume a
centred pinhole (LiteGS, like the original 3DGS, uses only the focal lengths). Same focal lengths; the output is the largest
centred rectangle whose every pixel comes from inside the photo (no black corners). Poses do not change."""
import cv2, numpy as np


def plan(params, w, h, margin=0.995):
    """params: OPENCV (fx, fy, cx, cy, k1, k2, p1, p2), photo size w x h -> (new K 3x3, new w, new h, K, dist)."""
    fx, fy, cx, cy, k1, k2, p1, p2 = params
    K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1.0]]); dist = np.array([k1, k2, p1, p2], float)
    t = np.linspace(0, 1, 400)                                                     # the photo's border, undistorted (normalised)
    B = np.concatenate([np.stack([t * (w - 1), np.zeros_like(t)], 1), np.stack([t * (w - 1), np.full_like(t, h - 1)], 1),
                        np.stack([np.zeros_like(t), t * (h - 1)], 1), np.stack([np.full_like(t, w - 1), t * (h - 1)], 1)])
    U = cv2.undistortPoints(B[:, None].astype(np.float64), K, dist)[:, 0]
    L, R_, T, Bm = U[800:1200], U[1200:], U[:400], U[400:800]
    a = min(-L[:, 0].max(), R_[:, 0].min()); b = min(-T[:, 1].max(), Bm[:, 1].min())   # largest centred box inside the border
    for _ in range(40):
        W2, H2 = int(2 * a * fx * margin) // 2 * 2, int(2 * b * fy * margin) // 2 * 2
        NK = np.array([[fx, 0, W2 / 2], [0, fy, H2 / 2], [0, 0, 1.0]])
        mx, my = cv2.initUndistortRectifyMap(K, dist, None, NK, (W2, H2), cv2.CV_32FC1)
        if mx.min() >= 0 and my.min() >= 0 and mx.max() <= w - 1 and my.max() <= h - 1: return NK, W2, H2, K, dist
        margin *= 0.99
    raise ValueError('no clean centred rectangle found')


def undistort(img, K, dist, NK, W2, H2):
    mx, my = cv2.initUndistortRectifyMap(K, dist, None, NK, (W2, H2), cv2.CV_32FC1)
    return cv2.remap(img, mx, my, cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REFLECT)
