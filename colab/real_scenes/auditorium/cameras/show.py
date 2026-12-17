import cv2,json,sys,glob,numpy as np
o,step,ds=sys.argv[1:4]; e=json.load(open(sorted(glob.glob(f'{o}/stats/each_val_step{step}*.json'))[0])); st=set(open(f'{ds}/stretch.txt').read().split()); n=list(e['psnr'])
for k in e: print(k,'all',np.mean(list(e[k].values())).round(3),'single',np.mean([e[k][x] for x in n if x not in st]).round(3),'stretch',np.mean([e[k][x] for x in n if x in st]).round(3), 'video1',np.mean([e[k][x] for x in n if x[:2]=='v1']).round(3),'video2',np.mean([e[k][x] for x in n if x[:2]=='v2']).round(3))
P=np.array([e['psnr'][x] for x in n]); print('pct 5/25/50/75/95/max',np.percentile(P,[5,25,50,75,95,100]).round(1),'share above 30:',(P>30).mean().round(2))
q=np.argsort(P); R=[]
for f in (.03,.2,.4,.6,.8,.97):
    i=q[int(f*(len(q)-1))]; im=cv2.resize(cv2.imread(f'{o}/renders/val_step{step}_{i:04d}.jpg'),(1600,450),interpolation=3); R.append(cv2.putText(im,f'{P[i]:.1f} dB {n[i]}',(10,40),0,1,(0,0,255),2))
cv2.imwrite('/w/t/v.jpg',np.vstack(R),[1,86])
