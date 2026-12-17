cd /w; . sfm/bin/activate; until grep -q "FRAMES_DONE\|Error" log/frames.log; do sleep 2; done; tail -n 1 log/frames.log; date
export OMP_NUM_THREADS=3; python data.py /w/b all || exit 1; date; OMP_NUM_THREADS=12 python sfm.py /w/b || exit 1; date; OMP_NUM_THREADS=6 python run_refine.py /w/b; date; echo FULL_DONE
