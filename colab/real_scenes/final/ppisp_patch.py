"""PPISP instead of the colour grid, for gsplat's examples/simple_trainer.py (v1.5.3), patched in like fast_patch / room_prior.

PPISP (NVIDIA, CVPR 2026, https://github.com/nv-tlabs/ppisp, Apache-2.0) models what a camera does to each frame with a few
physical numbers: exposure and a colour transform per FRAME, lens shading (vignetting) and the tone curve per CAMERA. The colour
grid we use (bilateral grid) may bend colours differently in every part of every frame, so it can also hide real picture errors.
Published with gsplat as the backend (the PPISP paper): PSNR against the bilateral grid 25.39 vs 23.06 (BilaRF), 27.97 vs 25.46
(Mip-NeRF 360), 24.36 vs 20.58 (Tanks and Temples). Not measured on our rooms before 11 Dec 2026.

Copied from gsplat main's own trainer (commit 512d366, 19 Sep 2026: construction, optimizers, schedulers, the call with pixel
centres, the loss) and fitted to 1.5.3, with the controller OFF: the controller is a small network for exposure on new views, and
with it the trainer has to freeze the splats late in the run; a web tour shows the splats without any camera model anyway.
Off unless NM_PPISP=1, so the patched trainer behaves exactly as before without it. One phone = one camera (camera index 0).
Evaluation keeps "psnr" as the plain render (what the tour's viewer draws), and adds "isp_psnr" (tone curve and lens shading
applied) and the colour-corrected "cc_psnr" the colour-grid runs also report, so the two can be compared like for like.
  python ppisp_patch.py <simple_trainer.py>   ->  prints True / False (False: this trainer version has different lines)"""
import os, sys

MARK = '# ppisp_patch'
HERE = os.path.dirname(os.path.abspath(__file__))
PIP = 'ppisp @ git+https://github.com/nv-tlabs/ppisp.git@v1.2.1'      # the version gsplat main pins; compiles one CUDA kernel
# (text that must occur exactly once, its replacement)
EDITS = [
    ('        self.bil_grid_optimizers = []\n        if cfg.use_bilateral_grid:\n',
     '        self.bil_grid_optimizers = []\n'
     "        self._nm_ppisp = None  # ppisp_patch\n"
     "        if os.environ.get('NM_PPISP') == '1':\n"
     '            import ppisp_patch; self._nm_ppisp = ppisp_patch.make(len(self.trainset), self.device)\n'
     '            self.bil_grid_optimizers = self._nm_ppisp.create_optimizers()\n'
     '        if cfg.use_bilateral_grid:\n'),
    ('        if cfg.use_bilateral_grid:\n            # bilateral grid has a learning rate schedule. Linear warmup for 1000 steps.\n',
     '        if self._nm_ppisp is not None:  # ppisp_patch: its own warm-up and decay; must be stepped every step\n'
     '            schedulers.extend(self._nm_ppisp.create_schedulers(self.bil_grid_optimizers, max_optimization_iters=max_steps))\n'
     '        if cfg.use_bilateral_grid:\n            # bilateral grid has a learning rate schedule. Linear warmup for 1000 steps.\n'),
    ('            if cfg.use_bilateral_grid:\n                grid_y, grid_x = torch.meshgrid(\n',
     '            if self._nm_ppisp is not None:  # ppisp_patch\n'
     '                import ppisp_patch; colors = ppisp_patch.apply(self._nm_ppisp, colors, width, height, image_ids)\n'
     '            if cfg.use_bilateral_grid:\n                grid_y, grid_x = torch.meshgrid(\n'),
    ('            if cfg.use_bilateral_grid:\n                tvloss = 10 * total_variation_loss(self.bil_grids.grids)\n',
     '            if self._nm_ppisp is not None:  # ppisp_patch\n'
     '                loss += self._nm_ppisp.get_regularization_loss()\n'
     '            if cfg.use_bilateral_grid:\n                tvloss = 10 * total_variation_loss(self.bil_grids.grids)\n'),
    ('                metrics["lpips"].append(self.lpips(colors_p, pixels_p))\n                if cfg.use_bilateral_grid:\n                    cc_colors = color_correct(colors, pixels)\n',
     '                metrics["lpips"].append(self.lpips(colors_p, pixels_p))\n'
     '                if self._nm_ppisp is not None:  # ppisp_patch: with the tone curve and lens shading, no per-frame part\n'
     '                    import ppisp_patch; _nm_isp = ppisp_patch.apply(self._nm_ppisp, colors, width, height, None).clamp(0.0, 1.0)\n'
     '                    metrics["isp_psnr"].append(self.psnr(_nm_isp.permute(0, 3, 1, 2), pixels_p))\n'
     '                if cfg.use_bilateral_grid or self._nm_ppisp is not None:\n'
     '                    cc_colors = (color_correct if cfg.use_bilateral_grid else ppisp_patch.cc)(colors, pixels)\n'),
    ('            if cfg.use_bilateral_grid:\n                print(\n',
     '            if cfg.use_bilateral_grid or self._nm_ppisp is not None:  # ppisp_patch\n                print(\n'),
]


def patch(trainer_py):
    """Insert the PPISP hooks (idempotent). Returns False and leaves the file alone unless every edit point is found once."""
    s = open(trainer_py).read()
    if MARK in s: return True
    if any(s.count(a) != 1 for a, _ in EDITS): return False
    for a, b in EDITS: s = s.replace(a, b)
    s = f'import os, sys; sys.path.insert(0, {HERE!r})  {MARK}: where this module lives\n' + s
    open(trainer_py, 'w').write(s); return True


# ---- used by the patched trainer
def make(n_frames, device):
    from ppisp import PPISP, PPISPConfig
    m = PPISP(num_cameras=1, num_frames=n_frames, config=PPISPConfig(use_controller=False)).to(device)
    print(f'[ppisp_patch] PPISP on: {n_frames} frames, 1 camera, controller off', flush=True); return m


def apply(m, colors, width, height, image_ids):
    """colors [1, H, W, 3] through the camera model: pixel centres in pixels (+0.5), as gsplat main passes them. image_ids None
    (a view that was not trained on): no per-frame exposure or colour, only the camera's lens shading and tone curve."""
    import torch
    y, x = torch.meshgrid(torch.arange(height, device=colors.device) + 0.5, torch.arange(width, device=colors.device) + 0.5, indexing='ij')
    out = m(rgb=colors, pixel_coords=torch.stack([x, y], dim=-1), resolution=(width, height), camera_idx=0,
            frame_idx=None if image_ids is None else int(image_ids.reshape(-1)[0].item()))
    return out.reshape(colors.shape)


def cc(colors, pixels):
    from lib_bilagrid import color_correct          # gsplat's own (examples/lib_bilagrid.py): an affine colour fit to the photo
    return color_correct(colors, pixels)


if __name__ == '__main__':
    print(patch(sys.argv[1]))
