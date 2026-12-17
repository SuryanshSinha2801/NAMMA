date -u +%T; rx() { awk -F'[: ]+' '/eth|ens|enp/{s+=$4} NR>2&&!/lo:/{t+=$0~/:/?$3:0} END{print (s>t?s:t)+0}' /proc/net/dev; }
rb() { cat /sys/class/net/*/statistics/rx_bytes 2>/dev/null | awk '{s+=$1} END{print s}'; }
a=$(rb); sleep 20; b=$(rb); echo "network in: $(( (b-a)/20/1000 )) kB/s now"
for u in https://download.pytorch.org/whl/cu128/torch-2.7.1%2Bcu128-cp310-cp310-manylinux_2_28_x86_64.whl https://files.pythonhosted.org/ https://huggingface.co/gpt2/resolve/main/model.safetensors; do echo "$(echo $u | cut -d/ -f3): $(curl -sL -m 12 -r 0-80000000 -o /dev/null -w '%{speed_download}' $u | awk '{printf "%.1f MB/s", $1/1e6}')"; done
du -sm /kaggle/temp/input /kaggle/temp/v3/sfmenv ~/.cache/uv 2>/dev/null; tail -4 /root/w/out/run.log | cut -c1-200; ps -eo etimes,args | grep -E "uv |pip|sfm_" | grep -v grep | cut -c1-110 | head -6
