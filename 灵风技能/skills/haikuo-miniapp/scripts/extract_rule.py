import argparse
import io
import json
import os
import re
import zipfile


def read_text(data):
    return data.decode('utf-8-sig')


def load_source(src):
    result = {'rule': None, 'require': None, 'libs': []}
    if src.lower().endswith('.zip'):
        with zipfile.ZipFile(src) as z:
            names = z.namelist()
            for n in names:
                low = n.lower()
                if low.endswith('rule.json'):
                    result['rule'] = json.loads(read_text(z.read(n)))
                elif low.endswith('require.json'):
                    result['require'] = json.loads(read_text(z.read(n)))
                elif low.endswith('libs.zip'):
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as inner:
                        for m in inner.namelist():
                            result['libs'].append((os.path.basename(m), inner.read(m)))
    else:
        with io.open(src, encoding='utf-8-sig') as f:
            result['rule'] = json.load(f)
    if result['rule'] is None:
        raise ValueError('rule.json not found')
    return result


def comments(code):
    return len(re.findall(r'/\*|(?<!:)/{2}', code))


def strip_js_prefix(code):
    if not isinstance(code, str):
        return ''
    return code[3:] if code.startswith('js:') else code


def write_text(path, text):
    with io.open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def safe(name):
    return re.sub(r'[^0-9A-Za-z_\u4e00-\u9fff.-]', '_', name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('source')
    ap.add_argument('--out', default='')
    ap.add_argument('--name', default='')
    a = ap.parse_args()
    data = load_source(a.source)
    rule = data['rule']
    name = a.name or rule.get('title') or os.path.splitext(os.path.basename(a.source))[0]
    base = name + '-海阔视界'
    out = a.out or os.path.join(os.getcwd(), base + '-extract')
    os.makedirs(out, exist_ok=True)
    pages_dir = os.path.join(out, 'pages')
    libs_dir = os.path.join(out, 'libs')
    os.makedirs(pages_dir, exist_ok=True)
    os.makedirs(libs_dir, exist_ok=True)
    write_text(os.path.join(out, 'rule.json'), json.dumps(rule, ensure_ascii=False, indent=2))
    if data['require'] is not None:
        write_text(os.path.join(out, 'require.json'), json.dumps(data['require'], ensure_ascii=False, indent=2))
    for filename, content in data['libs']:
        with io.open(os.path.join(libs_dir, safe(filename)), 'wb') as f:
            f.write(content)
    segments = ['find_rule', 'searchFind', 'preRule', 'firstHeader', 'detail_find_rule', 'sdetail_find_rule']
    hits = {}
    for key in segments:
        code = strip_js_prefix(rule.get(key, ''))
        if not code:
            continue
        write_text(os.path.join(out, key + '.js'), code)
        hits[key] = comments(code)
    try:
        pages = json.loads(rule.get('pages', '[]'))
    except ValueError:
        pages = []
    if not isinstance(pages, list):
        pages = []
    for i, p in enumerate(pages):
        code = strip_js_prefix(p.get('rule', ''))
        pname = '%02d_%s.js' % (i, safe(str(p.get('path', 'page'))))
        write_text(os.path.join(pages_dir, pname), code)
        hits[pname] = comments(code)
    manifest = {
        'source': os.path.basename(a.source),
        'title': rule.get('title', ''),
        'top_key_count': len(rule),
        'top_keys': sorted(rule.keys()),
        'type': rule.get('type', ''),
        'author': rule.get('author', ''),
        'group': rule.get('group', ''),
        'pages_count': len(pages),
        'pages': [{'path': p.get('path', ''), 'name': p.get('name', ''), 'col_type': p.get('col_type', '')} for p in pages],
        'comment_hits': hits,
        'libs': [n for n, c in data['libs']],
        'output': out
    }
    write_text(os.path.join(out, 'manifest.json'), json.dumps(manifest, ensure_ascii=False, indent=2))
    print('out=' + out)
    print('top_keys=%d pages=%d libs=%d' % (len(rule), len(pages), len(data['libs'])))
    print('type=%s author=%s group=%s' % (rule.get('type', ''), rule.get('author', ''), rule.get('group', '')))
    print('comment_hits=' + json.dumps(hits, ensure_ascii=False))


main()
