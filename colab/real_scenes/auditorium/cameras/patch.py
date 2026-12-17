p='/w/gsplat/examples/datasets/colmap.py'; s=open(p).read()
if 'IMG_CACHE' not in s:
    s=s.replace('''        if split == "train":
            self.indices = indices[indices % self.parser.test_every != 0]
        else:
            self.indices = indices[indices % self.parser.test_every == 0]
''','''        if os.environ.get("TEST_LIST"):
            hold = set(open(os.environ["TEST_LIST"]).read().split())
            t = np.array([n in hold for n in self.parser.image_names])
            self.indices = indices[~t] if split == "train" else indices[t]
        elif split == "train":
            self.indices = indices[indices % self.parser.test_every != 0]
        else:
            self.indices = indices[indices % self.parser.test_every == 0]
        self.cache = None
        if os.environ.get("IMG_CACHE"):
            self.cache = np.load(os.environ["IMG_CACHE"], mmap_mode="r")
            self.where = {n: i for i, n in enumerate(open(os.environ["IMG_CACHE"] + ".txt").read().split())}
''')
    s=s.replace('        image = imageio.imread(self.parser.image_paths[index])[..., :3]\n','''        if self.cache is not None:
            image = np.array(self.cache[self.where[self.parser.image_names[index]]])
        else:
            image = imageio.imread(self.parser.image_paths[index])[..., :3]
''',1); open(p,'w').write(s)
p='/w/gsplat/examples/simple_trainer.py'; s=open(p).read(); q=s.replace('if cfg.use_bilateral_grid:\n                    cc_colors','if cfg.use_bilateral_grid or cfg.use_fused_bilagrid:\n                    cc_colors').replace('''            if cfg.use_bilateral_grid:
                print(
                    f"PSNR''','''            names = [self.valset.parser.image_names[k] for k in self.valset.indices]
            json.dump({k: {n: float(x) for n, x in zip(names, v)} for k, v in metrics.items()}, open(f"{self.stats_dir}/each_{stage}_step{step:04d}.json", "w"))
            if cfg.use_bilateral_grid or cfg.use_fused_bilagrid:
                print(
                    f"PSNR''').replace('imageio.imwrite(\n                    f"{self.render_dir}/{stage}_step{step}_{i:04d}.png"','imageio.imwrite(\n                    f"{self.render_dir}/{stage}_step{step}_{i:04d}.jpg"')
print('changes',sum(a!=b for a,b in zip(s.split('\n'),q.split('\n'))),'import json' in q,'stats_dir' in q); open('/w/gsplat/examples/st.py','w').write(q)
