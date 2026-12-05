async function __test() {

async (args) => {
  const {prompt, chatSessionId, files, wasmB64, chunkCb} = args;
  const enc = new TextEncoder();

  function readToken() {
    const raw = localStorage.getItem('userToken');
    if (!raw) return null;
    try {
      const parsed = JSON.parse(raw);
      if (typeof parsed === 'string') return parsed.trim() || null;
      if (parsed && typeof parsed === 'object') {
        return parsed.token || parsed.value || parsed.accessToken || null;
      }
    } catch {}
    if (raw.trim() === 'null') return null;
    return raw.trim() || null;
  }
  function clientHeaders() {
    const token = readToken();
    if (!token) throw new Error('NEED_LOGIN');
    const tz = String(-new Date().getTimezoneOffset() * 60);
    return {
      'Authorization': 'Bearer ' + token,
      'X-App-Version': '2.0.0',
      'x-client-platform': 'web',
      'x-client-version': '2.0.0',
      'x-client-locale': 'zh-CN',
      'x-client-timezone-offset': tz,
    };
  }
  function b64utf8(s) {
    const bytes = enc.encode(s);
    let bin = '';
    bytes.forEach(b => bin += String.fromCharCode(b));
    return btoa(bin);
  }
  async function postJSON(path, body, usePow) {
    const headers = {...clientHeaders(), 'Content-Type': 'application/json'};
    if (usePow) headers['X-DS-PoW-Response'] = await makePowHeader(path);
    const resp = await fetch(path, {method: 'POST', headers, credentials: 'include',
                                    body: JSON.stringify(body)});
    const text = await resp.text();
    if (!resp.ok) throw new Error(path + ' HTTP ' + resp.status + ': ' + text.slice(0, 300));
    return text ? JSON.parse(text) : {};
  }
  async function makePowHeader(targetPath) {
    const ch = await postJSON('/api/v0/chat/create_pow_challenge',
                              {target_path: targetPath}, false);
    const c = (ch.data && ch.data.biz_data) || ch.biz_data || ch.data || ch;
    const raw = (c && c.challenge && typeof c.challenge === 'object') ? c.challenge : c;
    if (!raw || !raw.challenge) {
      const code = ch && (ch.code ?? (ch.data && ch.data.code));
      const msg = ch && (ch.msg || (ch.data && ch.data.msg) || '');
      if (code === 40003 || /invalid token|authorization failed/i.test(String(msg))) {
        throw new Error('NEED_LOGIN: ' + (msg || 'Authorization Failed (invalid token)'));
      }
      throw new Error('PoW challenge 获取失败: ' + JSON.stringify(ch).slice(0, 200));
    }
    const challenge = {
      algorithm: raw.algorithm,
      challenge: raw.challenge,
      salt: raw.salt,
      difficulty: Number(raw.difficulty),
      signature: raw.signature,
      expireAt: Number(raw.expire_at ?? raw.expireAt ?? 0),
    };
    if (challenge.algorithm !== 'DeepSeekHashV1') {
      throw new Error('不支持的 PoW 算法: ' + challenge.algorithm);
    }
    if (!/^[0-9a-f]{64}$/i.test(challenge.challenge)) {
      throw new Error('PoW challenge 格式无效: ' + challenge.challenge);
    }
    if (!Number.isSafeInteger(challenge.difficulty) || challenge.difficulty <= 0) {
      throw new Error('PoW challenge difficulty 无效: ' + challenge.difficulty);
    }
    if (!Number.isFinite(challenge.expireAt) || challenge.expireAt <= 0) {
      throw new Error('PoW challenge expireAt 无效: ' + challenge.expireAt);
    }
    const answer = await solvePow(challenge);
    const payload = JSON.stringify({algorithm: challenge.algorithm, challenge: challenge.challenge,
      salt: challenge.salt, answer: answer, signature: challenge.signature, target_path: targetPath});
    return b64utf8(payload);
  }
  async function solvePow(c) {
    const bin = Uint8Array.from(atob(wasmB64), ch => ch.charCodeAt(0));
    const {instance} = await WebAssembly.instantiate(bin.buffer, {});
    const w = instance.exports;
    const retPtr = w.__wbindgen_add_to_stack_pointer(-16);
    const target = String(c.challenge).toLowerCase();
    const prefix = c.salt + '_' + c.expireAt + '_';
    const tb = enc.encode(target);
    const tPtr = w.__wbindgen_export_0(tb.length, 1);
    new Uint8Array(w.memory.buffer).set(tb, tPtr);
    const pb = enc.encode(prefix);
    const pPtr = w.__wbindgen_export_0(pb.length, 1);
    new Uint8Array(w.memory.buffer).set(pb, pPtr);
    w.wasm_solve(retPtr, tPtr, tb.length, pPtr, pb.length, c.difficulty);
    const view = new DataView(w.memory.buffer);
    const status = view.getInt32(retPtr, true);
    const answer = view.getFloat64(retPtr + 8, true);
    w.__wbindgen_add_to_stack_pointer(16);
    if (status !== 1 || !Number.isSafeInteger(answer) || answer < 0) {
      throw new Error('PoW 求解失败 difficulty=' + c.difficulty);
    }
    return answer;
  }

  // 1. 会话（官方接口不需要 PoW）
  let sessionId = chatSessionId;
  if (!sessionId) {
    const r = await postJSON('/api/v0/chat_session/create', {}, false);
    const biz = (r.data && r.data.biz_data) || r.biz_data || r.data || {};
    sessionId = biz.chat_session_id || biz.id || (biz.chat_session && biz.chat_session.id);
    if (!sessionId) throw new Error('会话创建失败: ' + JSON.stringify(r).slice(0, 200));
  }

  // 2. 图片上传（识图/反推用）
  const refIds = [];
  for (const f of (files || [])) {
    const bytes = Uint8Array.from(atob(f.b64), ch => ch.charCodeAt(0));
    const form = new FormData();
    form.append('file', new File([bytes], f.name, {type: f.mime}));
    const headers = {...clientHeaders(),
      'X-DPP-Bypass-Hook': '1',
      'x-thinking-enabled': '0', 'x-model-type': 'CHAT_MODEL', 'x-file-size': String(bytes.length),
      'X-DS-PoW-Response': await makePowHeader('/api/v0/file/upload_file')};
    const resp = await fetch('/api/v0/file/upload_file', {method: 'POST', headers,
                                                          credentials: 'include', body: form});
    const text = await resp.text();
    if (!resp.ok) throw new Error('图片上传失败 HTTP ' + resp.status + ': ' + text.slice(0, 300));
    let j; try { j = JSON.parse(text); } catch { throw new Error('图片上传返回异常: ' + text.slice(0, 200)); }
    const biz = (j.data && j.data.biz_data) || j.biz_data || j.data || {};
    const id = biz.id || biz.file_id || biz.image_id;
    if (!id) throw new Error('图片上传未返回 id: ' + text.slice(0, 200));
    refIds.push(id);
  }

  // 3. 对话
  const path = '/api/v0/chat/completion';
  const headers = {...clientHeaders(), 'Content-Type': 'application/json',
    'X-DPP-Bypass-Hook': '1',
    'X-DS-PoW-Response': await makePowHeader(path)};
  const resp = await fetch(path, {method: 'POST', headers, credentials: 'include',
    body: JSON.stringify({chat_session_id: sessionId, parent_message_id: null,
                          model_type: 'default', prompt: prompt, ref_file_ids: refIds,
                          thinking_enabled: false, search_enabled: false,
                          action: null, preempt: false})});
  if (!resp.ok) {
    const t = await resp.text();
    throw new Error('对话请求失败 HTTP ' + resp.status + ': ' + t.slice(0, 300));
  }
  const reader = resp.body.getReader();
  const dec = new TextDecoder();
  let buf = '', text = '', reasoning = '', curType = 'RESPONSE';
  const route = s => {
    if (curType === 'THINK') reasoning += s;
    else {
      text += s;
      if (chunkCb && window[chunkCb]) window[chunkCb]('text', s);
    }
  };
  const onItem = it => {
    if (!it || typeof it !== 'object') return;
    if (Array.isArray(it.v)) { it.v.forEach(onItem); return; }
    const p = typeof it.p === 'string' ? it.p : '';
    if (p === 'response/fragments' && it.o === 'APPEND' && Array.isArray(it.v)) {
      for (const f of it.v) {
        const t = (f && f.type) || 'RESPONSE';
        curType = (t === 'THINK') ? 'THINK' : 'RESPONSE';
        if (typeof (f && f.content) === 'string') route(f.content);
      }
      return;
    }
    if (typeof it.v === 'string') { route(it.v); return; }
  };
  const handle = payload => {
    let parsed; try { parsed = JSON.parse(payload); } catch { return; }
    if (Array.isArray(parsed)) parsed.forEach(onItem); else onItem(parsed);
  };
  for (;;) {
    const {done, value} = await reader.read();
    if (done) break;
    buf += dec.decode(value, {stream: true});
    let idx;
    while ((idx = buf.indexOf('\n\n')) >= 0) {
      const line = buf.slice(0, idx).trim(); buf = buf.slice(idx + 2);
      if (line.startsWith('data:')) handle(line.slice(5).trim());
    }
  }
  if (!text && reasoning) text = reasoning;
  return {chat_session_id: sessionId, text: text.trim(), reasoning: reasoning.trim(),
          has_think: reasoning.length > 0};
}

}