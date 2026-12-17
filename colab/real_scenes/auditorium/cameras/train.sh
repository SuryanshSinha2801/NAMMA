cd /w; export OMP_NUM_THREADS=6; . sfm/bin/activate; python export.py $1 3 || exit 1; python hold.py $1/ds; python cache.py $1/ds || exit 1; date; deactivate
. gs/bin/activate; cd gsplat/examples
export TEST_LIST=$1/ds/test.txt SKIP_LIST=$1/ds/skip.txt IMG_CACHE=$1/ds/images.npy
python st.py mcmc --data-dir $1/ds --data-factor 1 --result-dir $1/out --max-steps ${2:-40000} --eval-steps 10000 ${2:-40000} --save-steps ${2:-40000} --save-ply --ply-steps 10000 ${2:-40000} --opacity-reg 0.0 --scale-reg 0.01 --use-fused-bilagrid --strategy.cap-max ${3:-4000000} --strategy.refine-every 100 --strategy.refine-stop-iter 30000 --no-normalize-world-space --disable-viewer --disable-video
echo TRAIN_DONE; date
