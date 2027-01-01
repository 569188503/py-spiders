const fs = require('fs');
const vm = require('vm');

const file = process.argv[2];
const catsFile = process.argv[3] || '';
const rows = [];

function add(name, ok, detail) {
  rows.push({ name: name, ok: ok === null ? null : !!ok, detail: detail === undefined ? '' : String(detail) });
}

function commentHits(code) {
  let n = 0;
  let i = 0;
  let state = 'code';
  while (i < code.length) {
    const c = code[i];
    const x = code[i + 1] || '';
    if (state === 'code') {
      if (c === "'" || c === '"' || c === '`') {
        state = c === "'" ? 'sq' : c === '"' ? 'dq' : 'tpl';
        i++;
      } else if (c === '/' && x === '/') {
        n++;
        state = 'line';
        i += 2;
      } else if (c === '/' && x === '*') {
        n++;
        state = 'block';
        i += 2;
      } else i++;
    } else if (state === 'sq' || state === 'dq' || state === 'tpl') {
      if (c === '\\' && x) { i += 2; continue; }
      if ((state === 'sq' && c === "'") || (state === 'dq' && c === '"') || (state === 'tpl' && c === '`')) state = 'code';
      i++;
    } else if (state === 'line') {
      if (c === '\n') state = 'code';
      i++;
    } else {
      if (c === '*' && x === '/') { state = 'code'; i += 2; }
      else i++;
    }
  }
  return n;
}

if (!file) {
  console.log('usage: node selftest.js <rule.json> [categories.json]');
  process.exit(2);
}

let d;
try {
  d = JSON.parse(fs.readFileSync(file, 'utf8'));
} catch (e) {
  console.log('FAIL | json parse | ' + e.message);
  process.exit(1);
}

