# 17 Dec 03:50: the QA script on the machine is replaced by the repository's (it now writes the model out FIRST), before the
# running training ends. The script runs as a subprocess after training, so the new file is the one that runs.
F=/kaggle/temp/v3/repo/colab/real_scenes/final/v3_qa.py; ls -la $F || { echo "no such file"; exit 0; }
cp $F /root/v3_qa.before.py
curl -fsSL --retry 5 "https://raw.githubusercontent.com/RazyAnas/NAMMA/round3/finale/colab/real_scenes/final/v3_qa.py?t=$(date +%s)" -o /root/v3_qa.new.py && python3 -c "import ast; ast.parse(open('/root/v3_qa.new.py').read())" && grep -c "model written first" /root/v3_qa.new.py && cp /root/v3_qa.new.py $F && echo "QA SCRIPT REPLACED"
grep -c "model written first" $F
tr '\r' '\n' < /kaggle/temp/v3/full.log | grep "loss=" | tail -1 | cut -c1-140; tr '\r' '\n' < /kaggle/temp/v3/full.log | grep -o "Step [0-9]*: Relocated [0-9]* GSs" | tail -2; ls -la /kaggle/temp/v3/full/ply/ 2>/dev/null | tail -4; nvidia-smi --query-gpu=memory.used --format=csv,noheader; df -h / | tail -1; free -g | sed -n 2p
