p='/w/gs/lib/python3.10/site-packages/gsplat/strategy/mcmc.py'; s=open(p).read()
if 'SCALE_DEAD' not in s:
    s=s.replace("        dead_mask = opacities <= self.min_opacity\n","        dead_mask = opacities <= self.min_opacity\n        import os\n        if float(os.environ.get('SCALE_DEAD', 0)) > 0:\n            dead_mask = dead_mask | (params['scales'].max(dim=-1)[0].exp() < float(os.environ['SCALE_DEAD']))\n"); open(p,'w').write(s)
p='/w/gsplat/examples/st.py'; s=open(p).read()
if 'SCALE_FLOOR' not in s:
    a="            # Run post-backward steps after backward and optimizer"; print('anchor',s.count(a))
    s=s.replace(a,"            if float(os.environ.get('SCALE_FLOOR', 0)) > 0:\n                with torch.no_grad():\n                    self.splats['scales'].clamp_(min=float(np.log(float(os.environ['SCALE_FLOOR']))))\n"+a,1); open(p,'w').write(s)
