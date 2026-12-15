"""One colour correction for the whole model, baked into the splats (15 Dec, owner: "the walls are weird now").

Why: a model trained with the colour grid keeps clean, even colours (the grid takes each frame's exposure and white-balance
wobble), but the grid also lets the whole model drift off the photos' colours, and the tour draws the model without the grid:
run 19, switch room, grid model 26.87 dB as shown vs 29.98 once each photo's colours are matched. Training without the grid
closes that gap on the score (30.68) but stores the wobble as colour that changes with the viewing angle: sheen and blotches
on walls seen from off the filmed path (owner's screenshot; spot 5 of both tours side by side).

This fits ONE affine colour map c' = A c + b (3x3 + 3) from the model's plain renders to the TRAINING photos (held-out
photos are never used for the fit) and bakes it into every splat. The tour then shows the corrected colours with no viewer
change. One map for the whole model cannot make blotches: every splat gets the same transform.
Exact for opaque pixels: a pixel is sum_i w_i c_i with sum_i w_i = 1, so A (sum w_i c_i) + b = sum w_i (A c_i + b); the
view-dependent part (shN) is mixed by A only. gsplat's colour from SH: c = 0.5 + C0 * sh0 + sum_lm Y_lm(d) shN_lm.

view_colour_rms: how much each splat's colour changes with the viewing direction, in colour units (0..1), mean over the
splats that are at least half opaque. For real orthonormal SH, the mean over all directions of (sum_lm c_lm Y_lm)^2 is
sum_lm c_lm^2 / (4 pi), so the spread is sqrt(sum shN^2 / (4 pi)) per channel; exact, no sampling. Matte walls should be
near 0; shiny metal higher. A model that stores exposure wobble as view-dependent colour scores high everywhere."""
import math

C0 = 0.28209479177387814


def fit(pairs):
    """pairs: list of (render, photo) float arrays (..., 3) in 0..1, pixels already chosen. Returns A (3x3), b (3)."""
    import numpy as np
    X = np.concatenate([p[0].reshape(-1, 3) for p in pairs]).astype(np.float64)
    Y = np.concatenate([p[1].reshape(-1, 3) for p in pairs]).astype(np.float64)
    M = np.linalg.lstsq(np.c_[X, np.ones(len(X))], Y, rcond=None)[0]          # (4, 3): Y = X @ M[:3] + M[3]
    return M[:3].T, M[3]


def apply(sh0, shN, A, b):
    """sh0 [N, 1, 3], shN [N, K, 3] torch tensors -> the baked pair (new tensors). A: 3x3, b: 3 (numpy or lists)."""
    import torch
    At = torch.as_tensor(A, dtype=sh0.dtype, device=sh0.device); bt = torch.as_tensor(b, dtype=sh0.dtype, device=sh0.device)
    c = 0.5 + C0 * sh0
    return ((c @ At.T + bt) - 0.5) / C0, shN @ At.T


def view_colour_rms(shN, opacities_logit):
    """Mean direction-to-direction colour spread of the at-least-half-opaque splats (see the module text)."""
    import torch
    keep = torch.sigmoid(opacities_logit.reshape(-1)) >= 0.5
    if shN.shape[1] == 0 or not bool(keep.any()): return 0.0
    per = torch.sqrt((shN[keep] ** 2).sum(1) / (4 * math.pi)).mean(1)               # [n]: mean over the 3 channels
    return round(float(per.mean()), 4)


def pick_pixels(render, alpha, photo, n, rng):
    """n pixels where the model is opaque (alpha >= 0.99) and the photo is not clipped (no channel >= 0.98 or <= 0.02)."""
    import numpy as np
    ok = (alpha >= 0.99) & (photo.max(-1) < 0.98) & (photo.min(-1) > 0.02)
    idx = np.flatnonzero(ok.reshape(-1))
    if len(idx) == 0: return None
    idx = rng.choice(idx, min(n, len(idx)), replace=False)
    return render.reshape(-1, 3)[idx], photo.reshape(-1, 3)[idx]
