"""The packed viewer script (12 Dec): head() puts the loader in once, renews it on a page built before, and gzip_js writes a
gzip file that unpacks to index.js."""
import gzip, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'colab', 'real_scenes', 'final'))
import make_tour

PAGE = ("<html><head><title>t</title></head><body><script type=\"module\">\n"
        "            import { createViewer } from './index.js';\n            const { options } = window.sse;\n</script></body></html>")


def test_loader_once_and_renewed():
    h = make_tour.head(PAGE, 'lod')
    assert h.count('index.js.gzb') == 1 and "import { createViewer } from" not in h
    v1 = re.search(r"const v = '([0-9a-f]+)'", h).group(1)
    h2 = make_tour.head(h, 'lod')                                       # a page updated again: one loader, new version
    assert h2.count('index.js.gzb') == 1 and h2.count('const { createViewer }') == 1
    assert re.search(r"const v = '([0-9a-f]+)'", h2).group(1) != v1
    assert 'return await import(p);' in h2                              # the plain script stays the fallback


def test_loader_on_a_page_with_a_versioned_import():
    old = PAGE.replace("'./index.js'", "'./index.js?v=abc123'")
    h = make_tour.head(old, 'cply')
    assert h.count('index.js.gzb') == 1 and "from './index.js" not in h


def test_gzip_js(tmp_path):
    src = b'export const createViewer = 1;\n' * 5000
    (tmp_path / 'index.js').write_bytes(src)
    n = make_tour.gzip_js(str(tmp_path))
    assert n and n < len(src) and gzip.decompress((tmp_path / 'index.js.gzb').read_bytes()) == src
    assert make_tour.gzip_js(str(tmp_path / 'none')) is None
