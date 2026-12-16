# Read-only look at a machine (16 Dec 11:00): what is running, what has arrived, how fast its network is. Changes nothing.
echo "== up $(uptime | sed 's/.*up/up/' | cut -c1-60)"
nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total --format=csv,noheader | head -2
echo "cores $(nproc), RAM $(free -g | awk '/Mem/{print $2" GB, free "$7" GB"}'), disk $(df -h / | tail -1 | awk '{print $3" used, "$4" free"}')"
echo "== our processes"; ps -eo etimes,pcpu,rss,args --sort=-etimes | grep -E "sshd: root|tar |kagglebox|run.py|pip|apt|curl|python|simple_trainer" | grep -v grep | cut -c1-170 | head -14
echo "== /root/w"; ls -la /root/w 2>/dev/null | head -12; du -sh /root/w 2>/dev/null; ls /root/w/code 2>/dev/null | wc -l
echo "== job logs"; ls -la /root/w/out 2>/dev/null | head; tail -n 6 /root/w/out/setup.log 2>/dev/null | cut -c1-200; tail -n 8 /root/w/out/log.txt 2>/dev/null | cut -c1-200
echo "== run log"; cat /root/w/out/run.log 2>/dev/null | tr '\r' '\n' | grep -a -v -E 'it/s|s/it|%\||non monotonically increasing|https?://' | tail -n 14 | cut -c1-220
echo "== trainer"; ls -t /kaggle/temp/v3/*.log 2>/dev/null | head -3; for f in $(ls -t /kaggle/temp/v3/*.log 2>/dev/null | head -1); do tail -c 600 $f | tr '\r' '\n' | tail -n 2 | cut -c1-200; done
echo "== network"; curl -s -o /dev/null -m 25 -w "download from a CDN: %{speed_download} bytes/s, %{time_total}s\n" https://speed.cloudflare.com/__down?bytes=30000000 || echo "download test failed"
curl -s -o /dev/null -m 15 -w "huggingface.co reached in %{time_total}s (%{http_code})\n" https://huggingface.co/api/models/gpt2 || echo "huggingface not reached"
echo "== camera solve (sfm_seq)"; for f in /kaggle/temp/v3/sfm.log; do [ -f $f ] || continue; tr '\r' '\n' < $f | grep -a -E "pieces of the walk|coarse solve:|loop pairs|registered [0-9]+ of|^SFM |frames [0-9]+ \|" | tail -n 8 | cut -c1-700; echo "progress: $(tr '\r' '\n' < $f | grep -a "Reconstruction" | tail -n 1 | cut -c1-110)"; done
