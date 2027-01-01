import argparse
import datetime
import io
import json


def load(path):
    with io.open(path, encoding='utf-8') as f:
        return f.read()


def opt(path):
    return load(path) if path else ''


def strip_comments(src):
    out = []
    i = 0
    n = len(src)
    state = 'code'
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ''
        if state == 'code':
            if c == "'" or c == '"' or c == '`':
                state = {'\'': 'sq', '"': 'dq', '`': 'tpl'}[c]
                out.append(c)
                i += 1
            elif c == '/' and nxt == '/':
                state = 'line'
                i += 2
            elif c == '/' and nxt == '*':
                state = 'block'
                i += 2
            else:
                out.append(c)
                i += 1
        elif state in ('sq', 'dq', 'tpl'):
            out.append(c)
            if c == '\\' and nxt:
                out.append(nxt)
                i += 2
                continue
            if (state == 'sq' and c == "'") or (state == 'dq' and c == '"') or (state == 'tpl' and c == '`'):
                state = 'code'
            i += 1
        elif state == 'line':
            if c == '\n':
                out.append('\n')
                state = 'code'
            i += 1
        else:
            if c == '*' and nxt == '/':
                state = 'code'
                i += 2
            else:
                if c == '\n':
                    out.append('\n')
                i += 1
    return ''.join(out)


def jsrule(code):
    if not code:
        return ''
    if code.startswith('js:'):
        code = code[3:]
    return 'js:' + strip_comments(code)


def build(args):
    ep = args.engine_path
    ui_path = args.ui_path
    engine = strip_comments(load(args.engine))
    ui = strip_comments(load(args.ui)).replace('$.require("engine")', '$.require("' + ep + '")')
    if 'BRAND_TEXT' not in ui:
        raise ValueError('UI missing BRAND_TEXT watermark block')
    pages = [
        {'path': ep, 'rule': 'js:' + engine, 'name': 'gz引擎', 'col_type': args.col_type},
        {'path': ui_path, 'rule': 'js:' + ui, 'name': 'UILib', 'col_type': args.col_type}
    ]
    if args.push:
        pages.append({'path': 'push', 'rule': 'js:' + strip_comments(load(args.push)), 'name': 'TVBox推送', 'col_type': args.col_type})
    d = {
        'last_chapter_rule': '',
        'title': args.title,
        'author': 'TG-灵风',
        'url': 'hiker://empty',
        'version': args.version,
        'col_type': args.col_type,
        'class_name': '',
        'type': 'video',
        'class_url': '',
        'area_name': '',
        'area_url': '',
        'sort_name': '',
        'year_name': '',
        'sort_url': '',
        'year_url': '',
        'find_rule': jsrule(args.find_rule) or 'js:$.require("' + ep + '").home()',
        'search_url': args.search_url,
        'group': '影视',
        'searchFind': jsrule(args.search_find) or 'js:putMyVar(\'keyword\', MY_KEYWORD||getParam(\'kw\'));$.require("' + ep + '").search()',
        'detail_col_type': args.detail_col_type,
        'detail_find_rule': jsrule(args.detail_find_rule) or 'js:$.require("' + ep + '").detail()',
        'sdetail_col_type': args.sdetail_col_type,
        'sdetail_find_rule': args.sdetail_find_rule,
        'ua': args.ua,
        'preRule': jsrule(opt(args.pre_rule)),
        'pages': json.dumps(pages, ensure_ascii=False),
        'icon': args.icon,
        'proxy': ''
    }
    with io.open(args.out, 'w', encoding='utf-8') as f:
        f.write(json.dumps(d, ensure_ascii=False, indent=2))
    print('%s keys=%d pages=%d' % (args.out, len(d), len(pages)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--title', required=True)
    ap.add_argument('--engine', required=True)
    ap.add_argument('--ui', required=True)
    ap.add_argument('--push', default='')
    ap.add_argument('--out', required=True)
    ap.add_argument('--engine-path', default='gz')
    ap.add_argument('--ui-path', default='uir')
    ap.add_argument('--icon', default='')
    ap.add_argument('--ua', default='mobile')
    ap.add_argument('--version', type=int, default=int(datetime.date.today().strftime('%Y%m%d')))
    ap.add_argument('--pre-rule', default='')
    ap.add_argument('--search-find', default='')
    ap.add_argument('--find-rule', default='')
    ap.add_argument('--detail-find-rule', default='')
    ap.add_argument('--search-url', default='hiker://empty?kw=**')
    ap.add_argument('--col-type', default='movie_3')
    ap.add_argument('--detail-col-type', default='text_3')
    ap.add_argument('--sdetail-col-type', default='*')
    ap.add_argument('--sdetail-find-rule', default='*')
    args = ap.parse_args()
    build(args)


main()
