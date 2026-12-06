// Lệnh thanh trạng thái (status line) cho Antigravity CLI (agy) — ghi hạn mức Gemini cho dashboard Kindle.
// agy gọi lệnh này mỗi khi trạng thái agent đổi và truyền JSON trạng thái qua stdin
// (tài liệu: https://antigravity.google/docs/cli/statusline). Script chỉ giữ lại:
//   hạn mức theo từng nhóm (remaining_fraction / remaining_amount, reset_time), tên mô hình, gói, số token phiên.
// KHÔNG lưu email, thư mục làm việc, tiêu đề hay nội dung hội thoại.
// Cài: install.sh tự thêm vào ~/.gemini/antigravity-cli/settings.json (stack_with_default = giữ dòng gốc của agy).
//   "statusLine": {"type": "command", "command": "osascript -l JavaScript ~/kindle-dashboard-mac/agy_statusline.js",
//                  "stack_with_default": true}

if (typeof ObjC !== 'undefined') ObjC.import('Foundation');

function pick(j) {
  var q = j && j.quota;
  if (!q || typeof q !== 'object') return null;
  var out = {};
  Object.keys(q).forEach(function (k) {
    var b = q[k] || {};
    if (typeof b !== 'object') return;
    var r = {};
    if (typeof b.remaining_fraction === 'number') r.remaining_fraction = b.remaining_fraction;
    if (typeof b.remaining_amount === 'number') r.remaining_amount = b.remaining_amount;
    if (b.reset_time) r.reset_time = String(b.reset_time);
    if (b.disabled) r.disabled = true;
    if (Object.keys(r).length) out[String(k).slice(0, 40)] = r;
  });
  if (!Object.keys(out).length) return null;
  var cw = j.context_window || {};
  return {
    at: new Date().toISOString(),
    quota: out,
    model: j.model && j.model.display_name ? String(j.model.display_name).slice(0, 40) : null,
    plan_tier: j.plan_tier ? String(j.plan_tier).slice(0, 30) : null,
    state: j.agent_state || null,
    session_in: typeof cw.total_input_tokens === 'number' ? cw.total_input_tokens : null,
    session_out: typeof cw.total_output_tokens === 'number' ? cw.total_output_tokens : null,
    version: j.version ? String(j.version).slice(0, 20) : null
  };
}

// dòng hiển thị ngắn: nhóm có tỉ lệ còn lại thấp nhất
function line(rec) {
  if (!rec) return '';
  var worst = null;
  Object.keys(rec.quota).forEach(function (k) {
    var f = rec.quota[k].remaining_fraction;
    if (typeof f === 'number' && (!worst || f < worst[1])) worst = [k, f];
  });
  return worst ? 'Kindle · ' + worst[0] + ' còn ' + Math.round(worst[1] * 100) + '%' : '';
}

function run(argv) {
  var home = ObjC.unwrap($.NSHomeDirectory());
  var outPath = String(argv && argv[0] ? argv[0] : home + '/kindle-dashboard-mac/.gemini_quota.json');
  var data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
  var s = data ? ObjC.unwrap($.NSString.alloc.initWithDataEncoding(data, $.NSUTF8StringEncoding)) : '';
  var j;
  try { j = JSON.parse(s || ''); } catch (e) { return ''; }
  var rec = pick(j);
  if (rec) {
    $.NSString.alloc.initWithUTF8String(JSON.stringify(rec))
      .writeToFileAtomicallyEncodingError(outPath, true, $.NSUTF8StringEncoding, null);
  }
  return line(rec);
}

if (typeof module !== 'undefined') module.exports = { pick: pick, line: line };
