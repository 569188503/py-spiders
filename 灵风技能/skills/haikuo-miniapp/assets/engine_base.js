






var X = {
  HOSTS: ['https://apinew.uozvr.com', 'https://api.w32z7vtd.com', 'https://api.6a7nnf7.com', 'https://api.umygrx3.com', 'https://api.rmedphk.com'],
  AES_KEY: 'OITxa5OqAYjhswxx',
  AES_IV: 'rCMNwZASNBKZ8mXV',
  PUB: 'MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDUM5+/y8sPsWkd1/RQS64X259EUwxFXFE5HlA65MqrxnPs0JqoSRojSDy5QhwvROlaD6TwRQHKMY2OAZ6SnQeUJsChTEFIR9qUkwrs3/MVUMxjsv6JS6Oe/juclyJGTgVmDhB55EafXsD0SQYVj/QXXsxR6ewR5E2kL52yAAD4yQIDAQAB',
  PRIV8: 'MIICdgIBADANBgkqhkiG9w0BAQEFAASCAmAwggJcAgEAAoGAe6hKrWLi1zQmjTT1ozbE4QdFeJGNxubxld6GrFGximxfMsMB6BpJhpcTouAqywAFppiKetUBBbXwYsYU1wNr648XVmPmCMCy4rY8vdliFnbMUj086DU6Z+/oXBdWU3/b1G0DN3E9wULRSwcKZT3wj/cCI1vsCm3gj2R5SqkA9Y0CAwEAAQKBgAJH+4CxV0/zBVcLiBCHvSANm0l7HetybTh/j2p0Y1sTXro4ALwAaCTUeqdBjWiLSo9lNwDHFyq8zX90+gNxa7c5EqcWV9FmlVXr8VhfBzcZo1nXeNdXFT7tQ2yah/odtdcx+vRMSGJd1t/5k5bDd9wAvYdIDblMAg+wiKKZ5KcdAkEA1cCakEN4NexkF5tHPRrR6XOY/XHfkqXxEhMqmNbB9U34saTJnLWIHC8IXys6Qmzz30TtzCjuOqKRRy+FMM4TdwJBAJQZFPjsGC+RqcG5UvVMiMPhnwe/bXEehShK86yJK/g/UiKrO87h3aEu5gcJqBygTq3BBBoH2md3pr/W+hUMWBsCQQChfhTIrdDinKi6lRxrdBnn0Ohjg2cwuqK5zzU9p/N+S9x7Ck8wUI53DKm8jUJE8WAG7WLj/oCOWEh+ic6NIwTdAkEAj0X8nhx6AXsgCYRql1klbqtVmL8+95KZK7PnLWG/IfjQUy3pPGoSaZ7fdquG8bq8oyf5+dzjE/oTXcByS+6XRQJAP/5ciy1bL3NhUhsaOVy55MHXnPjdcTX0FaLi+ybXZIfIQ2P4rb19mVq1feMbCXhz+L1rG8oat5lYKfpe8k83ZA==',
  OLD_KEY: 'aLFBMWpxBrIDAD1Si/KVvm41',
  SALT: '*&zvdvdvddbfikkkumtmdwqppp?|4Y!s!2br',
  UA: 'Lavf/57.83.100',
  PLAY_REF: 'http://WJiZxLXA2.com/',
  PKG: 'com.ae06aebdbb.y286327f5a.ofe849883320260517',
  CLASSES: [
    { title: '电影', id: '1' }, { title: '电视剧', id: '2' }, { title: '动漫', id: '4' },
    { title: '综艺', id: '3' }, { title: '短剧', id: '64' }
  ],
  AREAS: ['大陆', '香港', '台湾', '美国', '韩国', '日本', '英国', '法国', '泰国', '印度', '其他'],
  SORTS: [['最新', 'd_id'], ['最热', 'd_hits'], ['推荐', 'd_score']],
  _cls: {},
  _auth: null,

  
  _jbytes: function (arr) {
    var jb = java.lang.reflect.Array.newInstance(java.lang.Byte.TYPE, arr.length);
    for (var i = 0; i < arr.length; i++) { var b = arr[i] & 0xff; jb[i] = b >= 128 ? b - 256 : b; }
    return jb;
  },
  _pbytes: function (jb) {
    var n = jb.length, out = new Array(n);
    for (var i = 0; i < n; i++) { var b = jb[i]; out[i] = b < 0 ? b + 256 : b; }
    return out;
  },
  _s2b: function (s) {
    s = String(s);
    var arr = [];
    for (var i = 0; i < s.length; i++) {
      var c = s.charCodeAt(i);
      if (c < 128) arr.push(c);
      else if (c < 2048) arr.push(192 | (c >> 6), 128 | (c & 63));
      else arr.push(224 | (c >> 12), 128 | ((c >> 6) & 63), 128 | (c & 63));
    }
    return arr;
  },
  _b2s: function (arr) {
    var s = '', i = 0;
    while (i < arr.length) {
      var b = arr[i++];
      if (b < 128) s += String.fromCharCode(b);
      else if ((b & 0xE0) === 0xC0) s += String.fromCharCode(((b & 0x1F) << 6) | (arr[i++] & 0x3F));
      else s += String.fromCharCode(((b & 0x0F) << 12) | ((arr[i++] & 0x3F) << 6) | (arr[i++] & 0x3F));
    }
    return s;
  },
  _b64Arr: function (b64) {
    var bin = X._b64ToBin(b64), out = [];
    for (var i = 0; i < bin.length; i++) out.push(bin.charCodeAt(i) & 0xff);
    return out;
  },
  _arrB64: function (arr) {
    var bin = '';
    for (var i = 0; i < arr.length; i++) bin += String.fromCharCode(arr[i] & 0xff);
    return X._binToB64(bin);
  },
  _hexArr: function (hex) {
    var out = [];
    for (var i = 0; i + 1 < hex.length; i += 2) out.push(parseInt(hex.substr(i, 2), 16));
    return out;
  },
  _arrHex: function (arr) {
    var out = '';
    for (var i = 0; i < arr.length; i++) { var h = (arr[i] & 0xff).toString(16); out += (h.length < 2 ? '0' : '') + h; }
    return out;
  },

  
  _T: 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/',
  _b64ToBin: function (b64) {
    var s = String(b64).replace(/=+$/, '');
    var out = '', bits = 0, nbits = 0;
    for (var i = 0; i < s.length; i++) {
      var v = X._T.indexOf(s.charAt(i));
      if (v < 0) continue;
      bits = (bits << 6) | v; nbits += 6;
      if (nbits >= 8) { nbits -= 8; out += String.fromCharCode((bits >> nbits) & 0xff); bits = bits & ((1 << nbits) - 1); }
    }
    return out;
  },
  _binToB64: function (bin) {
    var out = '';
    for (var i = 0; i < bin.length; i += 3) {
      var b0 = bin.charCodeAt(i) & 0xff;
      var b1 = i + 1 < bin.length ? bin.charCodeAt(i + 1) & 0xff : 0;
      var b2 = i + 2 < bin.length ? bin.charCodeAt(i + 2) & 0xff : 0;
      out += X._T.charAt(b0 >> 2);
      out += X._T.charAt(((b0 & 3) << 4) | (b1 >> 4));
      out += i + 1 < bin.length ? X._T.charAt(((b1 & 15) << 2) | (b2 >> 6)) : '=';
      out += i + 2 < bin.length ? X._T.charAt(b2 & 63) : '=';
    }
    return out;
  },

  
  _aesEncHex: function (text) {
    var c = javax.crypto.Cipher.getInstance('AES/CBC/PKCS5Padding');
    c.init(javax.crypto.Cipher.ENCRYPT_MODE,
      new javax.crypto.spec.SecretKeySpec(X._jbytes(X._s2b(X.AES_KEY)), 'AES'),
      new javax.crypto.spec.IvParameterSpec(X._jbytes(X._s2b(X.AES_IV))));
    var out = c.doFinal(X._jbytes(X._s2b(text)));
    return X._arrHex(X._pbytes(out)).toUpperCase();
  },
  _aesDecHex: function (hex, key, iv) {
    var c = javax.crypto.Cipher.getInstance('AES/CBC/PKCS5Padding');
    c.init(javax.crypto.Cipher.DECRYPT_MODE,
      new javax.crypto.spec.SecretKeySpec(X._jbytes(X._s2b(key)), 'AES'),
      new javax.crypto.spec.IvParameterSpec(X._jbytes(X._s2b(iv))));
    var out = c.doFinal(X._jbytes(X._hexArr(hex)));
    return X._b2s(X._pbytes(out));
  },
  _rsaEnc: function (text) {
    var kf = java.security.KeyFactory.getInstance('RSA');
    var pub = kf.generatePublic(new java.security.spec.X509EncodedKeySpec(X._jbytes(X._b64Arr(X.PUB))));
    var c = javax.crypto.Cipher.getInstance('RSA/ECB/PKCS1Padding');
    c.init(javax.crypto.Cipher.ENCRYPT_MODE, pub);
    return X._arrB64(X._pbytes(c.doFinal(X._jbytes(X._s2b(text)))));
  },
  _rsaDec: function (b64) {
    var kf = java.security.KeyFactory.getInstance('RSA');
    var priv = kf.generatePrivate(new java.security.spec.PKCS8EncodedKeySpec(X._jbytes(X._b64Arr(X.PRIV8))));
    var c = javax.crypto.Cipher.getInstance('RSA/ECB/PKCS1Padding');
    c.init(javax.crypto.Cipher.DECRYPT_MODE, priv);
    return X._b2s(X._pbytes(c.doFinal(X._jbytes(X._b64Arr(b64)))));
  },

  
  _loadAuth: function () {
    if (X._auth) return X._auth;
    var a = { token: '', tokenId: '', deviceId: '', deviceKey: '' };
    try {
      var s = getItem('gz_auth', '');
      if (s) { var j = JSON.parse(s); if (j && j.deviceId) a = j; }
    } catch (e) {}
    if (!a.deviceId || !a.deviceKey) {
      a.deviceId = String(864150060000000 + Math.floor(Math.random() * 10000));
      var hex = '0123456789ABCDEF', dk = '';
      for (var i = 0; i < 40; i++) dk += hex.charAt(Math.floor(Math.random() * 16));
      a.deviceKey = dk;
      a.token = ''; a.tokenId = '';
    }
    X._auth = a;
    X._saveAuth();
    return a;
  },
  _saveAuth: function () {
    try { setItem('gz_auth', JSON.stringify(X._auth)); } catch (e) {}
  },
  _applyAuth: function (r) {
    if (r && r.token) {
      X._auth.token = String(r.token);
      if (r.app_user_id) X._auth.tokenId = String(r.app_user_id);
      X._saveAuth();
      return true;
    }
    return false;
  },
  _hostIdx: function () {
    var i = 0;
    try { i = parseInt(getMyVar('gz_hi', '0'), 10) || 0; } catch (e) {}
    if (i < 0 || i >= X.HOSTS.length) i = 0;
    return i;
  },
  _setHostIdx: function (i) {
    try { putMyVar('gz_hi', String(i)); } catch (e) {}
  },
  _host: function () {
    return X.HOSTS[X._hostIdx()];
  },
  _register: function () {
    X._loadAuth();
    var ok = false, h, r;
    for (h = 0; h < X.HOSTS.length && !ok; h++) {
      r = X._post(X.HOSTS[h], '/App/Authentication/Device/signUp', { new_key: X._auth.deviceKey, old_key: X.OLD_KEY, phone_type: 1, code: '' });
      if (r && X._applyAuth(r)) { ok = true; X._setHostIdx(h); }
    }
    if (!ok) {
      for (h = 0; h < X.HOSTS.length && !ok; h++) {
        r = X._post(X.HOSTS[h], '/App/Authentication/Device/signIn', { new_key: X._auth.deviceKey, old_key: X.OLD_KEY });
        if (r && X._applyAuth(r)) { ok = true; X._setHostIdx(h); }
      }
    }
    if (ok) {
      var rr = X._post(X._host(), '/App/Authentication/Authenticator/refresh', {});
      if (rr) X._applyAuth(rr);
    }
    return ok;
  },
  _warm: function () {
    X._loadAuth();
    if (!X._auth.token) X._register();
  },

  
  _headers: function (host) {
    return {
      'User-Agent': X.UA,
      'code': 'GZ0369',
      'deviceId': X._auth ? X._auth.deviceId : '',
      'lang': 'zh_cn',
      'Cache-Control': 'no-cache',
      'Content-Type': 'application/x-www-form-urlencoded',
      'Version': '2604028',
      'PackageName': X.PKG,
      'Ver': '3.0.3.2',
      'api-ver': '3.0.3.2',
      'Referer': host
    };
  },
  _signPairs: function (data) {
    var request_key = X._aesEncHex(JSON.stringify(data));
    var keys = X._rsaEnc(JSON.stringify({ iv: X.AES_IV, key: X.AES_KEY }));
    var t = String(Math.floor(new Date().getTime() / 1000));
    var token = X._auth ? X._auth.token : '';
    var sign = md5('token_id=,token=' + token + ',phone_type=1,request_key=' + request_key + ',app_id=1,time=' + t + ',keys=' + keys + X.SALT).toUpperCase();
    return [['token', token], ['token_id', ''], ['phone_type', '1'], ['time', t], ['phone_model', 'xiaomi-25031'], ['keys', keys], ['request_key', request_key], ['signature', sign], ['app_id', '1'], ['ad_version', '1']];
  },
  
  
  _multipart: function (pairs) {
    var b = '----HikerBoundary' + Math.random().toString(36).substr(2, 10);
    var body = '';
    for (var i = 0; i < pairs.length; i++) body += '--' + b + '\r\nContent-Disposition: form-data; name="' + pairs[i][0] + '"\r\n\r\n' + pairs[i][1] + '\r\n';
    body += '--' + b + '--\r\n';
    return { body: body, ct: 'multipart/form-data; boundary=' + b };
  },
  _postInit: function (host, data, timeout) {
    var mp = X._multipart(X._signPairs(data));
    var hdrs = X._headers(host);
    hdrs['Content-Type'] = mp.ct;
    return { method: 'POST', headers: hdrs, body: mp.body, timeout: timeout || 12000 };
  },
  _decResp: function (txt) {
    try {
      if (!txt || txt === 'error') return null;
      var j = JSON.parse(txt);
      if (!j || !j.data || !j.data.response_key || !j.data.keys) return null;
      if (j.code !== undefined && j.code !== 200 && j.code !== '200') return null;
      var ki = JSON.parse(X._rsaDec(j.data.keys));
      return JSON.parse(X._aesDecHex(j.data.response_key, ki.key, ki.iv));
    } catch (e) { return null; }
  },
  _post: function (host, path, data) {
    try {
      var txt = fetch(host + path, X._postInit(host, data, 12000));
      return X._decResp(txt);
    } catch (e) { return null; }
  },
  _round: function (path, data) {
    var start = X._hostIdx();
    for (var k = 0; k < X.HOSTS.length; k++) {
      var idx = (start + k) % X.HOSTS.length;
      var r = X._post(X.HOSTS[idx], path, data);
      if (r) { X._setHostIdx(idx); return r; }
    }
    return null;
  },
  _api: function (path, data) {
    X._loadAuth();
    if (!X._auth.token) X._register();
    var r = X._round(path, data);
    if (r) return r;
    X._auth.token = ''; X._auth.tokenId = ''; X._saveAuth();
    if (X._register()) {
      r = X._round(path, data);
      if (r) return r;
    }
    return null;
  },

  
  _filterDefs: function () {
    var areas = [{ name: '全部', value: '0' }];
    for (var i = 0; i < X.AREAS.length; i++) areas.push({ name: X.AREAS[i], value: X.AREAS[i] });
    var years = [{ name: '全部', value: '0' }];
    var curY = new Date().getFullYear();
    for (var y = curY; y >= 2005; y--) years.push({ name: String(y), value: String(y) });
    years.push({ name: '更早', value: '2004' });
    var sorts = [];
    for (var s = 0; s < X.SORTS.length; s++) sorts.push({ name: X.SORTS[s][0], value: X.SORTS[s][1] });
    return [
      { key: 'area', label: '地区', options: areas },
      { key: 'year', label: '年份', options: years },
      { key: 'sort', label: '排序', options: sorts }
    ];
  },
  _filterParams: function () {
    var defs = X._filterDefs();
    var state = {};
    try { state = JSON.parse(getVar('sd_filter', '{}') || '{}'); } catch (e) {}
    var out = { area: '0', year: '0', sort: 'd_id' };
    for (var i = 0; i < defs.length; i++) {
      var def = defs[i];
      var idx = parseInt(state[def.key] === undefined ? '0' : state[def.key], 10) || 0;
      if (idx >= 0 && idx < def.options.length) out[def.key] = def.options[idx].value;
    }
    return out;
  },
  _remarks: function (v) {
    var cont = parseInt(v && v.vod_continu, 10) || 0;
    return cont > 0 ? ('更新至' + cont + '集') : '电影';
  },
  _cards: function (arr) {
    var out = [];
    for (var i = 0; i < (arr || []).length; i++) {
      var v = arr[i] || {};
      var id = v.vod_id;
      if (id === undefined || id === null || String(id) === '' || String(id) === '0') continue;
      if (!v.vod_name) continue;
      out.push({
        title: String(v.vod_name),
        pic: v.vod_pic || '',
        desc: X._remarks(v),
        url: 'hiker://empty?vod_id=' + id + '#immersiveTheme#@rule=js:$.require("gz").detail()'
      });
    }
    return out;
  },
  _listCall: function (tid, pg) {
    var fp = X._filterParams();
    return X._api('/App/IndexList/indexList', {
      area: fp.area, year: fp.year, pageSize: '30', sort: fp.sort, page: String(pg), tid: String(tid)
    });
  },

  
  home: function () {
    try {
      if (/[?&]vod_id=/.test(String(MY_URL || ''))) { X.detail(); return; }
    } catch (e0) {}
    var cls = '';
    try { cls = String(getMyVar('sd_cls', '')); } catch (e) {}
    if (!cls) {
      var m = X._listCall('1', 1);
      var t = X._listCall('2', 1);
      var mCards = X._cards((m && m.list) || []);
      var tCards = X._cards((t && t.list) || []);
      var sections = [];
      if (mCards.length) sections.push({ title: '🎬 电影热映', items: mCards });
      if (tCards.length) sections.push({ title: '📺 电视剧热播', items: tCards });
      if (!sections.length) sections.push({ title: '🔥 热门推荐', items: [] });
      $.require('uir').renderHome({
        search: { placeholder: '搜索影片…' },
        navs: X.CLASSES,
        banner: { items: (mCards.length ? mCards : tCards).slice(0, 10), time: 4000 },
        sections: sections
      });
      return;
    }
    var pg = 1;
    try { pg = parseInt(getMyVar('sd_page', '1'), 10) || 1; } catch (e2) {}
    var j = X._listCall(cls, pg);
    var raw = (j && j.list) || [];
    var list = X._cards(raw);
    var cname = cls;
    for (var ni = 0; ni < X.CLASSES.length; ni++) if (X.CLASSES[ni].id === cls) cname = X.CLASSES[ni].title;
    $.require('uir').renderHome({
      search: { placeholder: '搜索影片…' },
      navs: X.CLASSES,
      filters: X._filterDefs(),
      listItems: list,
      clsName: cname,
      page: pg,
      hasMore: raw.length >= 30
    });
  },

  search: function () {
    var kw = '';
    try { kw = String(getParam('kw') || ''); } catch (e) {}
    if (!kw) { try { kw = String(getMyVar('keyword', '') || ''); } catch (e2) {} }
    if (!kw) { try { kw = String(MY_KEYWORD || ''); } catch (e3) {} }
    kw = kw.trim();
    try { if (/%[0-9A-Fa-f]{2}/.test(kw)) kw = decodeURIComponent(kw).trim(); } catch (e4) {}
    var items = [];
    if (kw) {
      
      var j = X._api('/App/Index/findMoreVod', { keywords: kw, order_val: '1', page: '1' });
      items = X._cards((j && j.list) || []);
    }
    $.require('uir').renderSearch({ items: items });
  },

  
  _resolveEps: function (jobs) {
    var finals = [];
    var i;
    for (i = 0; i < jobs.length; i++) finals.push('');
    var host = X._host();
    for (var cs = 0; cs < jobs.length; cs += 10) {
      var chunk = jobs.slice(cs, cs + 10);
      var reqs = [];
      for (var q = 0; q < chunk.length; q++) {
        reqs.push({
          url: host + '/App/Resource/VurlDetail/showOne',
          options: X._postInit(host, chunk[q].params, 15000)
        });
      }
      var resps = [];
      try { resps = batchFetch(reqs) || []; } catch (e7) { resps = []; }
      for (var q2 = 0; q2 < chunk.length; q2++) {
        var dd = X._decResp(resps[q2] || '');
        if (dd && dd.url) finals[cs + q2] = String(dd.url);
      }
    }
    for (i = 0; i < jobs.length; i++) {
      if (!finals[i]) {
        var one = X._api('/App/Resource/VurlDetail/showOne', jobs[i].params);
        if (one && one.url) finals[i] = String(one.url);
      }
    }
    return finals;
  },

  _playUrl: function (raw) {
    var u = String(raw == null ? '' : raw)
      .replace(/#isVideo=true#[\s\S]*$/, '')
      .replace(/;\{Referer@[\s\S]*?\}/, '')
      .trim();
    if (!/^https?:/i.test(u)) return '';
    return u + ';{Referer@' + X.PLAY_REF + '&&User-Agent@' + X.UA + '}#isVideo=true#';
  },

  detail: function () {
    var myurl = '';
    try { myurl = String(MY_URL || ''); } catch (e) {}
    var vm = /[?&]vod_id=([^&#]+)/.exec(myurl);
    var vid = vm ? vm[1] : '';
    if (!vid) { setError('解析ID失败'); return; }
    X._warm();
    var info = X._api('/App/IndexPlay/playInfo', {
      token_id: X._auth.tokenId, vod_id: vid,
      mobile_time: String(Math.floor(new Date().getTime() / 1000)), token: X._auth.token
    });
    var v = (info && info.vodInfo) || null;
    if (!v) { setError('详情加载失败'); return; }
    var title = String(v.vod_name || ('ID ' + vid));
    var pic = v.vod_pic || '';
    var director = String(v.vod_director || '').trim();
    var actor = String(v.vod_actor || '').trim();
    var content = String(v.vod_use_content || v.vod_content || '')
      .replace(/<[^>]+>/g, '')
      .replace(/&nbsp;/g, ' ')
      .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"')
      .replace(/\s+/g, ' ').trim();
    if (!content || content === '无') content = title;
    var intro = '';
    if (director) intro += '导演：' + director + '　';
    if (actor) intro += '主演：' + actor + '　';
    intro += content;
    var posterDesc = '';
    if (director) posterDesc += '导演：' + director;
    if (actor) posterDesc += (posterDesc ? '　' : '') + '主演：' + actor;
    if (!posterDesc) posterDesc = title;
    if (posterDesc.length > 70) posterDesc = posterDesc.substr(0, 70) + '…';
    var meta = [];
    meta.push('导演：' + (director || '未知'));
    meta.push('主演：' + (actor || '未知'));

    
    var cloudSets = [];
    var clouds = ['2', '1', '3'];
    for (var ci = 0; ci < clouds.length; ci++) {
      var jd = X._api('/App/Resource/Vurl/show', { vurl_cloud_id: clouds[ci], vod_d_id: vid });
      var list = (jd && jd.list) || [];
      if (!list.length) continue;
      var tJobs = [], tNames = [];
      for (var ei = 0; ei < list.length; ei++) {
        var item = list[ei] || {};
        var play = item.play || {};
        var bestRes = '', bestParam = '';
        for (var rk in play) {
          var pv = play[rk] || {};
          if (pv.param) {
            if (!bestParam || (parseInt(rk, 10) || 0) > (parseInt(bestRes, 10) || 0)) {
              bestRes = rk;
              bestParam = String(pv.param);
            }
          }
        }
        var nm;
        if (list.length === 1) nm = '正片';
        else if (item.title && !/^\d+$/.test(String(item.title))) nm = String(item.title);
        else nm = String(ei + 1);
        var job = null;
        if (bestParam) {
          var params = {};
          var pairs = bestParam.split('&');
          for (var pi = 0; pi < pairs.length; pi++) {
            var kv = pairs[pi].split('=');
            if (kv.length >= 2) params[kv[0]] = kv.slice(1).join('=');
          }
          params.resolution = bestRes;
          job = { params: params };
        }
        tJobs.push(job);
        tNames.push(nm);
      }
      cloudSets.push({ name: '云播' + clouds[ci], jobs: tJobs, names: tNames, count: list.length });
    }
    if (!cloudSets.length) {
      meta.push('⏳ 暂无资源：上游还没上传这部片的播放源，换一部试试');
      $.require('uir').renderDetail({
        poster: { title: title, pic: pic, desc: posterDesc },
        intro: intro,
        meta: meta,
        referer: X._host() + '/',
        lines: [{ name: '默认线路', episodes: [] }],
        lineNames: ['默认线路'],
        curLine: 0,
        sortable: false,
        tvboxShow: false
      });
      return;
    }
    var line3 = [];
    if (v.vod_area) line3.push('地区：' + v.vod_area);
    var yv = String(v.vod_year || '');
    if (yv) line3.push('年份：' + (/^\d{4}/.test(yv) ? yv.substr(0, 4) : yv));
    if (cloudSets[0].count > 1) line3.push('集数：共' + cloudSets[0].count + '集');
    if (line3.length) meta.push(line3.join('　'));
    var lines = [], lineNames = [];
    for (var si = 0; si < cloudSets.length; si++) {
      var cs = cloudSets[si];
      var realJobs = [], jobIdx = [];
      for (var ji = 0; ji < cs.jobs.length; ji++) {
        if (cs.jobs[ji]) { realJobs.push(cs.jobs[ji]); jobIdx.push(ji); }
      }
      var finals = realJobs.length ? X._resolveEps(realJobs) : [];
      var episodes = [];
      for (var fi = 0; fi < cs.names.length; fi++) episodes.push({ name: cs.names[fi], url: 'toast://解析失败', source: cs.name });
      for (var fj = 0; fj < jobIdx.length; fj++) {
        var fu = X._playUrl(finals[fj]);
        if (fu) episodes[jobIdx[fj]].url = fu;
      }
      lines.push({ name: cs.name, episodes: episodes });
      lineNames.push(cs.name);
    }
    $.require('uir').renderDetail({
      poster: { title: title, pic: pic, desc: posterDesc },
      intro: intro,
      meta: meta,
      referer: X._host() + '/',
      lines: lines,
      lineNames: lineNames,
      curLine: 0,
      sortable: true,
      tvboxShow: false
    });
  }
};
$.exports = X;
