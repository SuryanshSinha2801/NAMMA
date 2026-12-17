import sys,os
d=sys.argv[1]; N=sorted(os.listdir(d+'/images')); L=len(N)
single=[N[i] for i in range(40,L,80)]
st=[int(L*f) for f in (.11,.3,.47,.66,.83,.93)]; stretch=[x for s in st for x in N[s:s+24:2]]; drop=[x for s in st for x in N[s+1:s+24:2]]
open(d+'/test.txt','w').write('\n'.join(sorted(set(single+stretch)))); open(d+'/stretch.txt','w').write('\n'.join(stretch)); open(d+'/skip.txt','w').write('\n'.join(drop))
print('frames',L,'single held-out',len(single),'stretch held-out',len(stretch),'also kept out of training',len(drop))
