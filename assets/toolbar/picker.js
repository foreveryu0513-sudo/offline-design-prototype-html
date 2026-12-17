(() => {
  const bar = document.currentScript.previousElementSibling;
  const trigger = bar.querySelector('.dt-picker');
  const label = trigger.querySelector('span');
  const dialog = bar.querySelector('dialog');
  const search = dialog.querySelector('input');
  const list = bar.querySelector('.dt-results');
  const groups = [...list.querySelectorAll('.dt-group')];
  const options = [...list.querySelectorAll('.dt-option')];
  const byId = new Map(options.map(o=>[o.value,o]));
  const visible = () => options.filter(o=>!o.hidden);
  bar.setPage = id => {
    const next = byId.get(id);
    if (!next) throw new Error('Unknown demo page');
    trigger.value = id;
    label.textContent = next.textContent;
    for (const o of options) {
      if (o===next) o.setAttribute('aria-current','page');
      else o.removeAttribute('aria-current');
    }
  };
  const filter = () => {
    const query = search.value.trim().toLocaleLowerCase();
    for (const group of groups) {
      const all = group.querySelector('.dt-label').textContent.toLocaleLowerCase().includes(query);
      for (const o of group.querySelectorAll('.dt-option')) {
        o.hidden = !all && !o.textContent.toLocaleLowerCase().includes(query);
      }
      group.hidden = !group.querySelector('.dt-option:not([hidden])');
    }
    bar.querySelector('.dt-empty').hidden = visible().length !== 0;
    list.scrollTop = 0;
  };
  const choose = o => {
    dialog.close();
    bar.dispatchEvent(new CustomEvent('delivery:select',{detail:o.value}));
  };
  trigger.addEventListener('click',()=>{
    search.value = '';
    filter();
    dialog.showModal();
    trigger.setAttribute('aria-expanded','true');
    search.focus();
    byId.get(trigger.value).scrollIntoView({block:'nearest'});
  });
  search.addEventListener('input', filter);
  dialog.addEventListener('close',()=>{
    trigger.setAttribute('aria-expanded','false');
    trigger.focus({preventScroll:true});
  });
  dialog.querySelector('.dt-close').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('click',e=>{
    if (e.target!==dialog) return;
    const b = dialog.getBoundingClientRect();
    if (e.clientX<b.left || e.clientX>b.right || e.clientY<b.top || e.clientY>b.bottom) dialog.close();
  });
  for (const o of options) o.addEventListener('click',()=>choose(o));
  dialog.addEventListener('keydown',e=>{
    if (e.isComposing || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key==='Escape') { e.preventDefault(); dialog.close(); return; }
    const rows=visible(), i=rows.indexOf(document.activeElement);
    if (!rows.length) return;
    if (e.key==='Enter' && e.target===search) { e.preventDefault(); choose(rows[0]); return; }
    if (!['ArrowDown','ArrowUp','Home','End'].includes(e.key)) return;
    if (e.target===search && search.value && ['Home','End'].includes(e.key)) return;
    e.preventDefault();
    const next={Home:0,End:rows.length-1,ArrowDown:(i+1)%rows.length,
      ArrowUp:i<=0?rows.length-1:i-1}[e.key];
    rows[next].focus();
  });
  bar.setPage(trigger.value);
})();
