import PyNvVideoCodec as nvc, time, torch
d=nvc.CreateSimpleDecoder if hasattr(nvc,'CreateSimpleDecoder') else None
print(nvc.__version__ if hasattr(nvc,'__version__') else '', [x for x in dir(nvc) if 'ecod' in x][:20])
D=nvc.SimpleDecoder('/w/v/5305.mov',gpu_id=0,use_device_memory=True,output_color_type=nvc.OutputColorType.NATIVE)
print(len(D)); t=time.time(); f=D.get_batch_frames_by_index(list(range(3000,3060))) ; print('60 frames',time.time()-t); x=torch.from_dlpack(f[0]); print(x.shape,x.dtype)
