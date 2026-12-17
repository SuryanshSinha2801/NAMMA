import sys,numpy as np; from plyfile import PlyData,PlyElement
v=PlyData.read(sys.argv[1])['vertex'].data; s=np.stack([v[f'scale_{i}'] for i in range(3)],1); o=1/(1+np.exp(-v['opacity'])); m=s.max(1); mid=np.sort(s,1)[:,1]
print('log scale max pct',np.percentile(m,[0,5,25,40,50,60,75,95,100]).round(1),'min',np.percentile(s.min(1),[0,5,25,50,75,100]).round(1)); print('max SH',max(np.abs(v[f'f_rest_{i}']).max() for i in range(45)),'dc',np.abs(v['f_dc_0']).max(),'finite',all(np.isfinite(v[n]).all() for n in v.dtype.names))
k=(o>.02)&(m>np.log(5e-4))&(mid>np.log(1e-4)); a=v[k].copy()
for i in range(3): a[f'scale_{i}']=np.maximum(a[f'scale_{i}'],np.log(2e-4))
print('kept',k.sum(),'of',len(k),'visible opacity of dropped-for-size',((o>.02)&~k).sum()); PlyData([PlyElement.describe(a,'vertex')]).write(sys.argv[2])
