. /w/gs/bin/activate; cd /w/gsplat/examples; export OMP_NUM_THREADS=2 NW=8 TEST_LIST=/w/b/ds/test.txt SKIP_LIST=/w/b/ds/skip.txt IMG_CACHE=/w/b/ds/images.npy SCALE_DEAD=7e-4 SCALE_FLOOR=1e-4
python st.py mcmc --data-dir /w/b/ds --data-factor 1 --result-dir /w/c/out --max-steps 60000 --eval-steps 20000 40000 60000 --save-steps 60000 --save-ply --ply-steps 40000 60000 --opacity-reg 0.0 --scale-reg 0.0 --strategy.cap-max 3000000 --strategy.refine-every 100 --strategy.refine-stop-iter 52000 --no-normalize-world-space --disable-viewer --disable-video
echo TRAIN_DONE; date
