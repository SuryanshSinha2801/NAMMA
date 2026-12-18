# Auditorium (final round, 17 December 2026)

Code used to build the auditorium model from two iPhone videos and to prepare its web tour. It is kept as it was run: paths such as `/w` are the rented GPU's, and the page scripts expect our own storage and tokens.

## `cameras/`: where each frame was taken, then training

Rows of identical seats confuse standard camera software. These scripts use the rotation the iPhone stores with every frame.

| File | What it does |
| --- | --- |
| `frames.py` | Picks sharp frames using the gyro, one fixed HDR to normal colour conversion |
| `gyrotest.py` | Checks the phone's rotation against the pictures |
| `match.py`, `data.py` | Features and matches; leaves out repeating things (seats, floor, ceiling lights) at first |
| `sfm.py`, `ba.py`, `refine.py`, `dense.py`, `run_refine.py` | Camera positions from matches and gyro, then bundle adjustment on the GPU |
| `export.py`, `hold.py`, `cache.py` | Even brightness, training folder, left-out test photos |
| `st.py`, `colmap.py`, `train.sh`, `train2.sh` | Training. `st.py` and `colmap.py` are changed copies of the [gsplat](https://github.com/nerfstudio-project/gsplat) 1.5.3 examples (Apache-2.0) |
| `score.py`, `score2.py`, `prune.py`, `stray.py` | Scores and clean-up |

Order: `setup.sh`, `frames.py`, `full.sh`, `train.sh`.

## `page/`: the web tour

`chunks.py` splits the model into pieces that load as you move, `putlod.py` adds them to the tour, `patch.py`, then `patch_hq.py` (17 Dec night: sharp and fast phone setup, Fast off lasts one visit only), make the phone pages, and `putlow.py` publishes them. `look.py`, `two.py` and `three.py` publish copies.

Raw videos: <https://huggingface.co/datasets/anasrazy/namma-final-submission>
