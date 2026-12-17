// Pass this browser function to page.evaluate after each state/viewport change.
() => {
  const results = [];
  for (const select of document.querySelectorAll('select:not([multiple])')) {
    if (select.closest('[data-product-root]') || select.size > 1 || !select.getClientRects().length) continue;
    const s = getComputedStyle(select);
    if (s.visibility === 'hidden') continue;
    const host = select.closest('.delivery-page-select, [data-page-select]');
    const arrow = host?.querySelector('svg, [data-select-arrow]');
    const box = select.getBoundingClientRect(), a = arrow?.getBoundingClientRect();
    const rtl = s.direction === 'rtl';
    const right = a && (rtl ? a.left-box.left : box.right-a.right);
    const start = parseFloat(s.paddingInlineStart), end = parseFloat(s.paddingInlineEnd);
    const width = select.clientWidth - start - end;
    const measure = document.createElement('span');
    Object.assign(measure.style, {font:s.font, fontSize:s.fontSize, fontFamily:s.fontFamily,
      fontWeight:s.fontWeight, letterSpacing:s.letterSpacing, whiteSpace:'pre', position:'fixed',
      inset:'0 auto auto 0', width:'max-content',visibility:'hidden',padding:'0',border:'0',
      textTransform:s.textTransform});
    document.body.append(measure);
    let longest = 0;
    for (const option of select.options) {
      measure.textContent=option.label;
      longest=Math.max(longest,measure.getBoundingClientRect().width);
    }
    measure.remove();
    const issues=[];
    if (s.appearance !== 'none' || !a || a.width<=0 || a.height<=0 ||
        getComputedStyle(arrow).visibility==='hidden') issues.push('uncontrolled arrow');
    if (a && (right < 15.99 || Math.abs((box.top+box.bottom-a.top-a.bottom)/2)>1))
      issues.push('arrow inset or alignment');
    if (start<16 || end<44 || (a && end-right-a.width<7.99)) issues.push('spacing');
    if (longest>width+0.5 || !select.selectedOptions[0]?.label.trim()) issues.push('label');
    results.push({id:select.id, right, start, end, longest, width, issues});
  }
  // Scope this contract to the common delivery shell, never to its product previews.
  for (const bar of document.querySelectorAll('.delivery-toolbar')) {
    if (!bar.getClientRects().length || getComputedStyle(bar).visibility==='hidden') continue;
    const btn = bar.querySelector('.dt-picker');
    if (!btn) { results.push({id:bar.id,issues:['missing picker']}); continue; }
    const label = btn.querySelector('span'), svg=btn.querySelector('svg');
    const s=getComputedStyle(btn), rtl=s.direction==='rtl', box=btn.getBoundingClientRect();
    const a=svg?.getBoundingClientRect(), l=label?.getBoundingClientRect();
    const right = a && (rtl ? a.left-box.left : box.right-a.right);
    const start=parseFloat(s.paddingInlineStart), end=parseFloat(s.paddingInlineEnd);
    const issues=[];
    const iconOK=(icon,path,viewBox,stroke)=> {
      if (!icon || icon.childElementCount!==1 || icon.getAttribute('viewBox')!==viewBox ||
          icon.firstElementChild.localName!=='path' || icon.firstElementChild.getAttribute('d')!==path)
        return false;
      const pen=getComputedStyle(icon.firstElementChild);
      return pen.strokeLinecap==='round' && pen.strokeLinejoin==='round' &&
        pen.stroke!=='none' && pen.fill==='none' && Math.abs(parseFloat(pen.strokeWidth)-stroke)<0.01 &&
        pen.visibility==='visible' && Number(pen.opacity)>0 && Number(getComputedStyle(icon).opacity)>0;
    };
    if (!iconOK(svg,'m3 6 5 5 5-5','0 0 16 16',1.7) || !a ||
        Math.abs(a.width-16)>0.1 || Math.abs(a.height-16)>0.1) issues.push('arrow shape');
    if (!a || Math.abs(right-16)>0.1 || Math.abs(box.top+box.bottom-a.top-a.bottom)>1)
      issues.push('arrow inset or alignment');
    if (start<16 || end<44 || (a && l && (rtl ? l.left-a.right : a.left-l.right)<8)) issues.push('spacing');
    if (!l || !label.textContent.trim() || label.scrollWidth>label.clientWidth+1 ||
        label.scrollHeight>label.clientHeight+1 || l.top<box.top || l.bottom>box.bottom)
      issues.push('label');
    if (box.height<44 || s.borderRadius!=='8px' || bar.scrollWidth>bar.clientWidth+1) issues.push('control');
    const menu=bar.querySelector('.dt-menu');
    const expanded=btn.getAttribute('aria-expanded')==='true';
    if (!menu || expanded!==!!menu.getClientRects().length) issues.push('picker visibility');
    if (menu && expanded) {
      const m=menu.getBoundingClientRect();
      const gap=menu.hasAttribute('data-above') ? box.top-m.bottom : m.top-box.bottom;
      if (Math.abs(m.left-box.left)>1 || Math.abs(m.width-box.width)>1 || Math.abs(gap-6)>1)
        issues.push('picker anchor');
      if (menu.matches(':modal') || menu.getAttribute('aria-modal')==='true' ||
          !btn.contains(document.elementFromPoint(box.left+box.width/2,box.top+box.height/2)))
        issues.push('modal picker');
      if (m.height<1 || menu.scrollWidth>menu.clientWidth+1 || m.top<0 || m.bottom>innerHeight+1)
        issues.push('picker overflow');
    }
    const action=bar.querySelector('.dt-download');
    if (action && !action.hidden) {
      const icon=action.querySelector('svg');
      if (!iconOK(icon,'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5','0 0 24 24',1.8) ||
          (innerWidth>=360 && Math.abs(icon.getBoundingClientRect().width-17)>0.1) ||
          action.getBoundingClientRect().height<44 || action.scrollWidth>action.clientWidth+1)
        issues.push('download control');
    }
    results.push({id:bar.id,right,start,end,width:box.width,issues});
  }
  return results;
}
