# name, flags..., env by caller
n=$1; shift; cd /w/gsplat/examples; . /w/gs/bin/activate; export OMP_NUM_THREADS=2 TEST_LIST=/w/a/ds/test.txt IMG_CACHE=/w/a/ds/images.npy
python st.py mcmc --data-dir /w/a/ds --data-factor 1 --result-dir /w/x/$n --max-steps 7000 --eval-steps 7000 --save-steps 7000 --save-ply --ply-steps 7000 --opacity-reg 0.0 --strategy.cap-max 1000000 --strategy.refine-stop-iter 6000 --no-normalize-world-space --disable-viewer --disable-video "$@" > /w/log/x_$n.log 2>&1
python /w/score2.py /w/a/ds /w/x/$n/ply/*6999.ply 2>&1 | grep plain | tail -1 >> /w/log/abl.txt