add('top keys = 28', Object.keys(d).length === 28, 'keys=' + Object.keys(d).length);
add('type hardcoded', d.type === 'video', d.type);
add('author hardcoded', d.author === 'TG-灵风', d.author);
add('group hardcoded', d.group === '影视', d.group);
add('col_type movie_3', d.col_type === 'movie_3', d.col_type);
add('detail_col_type text_3', d.detail_col_type === 'text_3', d.detail_col_type);
add('sdetail wildcard', d.sdetail_col_type === '*' && d.sdetail_find_rule === '*', d.sdetail_col_type + '/' + d.sdetail_find_rule);
add('entry find_rule', /^\s*js:\$\.require\("[^"]+"\)\.home\(\)/.test(d.find_rule || ''), d.find_rule);
add('entry detail_find_rule', /^\s*js:\$\.require\("[^"]+"\)\.detail\(\)/.test(d.detail_find_rule || ''), d.detail_find_rule);
add('entry searchFind', /putMyVar\('keyword'/.test(d.searchFind || '') && /\.search\(\)/.test(d.searchFind || ''), d.searchFind);
add('search_url', d.search_url === 'hiker://empty?kw=**', d.search_url);
add('preRule empty', d.preRule === '', JSON.stringify(d.preRule));
add('proxy empty', d.proxy === '', JSON.stringify(d.proxy));

let pages = [];
try { pages = JSON.parse(d.pages); } catch (e) { pages = []; }
add('pages is array of 3', Array.isArray(pages) && pages.length === 3, 'count=' + pages.length);
add('page paths', pages.map(function (p) { return p.path; }).join(',') === 'gz,uir,push', pages.map(function (p) { return p.path; }).join(','));
add('page rules js prefix', pages.every(function (p) { return typeof p.rule === 'string' && p.rule.indexOf('js:') === 0; }), pages.map(function (p) { return String(p.rule).slice(0, 3); }).join(','));
add('page col_type', pages.every(function (p) { return p.col_type === 'movie_3'; }), pages.map(function (p) { return p.col_type; }).join(','));

const jsFields = ['find_rule', 'searchFind', 'detail_find_rule', 'preRule', 'sdetail_find_rule'];
let comments = 0;
jsFields.forEach(function (k) { comments += commentHits(String(d[k] || '').replace(/^js:/, '')); });
pages.forEach(function (p) { comments += commentHits(String(p.rule).slice(3)); });
add('zero comments in all JS', comments === 0, 'hits=' + comments);

const allCode = pages.map(function (p) { return String(p.rule); }).join('\n');
const testHits = (allCode.match(/describe\(|\bit\(|assert\(|\bmock\b|\bstub\b|selftest/gi) || []).length;
add('no test code', testHits === 0, 'hits=' + testHits);

const uiCode = (pages.filter(function (p) { return p.path === 'uir'; })[0] || {}).rule || '';
const gzCode = (pages.filter(function (p) { return p.path === 'gz'; })[0] || {}).rule || '';
add('BRAND_TEXT present', uiCode.indexOf("BRAND_TEXT = 'TG-灵风'") >= 0, 'TG-灵风');
add('brandMark present', /function brandMark\(/.test(uiCode), 'brandMark');
add('stampItems present', /function stampItems\(/.test(uiCode), 'stampItems');
add('stampItems covers outputs', (uiCode.match(/setResult\(stampItems\(/g) || []).length >= 3, 'calls=' + (uiCode.match(/setResult\(stampItems\(/g) || []).length);

const legacy = ['brandTargets', 'BRAND_FRAMES', 'BRAND_TICK', 'tgbrand_k', 'startBrand', 'coverWatermark', '✦', '✧', '✳', 'text_icon', 'pic_url: icon', '▍'];
const legacyHits = legacy.filter(function (k) { return uiCode.indexOf(k) >= 0; });
add('legacy watermark cleared', legacyHits.length === 0, legacyHits.join(',') || 'none');

const secStart = uiCode.indexOf('UI.sectionTitle = function');
const secEnd = uiCode.indexOf('UI.topBtns = function');
const secSeg = secStart >= 0 && secEnd > secStart ? uiCode.slice(secStart, secEnd) : '';
add('sectionTitle exists', secSeg.length > 0, 'bytes=' + secSeg.length);
add('sectionTitle no raw HTML', (secSeg.match(/<\/?(b|small|span|font)\b|&nbsp;/gi) || []).length === 0, 'hits=' + (secSeg.match(/<\/?(b|small|span|font)\b|&nbsp;/gi) || []).length);
add('sectionTitle single text_1', secSeg.indexOf("'text_1'") >= 0 && secSeg.indexOf("'scroll_button'") < 0, 'text_1=' + secSeg.indexOf("'text_1'"));
add('engine full line capture', gzCode.indexOf('lines: lines') >= 0 && gzCode.indexOf('cloudSets') >= 0, 'lines: lines');
add('play url direct mark', /_playUrl: function/.test(gzCode) && gzCode.indexOf('#isVideo=true#') >= 0, 'play url mark');
add('play url no top parse key', !Object.prototype.hasOwnProperty.call(d, 'parse') && gzCode.indexOf('#parse=0#') < 0, 'no parse key');
add('episodes carry source', /source: cs\.name/.test(gzCode), 'source');
add('failed episode keeps toast', /url: 'toast:\/\/解析失败'/.test(gzCode), 'toast kept');

const detStart = uiCode.indexOf('UI.renderDetail = function');
const detEnd = uiCode.indexOf('UI.tvboxUI = function');
const detSeg = detStart >= 0 && detEnd > detStart ? uiCode.slice(detStart, detEnd) : '';
const lineTitleRow = detSeg.match(/d\.push\(\{ title: line\.name[\s\S]{0,200}?col_type: '([A-Za-z0-9_]+)' \}\)/);
add('line title row centered', !!lineTitleRow && lineTitleRow[1] === 'text_center_1', lineTitleRow ? lineTitleRow[1] : 'not found');
add('line title row clean', !!lineTitleRow && !/<\/?(b|small|span|font)\b|&nbsp;|\burl\s*:|\bextra\s*:/.test(lineTitleRow[0]), lineTitleRow ? 'ok' : 'not found');
add('single episode centers ct', /var single = eps\.length === 1/.test(detSeg) && /var ct = single \? .text_center_1./.test(detSeg), 'single rule');
add('multi episode grid kept', detSeg.indexOf("'text_5'") >= 0 && detSeg.indexOf("'text_4'") >= 0 && detSeg.indexOf("'text_3'") >= 0 && detSeg.indexOf("'text_2'") >= 0, 'grid types kept');
add('no single line cur read', !/var cur = parseInt\(getMyVar\('sd_line'/.test(detSeg) && !/if \(cur < 0/.test(detSeg), 'no cur');
add('all lines expanded', /for \(var li2 = 0; li2 < lines\.length; li2\+\+\)/.test(detSeg) && !/li2 !== cur/.test(detSeg) && !/lines\[cur\]/.test(detSeg), 'full loop');
add('line titles no switch url', !/putMyVar\('sd_line', String\(idx\)\)/.test(detSeg) && !/row\.url\s*=/.test(detSeg), 'no switch');
add('no line switch buttons', !/names\.length > 1/.test(detSeg) && detSeg.indexOf('✓ ') < 0 && !/title: UI\.hi|title: \(active/.test(detSeg), 'removed');

if (catsFile && fs.existsSync(catsFile)) {
  try {
    const cats = JSON.parse(fs.readFileSync(catsFile, 'utf8'));
    add('navs match site', Array.isArray(cats.cats) && cats.cats.length > 0, 'cats=' + (cats.cats || []).length);
    add('filters match site', Array.isArray(cats.cats) && cats.cats.every(function (c) { return Array.isArray(c.subs); }), 'ok');
  } catch (e) {
    add('categories json', false, e.message);
  }
} else {
  add('navs match site', null, 'no --categories');
  add('filters match site', null, 'no --categories');
}

function makeContext(map) {
  const calls = { results: [], pre: [], errors: [] };
  function dollar(s) {
    return {
      lazyRule: function () { return 'hiker://empty'; },
      rule: function () { return 'hiker://empty'; },
      toString: function () { return ''; }
    };
  }
  dollar.require = function (name) { return map[name] || {}; };
  dollar.exports = null;
  dollar.toString = function () { return ''; };
  dollar.extend = function () {};
  const ctx = {
    $: dollar,
    console: console,
    Math: Math,
    JSON: JSON,
    Date: Date,
    String: String,
    Number: Number,
    Array: Array,
    Object: Object,
    parseInt: parseInt,
    encodeURIComponent: encodeURIComponent,
    decodeURIComponent: decodeURIComponent,
    fetch: function () { return ''; },
    request: function () { return ''; },
    batchFetch: function () { return []; },
    setResult: function (x) { calls.results.push(x); },
    setPreResult: function (x) { calls.pre.push(x); },
    setError: function (x) { calls.errors.push(x); },
    getItem: function (k, v) { return k === 'banner_on' || k === 'tvbox_on' ? 'false' : (v === undefined ? '' : v); },
    setItem: function () {},
    getVar: function (k, v) { return v === undefined ? '' : v; },
    putVar: function () {},
    getMyVar: function (k, v) { if (k === 'sd_cls') return ctx.sdCls || ''; if (k === 'sd_line') return ctx.sdLine === undefined ? (v === undefined ? '' : v) : ctx.sdLine; return v === undefined ? '' : v; },
    putMyVar: function () {},
    clearMyVar: function () {},
    refreshPage: function () {},
    registerTask: function () {},
    unRegisterTask: function () {},
    updateItem: function () {},
    findItem: function () { return { title: '' }; },
    getParam: function () { return ''; },
    getIP: function () { return '127.0.0.1'; },
    storage0: { getItem: function () { return '0'; }, setItem: function () {} },
    input: '',
    MY_PAGE: 1,
    MY_URL: '',
    MY_KEYWORD: '',
    MY_RULE: {},
    java: {},
    javax: {}
  };
  return { ctx: ctx, calls: calls, dollar: dollar };
}

const map = {};
const ctxs = {};
let runError = '';
pages.forEach(function (p) {
  const made = makeContext(map);
  ctxs[p.path] = made;
  try {
    vm.runInNewContext(String(p.rule).slice(3), made.ctx, { timeout: 5000 });
    if (made.dollar.exports && typeof made.dollar.exports === 'object') map[p.path] = made.dollar.exports;
  } catch (e) {
    runError += p.path + ': ' + e.message + '; ';
  }
});
add('pages execute', runError === '', runError || 'modules=' + Object.keys(map).join(','));
add('engine exports', !!map.gz && typeof map.gz.home === 'function', map.gz ? 'home/search/detail=' + ['home', 'search', 'detail'].every(function (k) { return typeof map.gz[k] === 'function'; }) : 'not found');
add('ui exports', !!map.uir && ['renderHome', 'renderSearch', 'renderDetail'].every(function (k) { return typeof map.uir[k] === 'function'; }), map.uir ? 'renderHome/Search/Detail' : 'not found');
if (map.gz && typeof map.gz._playUrl === 'function') {
  const pu1 = map.gz._playUrl('http://x/a.m3u8');
  const pu2 = map.gz._playUrl(pu1);
  add('play url runtime mark', /^https?:\/\//.test(pu1) && /#isVideo=true#$/.test(pu1) && pu1.indexOf('http://x/a.m3u8') === 0, 'mark');
  add('play url idempotent', pu1 === pu2, 'idem');
  add('play url rejects non direct', map.gz._playUrl('') === '' && map.gz._playUrl('video://x') === '' && map.gz._playUrl('toast://解析失败') === '', 'reject');
} else {
  add('play url runtime mark', false, 'no _playUrl');
  add('play url idempotent', false, 'no _playUrl');
  add('play url rejects non direct', false, 'no _playUrl');
}

let covers = 0;
let badDesc = 0;
let arrayResults = 0;
if (map.uir) {
  const detailData = {
    poster: { title: '片五', pic: 'http://x/5.jpg', desc: '导演：某' },
    intro: '简介',
    meta: ['导演：某'],
    referer: 'http://x/',
    lines: [{ name: '云播2', episodes: [{ name: 'HD中字', url: 'http://x/1.m3u8' }] }, { name: '云播1', episodes: [{ name: '1', url: 'http://x/2.m3u8' }, { name: '2', url: 'http://x/3.m3u8' }] }],
    lineNames: ['云播2', '云播1'],
    curLine: 0, sortable: true, tvboxShow: false
  };
  const samples = [
    function () {
      return map.uir.renderHome({
        navs: [{ id: '1', title: '电影' }, { id: '2', title: '电视剧' }],
        sections: [{ title: '院线热映', items: [{ title: '片一', pic: 'http://x/1.jpg', desc: '2026', url: 'hiker://empty' }, { title: '片二', pic: 'http://x/2.jpg', desc: '', url: 'hiker://empty' }] }],
        search: { placeholder: '搜索' },
        page: '1', hasMore: false
      });
    },
    function () {
      ctxs.uir.ctx.sdCls = '1';
      return map.uir.renderHome({
        navs: [{ id: '1', title: '电影' }],
        listItems: [{ title: '片三', pic: 'http://x/3.jpg', desc: '更新至12集', url: 'hiker://empty' }],
        filters: [], page: '1', hasMore: false, clsName: '电影 · 全部', search: null
      });
    },
    function () {
      return map.uir.renderSearch({ items: [{ title: '片四', pic: 'http://x/4.jpg', desc: 'HD', url: 'hiker://empty' }] });
    },
    function () {
      ctxs.uir.ctx.sdLine = '0';
      return map.uir.renderDetail(detailData);
    },
    function () {
      ctxs.uir.ctx.sdLine = '1';
      return map.uir.renderDetail(detailData);
    }
  ];
  samples.forEach(function (fn, idx) {
    try { fn(); } catch (e) { runError += 'render' + idx + ':' + e.message + ';'; }
  });
  Object.keys(ctxs).forEach(function (k) {
    ctxs[k].calls.results.forEach(function (arr) {
      if (!Array.isArray(arr)) return;
      arrayResults++;
      arr.forEach(function (x) {
        if (!x || typeof x !== 'object') return;
        if (/^(movie_|pic_|card_pic_)/.test(String(x.col_type || ''))) {
          covers++;
          if (String(x.desc || '').indexOf('TG-灵风') !== 0) badDesc++;
        }
      });
    });
  });
  add('setResult receives array', arrayResults >= 3, 'arrays=' + arrayResults);
  add('covers stamped', covers > 0 && badDesc === 0, 'covers=' + covers + ' bad=' + badDesc);
  const uirResults = ((ctxs.uir || {}).calls || { results: [] }).results;
  const detailArr0 = uirResults.slice(-2)[0] || [];
  const detailArr1 = uirResults.slice(-1)[0] || [];
  function names(arr) { return arr.filter(function (x) { return x && (x.title === '云播2' || x.title === '云播1'); }); }
  const rows0 = names(detailArr0);
  const rows1 = names(detailArr1);
  add('line titles centered at runtime', rows0.length === 2 && rows1.length === 2 && rows0.concat(rows1).every(function (x) { return x.col_type === 'text_center_1'; }), 'rows0=' + rows0.length + ' rows1=' + rows1.length);
  add('line titles pure text no url', rows0.concat(rows1).every(function (x) { return !x.url; }), 'urls=' + rows0.concat(rows1).filter(function (x) { return !!x.url; }).length);
  const playable = function (arr) { return arr.filter(function (x) { return x && /\.m3u8/.test(String(x.url || '')); }); };
  const p0 = playable(detailArr0);
  const p1 = playable(detailArr1);
  add('all lines expanded runtime', p0.length === 3 && p1.length === 3, 'line0=' + p0.length + ' line1=' + p1.length);
  add('both renders same episode set', p0.map(function (x) { return x.title; }).join(',') === p1.map(function (x) { return x.title; }).join(',') && p0.some(function (x) { return x.title === 'HD中字'; }) && p0.some(function (x) { return x.title === '1'; }) && p0.some(function (x) { return x.title === '2'; }), 'p0=' + p0.map(function (x) { return x.title; }).join(',') + ' p1=' + p1.map(function (x) { return x.title; }).join(','));
  const singleRows = p0.filter(function (x) { return x.title === 'HD中字'; });
  const multiRows = p0.filter(function (x) { return x.title === '1' || x.title === '2'; });
  add('single episode centered at runtime', singleRows.length === 1 && singleRows[0].col_type === 'text_center_1' && !!singleRows[0].url, 'rows=' + singleRows.length + ' types=' + singleRows.map(function (x) { return x.col_type; }).join(','));
  add('multi episodes grid unchanged', multiRows.length === 2 && multiRows.every(function (x) { return x.col_type === 'text_2'; }), 'rows=' + multiRows.length + ' types=' + multiRows.map(function (x) { return x.col_type; }).join(','));
  const switchRows = detailArr0.concat(detailArr1).filter(function (x) { return x && x.col_type === 'scroll_button' && (x.title === '云播2' || x.title === '云播1' || x.title === '✓ 云播2'); });
  add('no line switch buttons at runtime', switchRows.length === 0, 'rows=' + switchRows.length);
  const sortRows = detailArr0.filter(function (x) { return x && x.col_type === 'scroll_button' && /正序|倒序/.test(String(x.title || '')); });
  add('sort button kept', sortRows.length === 1, 'rows=' + sortRows.length);
  const httpPoster = detailArr0.filter(function (x) { return x && x.col_type === 'movie_1_vertical_pic_blur'; })[0] || {};
  add('detail http cover gets suffix', httpPoster.pic_url === 'http://x/5.jpg@Referer=http://x/' && httpPoster.url === 'http://x/5.jpg#.jpg#', httpPoster.pic_url + ' ' + httpPoster.url);
  try {
    map.uir.renderDetail({ poster: { title: '片六', pic: 'file:///tmp/cover.webp', desc: '' }, intro: '', meta: [], referer: 'http://x/', lines: [], lineNames: [], tvboxShow: false });
  } catch (e) { runError += 'renderFileCover:' + e.message + ';'; }
  const fileArr = uirResults.slice(-1)[0] || [];
  const filePoster = fileArr.filter(function (x) { return x && x.col_type === 'movie_1_vertical_pic_blur'; })[0] || {};
  add('detail file cover no suffix', filePoster.pic_url === 'file:///tmp/cover.webp' && filePoster.url === 'file:///tmp/cover.webp', filePoster.pic_url + ' ' + filePoster.url);
  const bm = map.uir.brandMark;
  if (typeof bm === 'function') {
    add('brandMark empty', bm('') === 'TG-灵风', bm(''));
    add('brandMark remark', bm('12') === 'TG-灵风 · 12', bm('12'));
    add('brandMark idempotent', bm(bm('12')) === 'TG-灵风 · 12', bm(bm('12')));
    add('brandMark clean', bm('  2026 \n  ') === 'TG-灵风 · 2026', JSON.stringify(bm('  2026 \n  ')));
  } else {
    add('brandMark exported', false, 'missing');
  }
} else {
  add('setResult receives array', false, 'ui missing');
  add('covers stamped', false, 'ui missing');
}
add('render calls clean', runError === '', runError || 'ok');

let pass = 0;
let fail = 0;
let skip = 0;
rows.forEach(function (r) {
  const tag = r.ok === null ? 'SKIP' : r.ok ? 'PASS' : 'FAIL';
  if (tag === 'PASS') pass++;
  else if (tag === 'FAIL') fail++;
  else skip++;
  console.log(tag.padEnd(4) + ' | ' + r.name.padEnd(32) + ' | ' + r.detail);
});
console.log('----');
console.log('mode=dual total=' + rows.length + ' pass=' + pass + ' fail=' + fail + ' skip=' + skip);
process.exit(fail ? 1 : 0);
