import sys,numpy as np; from plyfile import PlyData,PlyElement
v=PlyData.read(sys.argv[1])['vertex'].data; X=np.stack([v['x'],v['y'],v['z']],1); z=np.load('/w/run1/ba.npz'); c=z['c'][z['have']]; P=z['X']; lo,hi=np.percentile(P,1,0)-4,np.percentile(P,99,0)+4; s=np.exp(np.stack([v[f'scale_{i}'] for i in range(3)],1)).max(1)
print('extent before',np.ptp(X,0),'biggest splat',s.max(),'| over 2 units',(s>2).sum()); k=((X>lo)&(X<hi)).all(1)&(s<2); print('kept',k.sum(),'of',len(k),'extent after',np.ptp(X[k],0)); PlyData([PlyElement.describe(v[k],'vertex')]).write(sys.argv[2])
