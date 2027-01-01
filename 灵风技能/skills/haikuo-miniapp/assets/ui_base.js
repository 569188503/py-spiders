

(function () {
  var UI = {};
  UI.engine = 'gz';
  var BRAND_TEXT = 'TG-灵风';
  var COVER_TYPES = {
    movie_1: 1, movie_2: 1, movie_3: 1, movie_1_vertical_pic_blur: 1,
    pic_1_card: 1, pic_1_full: 1, card_pic_1: 1
  };
  function brandMark(remark) {
    var text = String(remark == null ? '' : remark)
      .replace(/[\s\u3000\u00a0]+/g, ' ')
      .replace(/^ +| +$/g, '');
    if (!text) return BRAND_TEXT;
    if (text.indexOf(BRAND_TEXT) === 0) return text;
    return BRAND_TEXT + ' · ' + text;
  }
  function stampItems(d) {
    if (!d || !d.length) return d;
    for (var i = 0; i < d.length; i++) {
      var x = d[i];
      if (x && COVER_TYPES[x.col_type]) x.desc = brandMark(x.desc);
    }
    return d;
  }
  UI.brandMark = brandMark;
  UI.stampItems = stampItems;

  var Q = '';
  var PINK = '#FFE3E8', GRAY = '#F2F2F2', RED = '#FF5D50';

  UI.rndColor = function () {
    return '#' + ('00000' + (Math.random() * 0x1000000 << 0).toString(16)).substr(-6);
  };

  UI.banner = function (d, cfg) {
    var id = Math.random().toString(36).substr(2, 5) + 'lunbo';
    var items = cfg.items || [];
    if (!items.length) return;
    var time = cfg.time || 4000;
    var rnum = Math.floor(Math.random() * items.length);
    putMyVar('rnum', rnum);
    var first = items[rnum];
    d.push({
      col_type: 'pic_1_card', img: first.img || first.pic,
      desc: first.desc || '', title: first.title, url: first.url,
      extra: { id: id + 'bar' }
    });
    if (cfg.switchable === false) return;
    registerTask(id, time, $.toString(function (obj) {
      var id = obj.id;
      var data = obj.data;
      var i = Number(getMyVar('rnum', '0')) + 1;
      if (i > data.length - 1) i = 0;
      var item = data[i];
      try {
        updateItem(id + 'bar', { title: item.title, desc: item.desc || '', img: item.img || item.pic, url: item.url });
      } catch (e) { unRegisterTask(id); }
      putMyVar('rnum', i);
    }, { id: id, data: items }));
  };

  
  UI.navs = function (d, navs, current) {
    for (var i = 0; i < navs.length; i++) {
      var active = String(current) === String(navs[i].id);
      var sid = navs[i].id;
      d.push({
        title: active ? '✓ ' + navs[i].title : navs[i].title,
        col_type: 'scroll_button',
        url: $('#noLoading##noRecordHistory#').lazyRule(function (s) {
          putMyVar('sd_cls', s); clearMyVar('sd_filter');
          putMyVar('sd_page', '1'); putMyVar('sd_line', '0');
          putVar('sd_filter', '{}');
          refreshPage(true); return 'hiker://empty';
        }, sid),
        extra: { backgroundColor: active ? PINK : GRAY }
      });
    }
    d.push({ col_type: 'line_blank' });
  };

  
  UI.filters = function (d, filters, filterKey) {
    if (!filters || !filters.length) return;
    var state = {};
    try { state = JSON.parse(getVar(filterKey, '{}')); } catch (e) { state = {}; }
    for (var fi = 0; fi < filters.length; fi++) {
      var section = filters[fi];
      d.push({
        title: (section.label || section.key),
        col_type: 'scroll_button',
        url: 'hiker://empty',
        extra: { backgroundColor: '' }
      });
      for (var oi = 0; oi < section.options.length; oi++) {
        var opt = section.options[oi];
        var isActive = String(state[section.key] === undefined ? '0' : state[section.key]) === String(oi);
        d.push({
          title: isActive ? '✓ ' + opt.name : opt.name,
          url: $('#noLoading#').lazyRule(function (params) {
            var st = {};
            try { st = JSON.parse(getVar(params.k, '{}')); } catch (e) {}
            st[params.key] = params.idx;
            putVar(params.k, JSON.stringify(st));
            putMyVar('sd_page', '1');
            refreshPage(true); return 'hiker://empty';
          }, { k: filterKey, key: section.key, idx: String(oi) }),
          col_type: 'scroll_button',
          extra: { backgroundColor: isActive ? PINK : GRAY }
        });
      }
      d.push({ col_type: 'blank_block' });
    }
    d.push({ col_type: 'line_blank' });
  };

  UI.sectionTitle = function (d, title, icon, url) {
    d.push({
      title: String(title || ''),
      col_type: 'text_1',
      extra: { textSize: 15 }
    });
    d.push({ col_type: 'line_blank' });
  };

  UI.topBtns = function (d, cfg) {};

  UI.searchBox = function (d, data) {
    if (!data.search) return;
    d.push({
      title: '🔍 搜索',
      desc: data.search.placeholder || '',
      url: $.toString(function () {
        if (input) {
          putMyVar('keyword', input);
          return $('hiker://empty?page=fypage&kw=' + encodeURIComponent(input)).rule(function () { $.require('gz').search(); });
        }
        return 'hiker://empty';
      }),
      col_type: 'input',
      extra: {
        onChange: $.toString(function () { putMyVar('keyword', input); }),
        defaultValue: getMyVar('keyword', '')
      }
    });
    d.push({ col_type: 'line_blank' });
  };

  UI.pageBtns = function (d, pg, hasMore) {
    if (pg > 1) {
      d.push({
        title: '‹ 上一页',
        url: $('#noLoading#').lazyRule(function (p) { putMyVar('sd_page', String(parseInt(p, 10) - 1)); refreshPage(false); return 'hiker://empty'; }, String(pg)),
        col_type: 'text_center_1'
      });
    }
    if (hasMore) {
      d.push({
        title: '下一页 ›（第' + pg + '页）',
        url: $('#noLoading#').lazyRule(function (p) { putMyVar('sd_page', String(parseInt(p, 10) + 1)); refreshPage(false); return 'hiker://empty'; }, String(pg)),
        col_type: 'text_center_1'
      });
    }
  };

  
  UI.renderHome = function (data) {
    var d = [];
    var cls = String(getMyVar('sd_cls', ''));
    if (!cls) {
      UI.navs(d, [{ title: '首页', id: '' }].concat(data.navs || []), '');
      UI.searchBox(d, data);
      UI.topBtns(d, data.topBtns);
      if (data.banner && getItem('banner_on', 'true') == 'true') {
        UI.banner(d, { items: data.banner.items || [], time: data.banner.time || 4000 });
        d.push({ col_type: 'line_blank' });
      }
      for (var si = 0; si < data.sections.length; si++) {
        var sec = data.sections[si];
        UI.sectionTitle(d, sec.title, sec.icon, sec.url);
        var max = sec.max || 18;
        var col = sec.colType || 'movie_3';
        for (var j = 0; j < sec.items.length && j < max; j++) {
          var it = sec.items[j];
          d.push({ title: it.title, pic_url: it.pic, desc: it.desc || '', url: it.url, col_type: col });
        }
        d.push({ col_type: 'line_blank' });
      }
      setResult(stampItems(d));
    } else {
      UI.navs(d, [{ title: '首页', id: '' }].concat(data.navs || []), cls);
      UI.filters(d, data.filters || [], 'sd_filter');
      UI.searchBox(d, data);
      var items = data.listItems || [];
      UI.sectionTitle(d, data.clsName || '列表');
      if (!items.length) {
        d.push({ title: '暂无数据', col_type: 'text_center_1' });
        setResult(stampItems(d));
        return;
      }
      for (var k = 0; k < items.length; k++) {
        d.push({ title: items[k].title, pic_url: items[k].pic, desc: items[k].desc || '', url: items[k].url, col_type: 'movie_3' });
      }
      var pg = parseInt(data.page || '1', 10) || 1;
      UI.pageBtns(d, pg, !!data.hasMore);
      setResult(stampItems(d));
    }
  };

  
  UI.renderSearch = function (data) {
    var d = [];
    var items = data.items || [];
    if (MY_PAGE == 1) {
      setPreResult([{
        img: "http://123.56.105.145/weisyr/img/Loading1.gif",
        url: "hiker://empty",
        col_type: "pic_1_full",
        extra: { id: "loading_" }
      }]);
    }
    for (var i = 0; i < items.length; i++) {
      if (!items[i].title) continue;
      d.push({
        title: items[i].title,
        pic_url: items[i].pic || '',
        desc: items[i].desc || '',
        url: items[i].url || 'javascript:;',
        col_type: 'movie_3'
      });
    }
    if (!d.length) {
      d.push({ title: '未找到相关内容', desc: '请换个关键词重试', pic_url: '', url: 'javascript:;', col_type: 'list_1' });
    }
    setPreResult([]);
    setResult(stampItems(d));
  };

  
  UI.renderDetail = function (data) {
    var d = [];
    var p = data.poster || {};
    d.push({
      title: p.title, desc: p.desc || '',
      pic_url: p.pic ? (/^https?:/i.test(p.pic) ? p.pic + '@Referer=' + (data.referer || '') : p.pic) : '',
      url: p.pic ? (/^https?:/i.test(p.pic) ? p.pic + '#.jpg#' : p.pic) : 'hiker://empty',
      col_type: 'movie_1_vertical_pic_blur',
      extra: { gradient: true }
    });
    
    var meta = data.meta || [];
    for (var mi = 0; mi < meta.length; mi++) {
      d.push({ title: meta[mi], col_type: 'text_1', url: 'hiker://empty' });
    }
    if (data.intro) UI.setDesc(d, data.intro, 60);
    d.push({ col_type: 'line' });
    if (getItem('tvbox_on', 'true') == 'true' && data.tvboxShow !== false && data.tvbox) UI.tvboxUI(d, data.tvbox);
    var lines = data.lines || [];
    var names = data.lineNames || [];
    if (data.sortable) {
      var sort = getMyVar('sd_sort', 'asc');
      d.push({
        title: (sort === 'asc' ? '正序 ▲' : '倒序 ▼'),
        col_type: 'scroll_button',
        url: $('#noLoading#').lazyRule(function (old) {
          putMyVar('sd_sort', old === 'asc' ? 'desc' : 'asc'); refreshPage(); return 'hiker://empty';
        }, sort),
        extra: { backgroundColor: '#EEEEEE', textSize: 14 }
      });
    }
    d.push({ col_type: 'blank_block', extra: { height: 8 } });
    for (var li2 = 0; li2 < lines.length; li2++) {
      var line = lines[li2] || {};
      if (lines.length > 1) {
        d.push({ title: line.name || (names[li2] || ('线路' + (li2 + 1))), col_type: 'text_center_1' });
      }
      var eps = line.episodes || [];
      if (data.sortable && getMyVar('sd_sort', 'asc') === 'desc') eps = eps.slice().reverse();
      var single = eps.length === 1;
      var ct = single ? 'text_center_1' : eps.length > 50 ? 'text_5' : eps.length > 20 ? 'text_4' : eps.length > 8 ? 'text_3' : 'text_2';
      for (var j = 0; j < eps.length; j++) {
        d.push({ title: eps[j].name || '-', url: eps[j].url || 'toast://解析失败', col_type: ct });
      }
    }
    setResult(stampItems(d));
  };

  
  UI.tvboxUI = function (d, tvbox) {
    d.push({
      title: (getItem('webpush', '0') == '1' ? '单集推送🟢' : '单集推送🔴'),
      url: "hiker://empty@lazyRule=.js:getItem('webpush','0')=='1'?setItem('webpush','0'):setItem('webpush','1');refreshPage();'toast://切换成功！'",
      col_type: 'scroll_button'
    });
    d.push({
      title: '设置电视IP',
      url: "input://" + getItem('hikertvboxset', 'http://' + getIP() + ':9978') + "////请输入tvbox推送IP地址，如http://" + getIP() + ":9978.js:setItem('hikertvboxset',input);refreshPage()",
      col_type: 'scroll_button'
    });
    if (tvbox.pushData) {
      var pushJson = JSON.stringify(tvbox.pushData);
      d.push({
        title: '推送当前页列表到TVBox',
        url: $(pushJson).lazyRule(function () {
          return 'hiker://page/push?pushurl=' + encodeURIComponent(input);
        }),
        col_type: 'scroll_button'
      });
    }
    d.push({ col_type: 'blank_block', extra: { height: 8 } });
  };

  
  UI.setDesc = function (d, desc, num) {
    if (!desc || !String(desc).trim()) return;
    num = num || 60;
    desc = String(desc).replace(/\s+/g, ' ').replace(/&nbsp;/g, ' ').trim();
    var head = '<b><font color="#098AC1">∷剧情简介\t</font></b>';
    var m = 'desc';
    var full = '　　' + desc;
    var sdc = desc.length > num ? '　　' + desc.substr(0, num) : full;
    var isLong = desc.length > num;
    var title = head;
    if (isLong) {
      var fn = '((dc,sdc,m,cs)=>{'
        + 'var show=storage0.getItem(m,"0");'
        + 'var title=findItem(m).title;'
        + 'var re=/(<\\/small><br>.*?>).+/g;'
        + 'var exp="展开:";var ret="收起:";'
        + 'if(show=="1"){'
        + 'updateItem(m,{title:title.replace(ret,exp).replace(re,"$1"+sdc+"</small>").replace(/(<\\/small><br>\\<font color=").*?(">)/,"$1"+cs.hide+"$2")});'
        + 'storage0.setItem(m,"0");'
        + '}else{'
        + 'updateItem(m,{title:title.replace(exp,ret).replace(re,"$1"+dc+"</small>").replace(/(<\\/small><br>\\<font color=").*?(">)/,"$1"+cs.show+"$2")});'
        + 'storage0.setItem(m,"1");'
        + '}'
        + 'return "hiker://empty";})';
      var args = '(' + JSON.stringify(full) + ',' + JSON.stringify(sdc)
        + ',"' + m + '",{"show":"black","hide":"grey"})';
      var lazy = '#noLoading#@lazyRule=.js:' + fn + args;
      title += "<small><a style='text-decoration:none;' href='" + lazy + "'>展开:</a></small>";
    }
    title += '<br><font color="grey">' + sdc + '</small>';
    d.push({ title: title, col_type: 'rich_text', url: 'javascript:;', extra: { id: m, lineSpacing: 6, textSize: 15, lineVisible: false } });
  };

  $.exports = UI;
})();
