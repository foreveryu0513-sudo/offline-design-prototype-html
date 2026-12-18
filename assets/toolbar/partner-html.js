// The index stays in the internal viewer. Read only selected, approved block files.
function bindPartnerHtml(catalog, reader) {
  async function read(spec, signal) {
    const response = await fetch(spec.url, {signal});
    if (!response.ok) throw Error('Missing export resource');
    const bytes = await response.arrayBuffer();
    if (bytes.byteLength !== spec.size) throw Error('Incomplete export resource');
    if (globalThis.crypto?.subtle) {
      const hash = await crypto.subtle.digest('SHA-256', bytes);
      const hex = Array.from(new Uint8Array(hash), b=>b.toString(16).padStart(2,'0')).join('');
      if (spec.url !== 'media/'+hex+'.json') throw Error('Stale export resource');
    }
    return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
  }
  bindLocalHtml(async (ids, signal, recipient, latest) => {
    if (!recipient || !ids.length || !ids.every(id=>recipient.current.blocks.some(b=>b.id===id)))
      throw Error('No approved edition');
    const versions = latest ? [recipient.current] : [recipient.current, ...recipient.history];
    const loadVersion = async version => {
      const selected = version.blocks.filter(block=>ids.includes(block.id));
      const blocks = await Promise.all(selected.map(async block=>{
        const data = await read(block.asset, signal);
        if (data.recipient!==recipient.id || data.revision!==version.id || data.block.id!==block.id)
          throw Error('Wrong recipient or scope');
        return data.block;
      }));
      return {id:version.id, label:version.label, blocks};
    };
    const [parts, results] = await Promise.all([read(reader,signal), Promise.all(versions.map(loadVersion))]);
    const data = {versions:results.filter(v=>v.blocks.length)};
    if (parts.length!==2 || !data.versions.length) throw Error('Incomplete reader');
    const safe = JSON.stringify(data).replace(/</g,'\\u003c');
    return parts[0] + '<script type="application/json" id="partnerData">' + safe + '<\/script>' + parts[1];
  }, catalog);
}
