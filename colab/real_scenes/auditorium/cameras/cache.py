import sys,os,cv2,numpy as np; from concurrent.futures import ThreadPoolExecutor
d=sys.argv[1]; N=sorted(os.listdir(d+'/images')); A=np.lib.format.open_memmap(d+'/images.npy','w+',np.uint8,(len(N),900,1600,3)); cv2.setNumThreads(1)
def f(i): A[i]=cv2.imread(f'{d}/images/{N[i]}')[:,:,::-1]
with ThreadPoolExecutor(14) as P: list(P.map(f,range(len(N))))
A.flush(); open(d+'/images.npy.txt','w').write('\n'.join(N)); print('CACHE',A.shape)
