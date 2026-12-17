// Pass this browser function to page.evaluate after each state/viewport change.
() => {
  const results = [];
  for (const select of document.querySelectorAll('select:not([multiple])')) {
    if (select.size > 1 || !select.getClientRects().length) continue;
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
  return results;
}
