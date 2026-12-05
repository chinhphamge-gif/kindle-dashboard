// Lấy các phiên Claude Code gần đây trên Mac: tên việc + tóm tắt kết quả.
// Chạy:  osascript -l JavaScript recent_tasks.js        → in ra JSON (mảng việc gần đây)
//        osascript -l JavaScript recent_tasks.js stats  → in ra JSON thống kê token 7 ngày
// Không cần cài gì thêm (JavaScript for Automation có sẵn trên macOS).
//
// Nguồn: ~/.claude/projects/<thư mục dự án>/<phiên>.jsonl (Claude Code tự ghi).
// Bỏ qua dự án: ghi mỗi dòng một đoạn đường dẫn vào ~/.kindle-dashboard-exclude
//   (vd "khach-hang" → mọi phiên có thư mục chứa "khach-hang" sẽ không hiện lên Kindle).

var MAX_TASKS = 5;          // số việc gửi lên
var MAX_FILES = 25;         // số file phiên mới nhất đem đọc
var MAX_BYTES = 40e6;       // bỏ qua file phiên quá lớn

// ---------------------------------------------------------------- làm sạch chữ
function clean(s) {
  s = String(s || '');
  s = s.replace(/```[\s\S]*?```/g, ' ');                 // khối code
  s = s.replace(/<[^>]{1,200}>/g, ' ');                  // thẻ <...>
  s = s.replace(/!\[[^\]]*\]\([^)]*\)/g, ' ');           // ảnh markdown
  s = s.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1');         // link markdown → chữ
  s = s.replace(/https?:\/\/\S+/g, ' ');                 // URL trần (có thể chứa token)
  s = s.replace(/[`*]+/g, '');                           // ký hiệu markdown (giữ dấu _ trong tên file)
  s = s.replace(/[#>|]+/g, ' ');
  s = s.replace(/\s+([,.;:!?])/g, '$1');
  s = s.replace(/^\s*[-•]\s+/gm, '');                    // gạch đầu dòng
  // bỏ emoji / ký tự font Inter không vẽ được (giữ tiếng Việt, dấu câu, mũi tên)
  s = s.replace(/[\uD800-\uDFFF]/g, '').replace(/[─-￿]/g, ' ');
  return s.replace(/\s+/g, ' ').trim();
}

function shorten(s, n) {
  if (s.length <= n) return s;
  var cut = s.slice(0, n);
  var sp = cut.lastIndexOf(' ');
  return (sp > n * 0.6 ? cut.slice(0, sp) : cut).replace(/[\s,.;:–-]+$/, '') + '…';
}

// 1–2 câu đầu của kết quả, tối đa ~220 ký tự
function firstSentences(s, n) {
  // tách câu không dùng lookbehind (macOS cũ không hỗ trợ)
  var parts = s.replace(/([.!?…])\s+/g, '$1\u0000').split('\u0000');
  var out = '';
  for (var i = 0; i < parts.length; i++) {
    var next = out ? out + ' ' + parts[i] : parts[i];
    if (next.length > n && out) break;
    out = next;
    if (out.length > n * 0.55) break;
  }
  return shorten(out, n);
}

// ---------------------------------------------------------------- đọc 1 phiên
function textOf(content) {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  return content.filter(function (b) { return b && b.type === 'text'; })
                .map(function (b) { return b.text || ''; }).join('\n');
}

function isRealPrompt(rec) {
  if (rec.type !== 'user' || rec.isSidechain || rec.isMeta) return false;
  var c = rec.message && rec.message.content;
  if (Array.isArray(c) && c.some(function (b) { return b && b.type === 'tool_result'; })) return false;
  var t = textOf(c).trim();
  if (!t || t.charAt(0) === '<') return false;                 // <command-name>, <local-command-...>
  if (/^Caveat:|^\[Request interrupted/i.test(t)) return false;
  return true;
}

function parseSession(text, summaries) {
  var lines = text.split('\n');
  var title = '', result = '', cwd = '', at = '', uuids = [];
  for (var i = 0; i < lines.length; i++) {
    var ln = lines[i];
    if (!ln) continue;
    var rec;
    try { rec = JSON.parse(ln); } catch (e) { continue; }
    if (rec.type === 'summary' && rec.summary && rec.leafUuid) {
      summaries[rec.leafUuid] = rec.summary;
      continue;
    }
    if (rec.uuid) uuids.push(rec.uuid);
    if (rec.cwd) cwd = rec.cwd;
    if (rec.timestamp && !rec.isSidechain) at = rec.timestamp;
    if (!title && isRealPrompt(rec)) title = textOf(rec.message.content);
    if (rec.type === 'assistant' && !rec.isSidechain && rec.message) {
      var t = textOf(rec.message.content).trim();
      if (t) result = t;
    }
  }
  return { title: title, result: result, cwd: cwd, at: at, uuids: uuids };
}

// ---------------------------------------------------------------- gom kết quả
// files: [{path, mtime(ms), size}] ; read(path) → chuỗi ; exclude: [chuỗi]
function collect(files, read, exclude) {
  files = files.filter(function (f) { return f.size > 0 && f.size < MAX_BYTES; })
               .sort(function (a, b) { return b.mtime - a.mtime; })
               .slice(0, MAX_FILES);
  var summaries = {}, sessions = [];
  files.forEach(function (f) {
    var txt;
    try { txt = read(f.path); } catch (e) { return; }
    if (typeof txt !== 'string' || !txt) return;
    var s = parseSession(txt, summaries);
    s.mtime = f.mtime;
    sessions.push(s);
  });
  var out = [];
  for (var i = 0; i < sessions.length && out.length < MAX_TASKS; i++) {
    var s = sessions[i];
    if (!s.title || !s.result) continue;
    if (/kindle-dashboard-mac/.test(s.cwd)) continue;           // phiên làm mới token của chính script này
    if (exclude.some(function (x) { return x && s.cwd.indexOf(x) !== -1; })) continue;
    var title = '';
    for (var k = s.uuids.length - 1; k >= 0 && !title; k--) title = summaries[s.uuids[k]] || '';
    title = clean(title || s.title.split('\n')[0]);
    if (!title || /^(ok|hi|test)$/i.test(title)) continue;
    var proj = s.cwd ? s.cwd.replace(/\/+$/, '').split('/').pop() : '';
    out.push({
      title: shorten(title, 90),
      result: firstSentences(clean(s.result), 220),
      project: clean(proj).slice(0, 40),
      at: s.at || new Date(s.mtime).toISOString()
    });
  }
  return out;
}

// ---------------------------------------------------------------- thống kê token (sát thời gian thực)
// Đọc các bản ghi "assistant" có message.usage trong 7 ngày gần nhất.
// token = input + cache_creation + output (không tính cache_read — phần đọc lại bộ nhớ đệm, rất lớn nhưng rẻ).
// Kết quả theo giờ địa phương của Mac. Có bộ nhớ đệm theo file: chỉ đọc lại file vừa thay đổi.
var STATS_DAYS = 7;

function pad2(n) { return (n < 10 ? '0' : '') + n; }
function dayKey(d) { return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
function hourKey(d) { return dayKey(d) + 'T' + pad2(d.getHours()); }
function shortModel(m) {
  m = String(m || '');
  var k = /(opus|sonnet|haiku|fable|mythos)/i.exec(m);
  return k ? k[1].charAt(0).toUpperCase() + k[1].slice(1).toLowerCase() : (m ? m.slice(0, 12) : 'khác');
}

// 1 file phiên → {msgs: [[id, isoTime, model, tok, out]], cwd}
function scanUsage(text, sinceMs) {
  var lines = text.split('\n'), msgs = [], seen = {}, cwd = '';
  for (var i = 0; i < lines.length; i++) {
    var ln = lines[i];
    if (!cwd && ln.indexOf('"cwd"') !== -1) { try { cwd = JSON.parse(ln).cwd || ''; } catch (e) {} }
    if (ln.indexOf('"usage"') === -1 || ln.indexOf('"assistant"') === -1) continue;
    var rec;
    try { rec = JSON.parse(ln); } catch (e) { continue; }
    if (rec.type !== 'assistant' || !rec.message || !rec.message.usage) continue;
    var t = Date.parse(rec.timestamp || '');
    if (!t || t < sinceMs) continue;
    var id = rec.message.id || rec.requestId || rec.uuid;
    if (!id || seen[id]) continue;          // một tin nhắn ghi thành nhiều dòng cùng usage → đếm 1 lần
    seen[id] = 1;
    if (rec.message.model === '<synthetic>') continue;
    var u = rec.message.usage;
    var out = u.output_tokens || 0;
    var tok = (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + out;
    msgs.push([id, rec.timestamp, shortModel(rec.message.model), tok, out]);
  }
  return { msgs: msgs, cwd: cwd };
}

// files: [{path, mtime, size}] ; cache: {path: {mtime, size, msgs, cwd}} (sửa tại chỗ)
function usageStats(files, read, exclude, cache, nowMs) {
  var since = nowMs - STATS_DAYS * 86400000;
  var keep = {};
  files.forEach(function (f) {
    if (f.mtime < since || f.size <= 0 || f.size > MAX_BYTES) return;
    var c = cache[f.path];
    if (!c || c.mtime !== f.mtime || c.size !== f.size) {
      var txt;
      try { txt = read(f.path); } catch (e) { txt = ''; }
      var r = scanUsage(typeof txt === 'string' ? txt : '', since);
      c = { mtime: f.mtime, size: f.size, msgs: r.msgs, cwd: r.cwd };
    }
    keep[f.path] = c;
  });
  Object.keys(cache).forEach(function (k) { delete cache[k]; });
  Object.keys(keep).forEach(function (k) { cache[k] = keep[k]; });

  var now = new Date(nowMs), today = dayKey(now);
  var days = {}, hours = {}, models = {}, projs = {}, seen = {}, last = 0;
  for (var i = 0; i < STATS_DAYS; i++) {
    var dd = new Date(nowMs - i * 86400000);
    days[dayKey(dd)] = [0, 0, {}, 0];             // tok, out, phiên, số tin nhắn
  }
  for (var h = 0; h < 24; h++) hours[hourKey(new Date(nowMs - h * 3600000))] = [0, 0];
  Object.keys(keep).forEach(function (path) {
    var c = keep[path];
    if (/kindle-dashboard-mac/.test(c.cwd)) return;              // phiên làm mới token của chính script này
    if (exclude.some(function (x) { return x && c.cwd.indexOf(x) !== -1; })) return;
    var proj = c.cwd ? c.cwd.replace(/\/+$/, '').split('/').pop() : '';
    c.msgs.forEach(function (m) {
      if (seen[m[0]]) return;                    // phiên tiếp tục (resume) chép lại tin nhắn cũ
      seen[m[0]] = 1;
      var d = new Date(m[1]), dk = dayKey(d), hk = hourKey(d), t = d.getTime();
      if (t > last) last = t;
      if (days[dk]) { days[dk][0] += m[3]; days[dk][1] += m[4]; days[dk][2][path] = 1; days[dk][3] += 1; }
      if (hours[hk]) { hours[hk][0] += m[3]; hours[hk][1] += m[4]; }
      var mm = models[m[2]] || (models[m[2]] = [0, 0]);
      mm[1] += m[3];
      if (dk === today) {
        mm[0] += m[3];
        if (proj) projs[proj] = (projs[proj] || 0) + m[3];
      }
    });
  });
  return {
    at: now.toISOString(),
    last: last ? new Date(last).toISOString() : null,
    days: Object.keys(days).sort().map(function (k) {
      var v = days[k]; return [k, v[0], v[1], Object.keys(v[2]).length, v[3]];
    }),
    hours: Object.keys(hours).sort().map(function (k) { return [k, hours[k][0], hours[k][1]]; }),
    models: models,
    projects: Object.keys(projs).sort(function (a, b) { return projs[b] - projs[a]; }).slice(0, 4)
                .map(function (k) { return [clean(k).slice(0, 30), projs[k]]; })
  };
}

// ---------------------------------------------------------------- chạy bằng osascript (macOS)
function run(argv) {
  ObjC.import('Foundation');
  var fm = $.NSFileManager.defaultManager;
  var home = ObjC.unwrap($.NSHomeDirectory());
  var root = home + '/.claude/projects';

  function ls(dir) {
    var a = fm.contentsOfDirectoryAtPathError(dir, null);
    return a ? ObjC.deepUnwrap(a) || [] : [];
  }
  function read(p) {
    if (!fm.fileExistsAtPath(p)) return '';
    var s = $.NSString.stringWithContentsOfFileEncodingError(p, $.NSUTF8StringEncoding, null);
    var v = s ? ObjC.unwrap(s) : '';
    return typeof v === 'string' ? v : '';   // file thiếu / không đọc được → chuỗi rỗng
  }

  var files = [];
  ls(root).forEach(function (d) {
    ls(root + '/' + d).forEach(function (f) {
      if (!/\.jsonl$/.test(f)) return;
      var p = root + '/' + d + '/' + f;
      var at = fm.attributesOfItemAtPathError(p, null);
      if (!at) return;
      var md = at.objectForKey('NSFileModificationDate');
      var sz = at.objectForKey('NSFileSize');
      files.push({ path: p, mtime: md ? md.timeIntervalSince1970 * 1000 : 0, size: sz ? Number(ObjC.unwrap(sz)) : 0 });
    });
  });

  var exclude = String(read(home + '/.kindle-dashboard-exclude') || '').split('\n')
                  .map(function (x) { return x.trim(); }).filter(Boolean);
  if (argv && argv[0] === 'stats') {
    // bộ nhớ đệm theo file nằm cạnh script (thư mục ~/kindle-dashboard-mac)
    var cachePath = String(argv[1] || (home + '/kindle-dashboard-mac/.stats_cache.json'));
    var cache = {};
    try { cache = JSON.parse(read(cachePath) || '{}') || {}; } catch (e) { cache = {}; }
    var st = usageStats(files, read, exclude, cache, Date.now());
    $.NSString.alloc.initWithUTF8String(JSON.stringify(cache))
      .writeToFileAtomicallyEncodingError(cachePath, true, $.NSUTF8StringEncoding, null);
    return JSON.stringify(st);
  }
  return JSON.stringify(collect(files, read, exclude));
}

if (typeof module !== 'undefined') module.exports = { collect: collect, clean: clean, firstSentences: firstSentences, usageStats: usageStats, scanUsage: scanUsage };
