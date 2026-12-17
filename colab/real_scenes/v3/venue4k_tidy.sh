# stop an older copy of OUR job (started before 10:46:30 UTC) if it still runs beside the new one; measure the frame readers
L=$(date -u -d '10:46:30' +%s); date -u +%H:%M:%S
for p in $(pgrep -f 'kagglebox.sh|run\.py'); do [ $p = $$ ] && continue; n=$(tr '\0' ' ' < /proc/$p/cmdline | cut -c1-60); t=$(( $(date +%s) - $(ps -o etimes= -p $p) )); case "$n" in "bash /root/w/code/kagglebox.sh"*|"python -u run.py"*) if [ $t -lt $L ]; then echo "old, stopped: $n"; kill $p; else echo "new, kept: $n $(date -u -d @$t +%H:%M:%S)"; fi;; esac; done
cat /sys/fs/cgroup/cpu.max 2>/dev/null || cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us; uptime
r() { for p in $(pgrep -x ffmpeg); do echo "$p $(awk '/rchar/{print $2}' /proc/$p/io)"; done; }
r > /tmp/r1; sleep 20; r > /tmp/r2; paste -d' ' /tmp/r1 /tmp/r2 | awk '{d=($4-$2)/20/162700; s+=d; print "reader",$1,"video frames/s",d," read so far GB",$4/1e9} END{print "all",s}'
echo frames done $(ls /kaggle/keep4k/images | wc -l) of 2276; tail -1 /root/w/out/log.txt; tail -3 /root/w/out/run.log | cut -c1-200; grep "session budget" /root/w/out/run.log | cut -c1-120
