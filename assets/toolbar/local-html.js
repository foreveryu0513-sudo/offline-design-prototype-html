// Static files are assembled as text. No HTML is evaluated on the live page.
function staticLocalHtml(index) {
  return async (ids, signal) => {
    async function get(path) {
      if (!path) throw Error('Missing export');
      const response = await fetch(path, {signal});
      if (!response.ok) throw Error('Missing export data');
      return response.json();
    }
    const spec = await get(index[ids.join(',')]);
    const media = Object.assign({}, ...await Promise.all(spec.media.map(get)));
    const parts = spec.parts.map(p => typeof p === 'number' ? media[p] : p);
    if (parts.some(p=>typeof p !== 'string')) throw Error('Missing media');
    const file = new Blob(parts, {type:'text/html;charset=utf-8'});
    if (file.size !== spec.bytes) throw Error('Incomplete export');
    return file;
  };
}

function bindLocalHtml(build, catalog) {
  const trigger = document.getElementById('localHtml');
  const dlg = document.getElementById('localDialog');
  const form = dlg.querySelector('form');
  const choices = [...form.querySelectorAll('#localChoices input')];
  const recipients = [...form.querySelectorAll('#localRecipients input')];
  const current = form.querySelector('#localCurrent');
  const history = form.querySelector('#localHistory');
  if (!!current !== !!catalog) throw Error('Missing scoped export catalog');
  const target = () => recipients.length ? catalog?.find(c=>c.id===recipients.find(r=>r.checked)?.value) : catalog?.[0];
  const status = dlg.querySelector('#localStatus');
  const save = dlg.querySelector('#localSave');
  let pending;
  const selection = () => choices.filter(el=>el.checked && !el.parentElement.hidden);
  function refresh() {
    const recipient = target();
    const missing = catalog && !recipient;
    for (const el of recipients) el.disabled = !!pending;
    for (const el of choices) {
      const hidden = !!recipient && !recipient.current.blocks.some(b=>b.id===el.value);
      el.parentElement.hidden = hidden;
      el.disabled = hidden || !!pending || !!missing;
    }
    const active = selection();
    if (current) {
      const earlier = recipient?.history.filter(v=>v.blocks.some(b=>active.some(el=>el.value===b.id))) || [];
      if (!earlier.length) current.checked = true;
      current.disabled = !earlier.length || !!pending;
      history.hidden = current.checked;
      history.textContent = current.checked ? '' : '还将包含已确认可外发的' + earlier.map(v=>v.label).join('、');
    }
    save.disabled = !!missing || !active.length || !!pending;
    save.textContent = pending ? '正在生成…' : '下载 HTML';
    status.textContent = !missing && !active.length ? '请至少选择一项。' : '';
  }
  trigger.addEventListener('click', () => {
    form.reset();
    refresh();
    dlg.showModal();
  });
  function cancel() {
    pending?.abort();
    pending = null;
    dlg.close();
    trigger.focus({preventScroll:true});
  }
  dlg.querySelector('#localCancel').onclick = cancel;
  dlg.addEventListener('cancel', e=>{e.preventDefault();cancel()});
  dlg.addEventListener('keydown', e=>e.stopPropagation());
  form.addEventListener('change', e=>{
    if (recipients.includes(e.target)) current.checked = true;
    refresh();
  });
  form.addEventListener('submit', async e => {
    e.preventDefault();
    refresh();
    if (save.disabled || !dlg.open) return;
    const selected = selection();
    const recipient = target();
    const latest = !current || current.checked;
    const job = pending = new AbortController();
    refresh();
    try {
      const ids = selected.map(el=>el.value);
      const result = catalog ? await build(ids, job.signal, recipient, latest) : await build(ids, job.signal);
      if (pending !== job || !dlg.open) return;
      const file = typeof result === 'string' ? new Blob([result],{type:'text/html;charset=utf-8'}) : result;
      if (!(file instanceof Blob) || !file.size || !file.type.startsWith('text/html')) throw Error('Expected HTML');
      const name = [recipient?.name, recipient && (latest ? '最新版' : '含历史版'),
        recipient ? null : document.title.split('｜')[0], ...selected.map(el=>el.parentElement.textContent.trim())].filter(Boolean).join('-');
      const a = document.createElement('a');
      a.download = Array.from(name.replace(/[\\/:*?"<>|\x00-\x1F]/g,'-')).slice(0,60).join('') + '.html';
      const url = a.href = URL.createObjectURL(file);
      document.body.append(a);
      try { a.click(); } finally { a.remove(); setTimeout(()=>URL.revokeObjectURL(url),60000); }
      cancel();
    } catch (error) {
      if (pending !== job) return;
      job.abort();
      pending = null;
      refresh();
      status.textContent = '文件生成失败，请重试。';
    }
  });
}
