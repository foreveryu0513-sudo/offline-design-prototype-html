// The host passes the actual rendered state. Never infer it from text or position.
(() => {
  const [states, packages] = /*__PACKAGES__*/[[],[]];
  const route = new Map(states), pages = new Map(packages);
  window.bindPageDownload = (button, status, currentState) => {
    let generation = 0, active;
    const refresh = () => {
      generation++;
      active?.abort();
      active = null;
      const page = pages.get(route.get(currentState()));
      button.hidden = !page;
      button.disabled = !page;
      button.removeAttribute('aria-busy');
      status.textContent = '';
    };
    button.addEventListener('click', async () => {
      const id = currentState(), page = pages.get(route.get(id));
      if (!page || active) return;
      const token = ++generation;
      active = new AbortController();
      const job = active, timeout = setTimeout(() => job.abort(), 30000);
      button.disabled = true;
      button.setAttribute('aria-busy','true');
      status.textContent = '';
      try {
        let bytes;
        if (page.inline) {
          const s = atob(page.inline);
          bytes = new Uint8Array(s.length);
          for (let i=0;i<s.length;i++) bytes[i] = s.charCodeAt(i);
        } else {
          const url = new URL(page.url, location.href);
          const response = await fetch(url, {signal:job.signal, mode:'same-origin',redirect:'error'});
          if (!response.ok) throw Error('Download failed');
          bytes = new Uint8Array(await response.arrayBuffer());
        }
        if (bytes.length !== page.bytes || bytes[0]!==80 || bytes[1]!==75) throw Error('Invalid ZIP');
        if (window.crypto?.subtle) {
          const sum = await crypto.subtle.digest('SHA-256',bytes);
          const hex = Array.from(new Uint8Array(sum),n=>n.toString(16).padStart(2,'0')).join('');
          if (hex!==page.sha) throw Error('Wrong version');
        }
        if (token !== generation || id !== currentState()) return;
        const a = document.createElement('a');
        const url = URL.createObjectURL(new Blob([bytes], {type:'application/zip'}));
        a.href = url;
        a.download = page.name;
        document.body.append(a);
        a.click();
        a.remove();
        setTimeout(()=>URL.revokeObjectURL(url),60000);
      } catch (error) {
        if (token === generation) status.textContent = '代码包下载失败，请重试';
      } finally {
        clearTimeout(timeout);
        if (token === generation) {
          active = null;
          button.disabled = !route.has(currentState());
          button.removeAttribute('aria-busy');
        }
      }
    });
    refresh();
    return refresh;
  };
})();
