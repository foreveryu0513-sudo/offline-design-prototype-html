(() => {
  const bar = document.currentScript.previousElementSibling;
  const trigger = bar.querySelector('.dt-picker');
  const label = trigger.querySelector('span');
  const menu = bar.querySelector('.dt-menu');
  const search = menu.querySelector('input');
  const list = bar.querySelector('.dt-results');
  const groups = [...list.querySelectorAll('.dt-group')];
  const options = [...list.querySelectorAll('.dt-option')];
  const byId = new Map(options.map(o=>[o.value,o]));
  const visible = () => options.filter(o=>!o.hidden);
  bar.setPage = id => {
    const next = byId.get(id);
    if (!next) throw new Error('Unknown demo page');
    if (id !== trigger.value) close();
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
  // The anchor owns position and width. Only the available height depends on the viewport.
  const fit = () => {
    const rect = trigger.getBoundingClientRect();
    const view = window.visualViewport;
    const top = view?.offsetTop ?? 0;
    const below = top + (view?.height ?? innerHeight) - rect.bottom - 14;
    const above = rect.top - top - 14;
    const up = below < 200 && above > below;
    menu.toggleAttribute('data-above', up);
    menu.style.setProperty('--dt-room', Math.max(0, up ? above : below) + 'px');
  };
  const observer = new ResizeObserver(() => { if (!menu.hidden) fit(); });
  const close = (refocus = false) => {
    if (menu.hidden) return;
    menu.hidden = true;
    trigger.setAttribute('aria-expanded','false');
    observer.disconnect();
    window.removeEventListener('resize', fit);
    document.removeEventListener('scroll', onScroll, true);
    window.visualViewport?.removeEventListener('resize',fit);
    window.visualViewport?.removeEventListener('scroll',fit);
    document.removeEventListener('pointerdown', outside, true);
    document.removeEventListener('focusin', outside);
    window.removeEventListener('blur', onBlur);
    if (refocus) trigger.focus({preventScroll:true});
  };
  const outside = e => {
    if (!menu.contains(e.target) && !trigger.contains(e.target)) close();
  };
  const onBlur = () => close();
  const onScroll = e => { if (!menu.contains(e.target)) fit(); };
  const choose = o => {
    close(true);
    bar.dispatchEvent(new CustomEvent('delivery:select',{detail:o.value}));
  };
  trigger.addEventListener('click',()=>{
    if (!menu.hidden) return close(true);
    search.value = '';
    filter();
    fit();
    menu.hidden = false;
    trigger.setAttribute('aria-expanded','true');
    observer.observe(trigger);
    window.addEventListener('resize',fit);
    document.addEventListener('scroll',onScroll,true);
    window.visualViewport?.addEventListener('resize',fit);
    window.visualViewport?.addEventListener('scroll',fit);
    document.addEventListener('pointerdown',outside,true);
    document.addEventListener('focusin',outside);
    window.addEventListener('blur',onBlur);
    // Avoid opening a mobile keyboard until the user taps search.
    const current = byId.get(trigger.value);
    (matchMedia('(pointer: coarse)').matches ? current : search).focus({preventScroll:true});
    const row = current.getBoundingClientRect(), viewport = list.getBoundingClientRect();
    if (row.bottom > viewport.bottom) list.scrollTop += row.bottom - viewport.bottom;
  });
  search.addEventListener('input', filter);
  menu.querySelector('.dt-close').addEventListener('click',()=>close(true));
  for (const o of options) o.addEventListener('click',()=>choose(o));
  bar.querySelector('.dt-anchor').addEventListener('keydown',e=>{
    if (menu.hidden || e.isComposing || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key==='Escape') { e.preventDefault(); e.stopPropagation(); close(true); return; }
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
