// Read-only use_figma snippet. Prepend `const manifest = <parsed manifest JSON>;`.
// Does not use plugin data, mutate nodes, or trust a hand-entered parent hierarchy.
const errors = [];
const productRoots = new Set(manifest.product_roots || []);
const sectionByContainer = new Map(manifest.sections.map(s => [s.container_id, s.key]));
const allText = new Map();
const visited = new Set();
const foundProducts = new Set();
const styleKeys = new Map();
const styles = {};
function owner(node) {
  for (let p = node.parent; p; p = p.parent) {
    if (sectionByContainer.has(p.id)) return sectionByContainer.get(p.id);
  }
  return null;
}
function textStyle(node) {
  // Strip character ranges: content length is not a style difference.
  const runs = node.getStyledTextSegments([
    'fontName', 'fontSize', 'lineHeight', 'letterSpacing', 'fills', 'textDecoration', 'textCase'
  ]).map(run => {
    const { start, end, characters, ...style } = run;
    return style;
  });
  return {
    runs: runs.filter((run, i) => i === 0 || JSON.stringify(run) !== JSON.stringify(runs[i - 1])),
    textAlignHorizontal: node.textAlignHorizontal,
    textAlignVertical: node.textAlignVertical,
    paragraphSpacing: node.paragraphSpacing,
    paragraphIndent: node.paragraphIndent,
    opacity: node.opacity,
    blendMode: node.blendMode
  };
}
function visit(node) {
  if (visited.has(node.id)) return;
  visited.add(node.id);
  if (productRoots.has(node.id)) { foundProducts.add(node.id); return; }
  if ('visible' in node && !node.visible) return;
  if (node.type === 'TEXT' && node.characters.trim()) {
    const actualStyle = textStyle(node);
    const encoded = JSON.stringify(actualStyle);
    if (!styleKeys.has(encoded)) {
      const key = 's' + styleKeys.size;
      styleKeys.set(encoded, key);
      styles[key] = actualStyle;
    }
    allText.set(node.id, {node_id: node.id, text: node.characters, section: owner(node), style: styleKeys.get(encoded)});
  }
  if ('children' in node) for (const child of node.children) visit(child);
}
for (const id of manifest.scope_roots) {
  const root = await figma.getNodeByIdAsync(id);
  if (root) visit(root); else errors.push('Missing scope root ' + id);
}
for (const id of productRoots) {
  if (!foundProducts.has(id)) errors.push('Product exclusion was not encountered in scope: ' + id);
}
const sections = [];
for (const s of manifest.sections) {
  const node = await figma.getNodeByIdAsync(s.container_id);
  if (!node || !visited.has(node.id)) { errors.push('Missing section in scope: ' + s.key); continue; }
  sections.push({key: s.key, container_id: node.id, parent: owner(node)});
}
return {
  source: 'figma-node-read',
  scope_roots: manifest.scope_roots,
  product_roots: manifest.product_roots || [],
  sections,
  styles,
  texts: [...allText.values()],
  errors
};
