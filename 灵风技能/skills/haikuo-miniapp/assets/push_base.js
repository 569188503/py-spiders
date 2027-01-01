

let items = [];
let pushin = decodeURIComponent(getParam("pushurl"));
let tvip = getItem('hikertvboxset', '');
items.push({
  title: '当前IP：' + tvip,
  url: "input://" + getItem('hikertvboxset', 'http://' + getIP() + ':9978')
      + "////请输入TVBox端的IP地址，如http://" + getIP() + ":9978.js:setItem('hikertvboxset',input);refreshPage()",
  col_type: 'flex_button'
});
var purl = pushin;
if (pushin.includes('\n') && !pushin.startsWith('{')) {
  purl = pushin.replace("\n", '$');
}
if (pushin.startsWith('http') && pushin.includes(';{')) {
  purl = JSON.stringify({ "name": "海阔直链推送", "url": pushin });
}
if (pushin.startsWith('https://www.aliyundrive.com/s/')) {
  let reftoken = JSON.parse(fetch('hiker://files/rules/icy/icy-ali-token.json', {}))[0].refresh_token;
  purl = JSON.stringify({ "url": pushin, "refresh_token": reftoken });
}
if (pushin.includes(':52020')) {
  purl = JSON.stringify({
    "name": pushin.includes('redirectPlayUrl') ? "海阔投屏直链" : "海阔网页投屏",
    "url": pushin
  });
}
var state = request(tvip + '/action', {
  headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'Referer': tvip },
  timeout: 2000,
  body: 'do=push&url=' + purl.replace(/\&/g, '＆＆'),
  method: 'POST'
});
items.push({
  title: (state == 'ok' ? "✅" : "❎") + state,
  url: "hiker://empty",
  col_type: "text_center_1"
});
setResult(items);
