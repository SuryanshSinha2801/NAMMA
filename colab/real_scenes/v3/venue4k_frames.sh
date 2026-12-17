# on the owner's AIC machine: stop OUR first job (only our own processes), keep what it made, read the rest of the frames the fast way
K=/kaggle/keep4k; date -u +%H:%M:%S; nvidia-smi --query-gpu=pcie.link.gen.current,pcie.link.width.current --format=csv,noheader; top -bn1 | head -14 | tail -9
mkdir -p $K; rm -rf $K/DONE $K/FAILED $K/images; mkdir -p $K/images
pkill -f /root/w/code/kagglebox.sh; pkill -f 'python -u run.py'; pkill -f dense_frames; pkill -f frames_fast4k; pkill -f keep4k/video.mov; pkill -f namma-in-video; sleep 2; pgrep -fa 'kagglebox|run.py|namma-in-video' | cut -c1-80
[ -d $K/code ] || cp -r /kaggle/temp/v3/repo/colab/real_scenes/final $K/code
[ -f $K/video.mov ] || mv /kaggle/temp/input/namma-in-video/video01.mov $K/video.mov
[ -d $K/warm ] || cp -r /kaggle/temp/input/namma-warm $K/warm; [ -f $K/pick.npz ] || cp /kaggle/temp/input/namma-pick/pick.npz $K/pick.npz
[ -d $K/images_full ] || mv /kaggle/temp/v3/warm_in/images_full $K/images_full
cp /root/frames_fast4k.py $K/code/; cd $K; ls images_full | wc -l; ls -la $K | cut -c1-120; df -h / | tail -1
nohup python3 $K/code/frames_fast4k.py $K/video.mov $K/pick.npz $K/warm/sparse/0 $K > $K/log.txt 2>&1 < /dev/null &
sleep 60; cat $K/log.txt | cut -c1-600; top -bn1 | head -12 | tail -6
