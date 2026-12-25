// 選股頁、個股卡的程式走得到 D 的哪些資料（tests/test_lab.py::test_pick_side_never_reads_late_data）。
// 用法：node late_reach.js <acorn 的路徑> < 頁面的 JS → 每行一個「資料」或「資料.欄位」（算出來的欄位寫 .*）。
// 做法：頂層宣告當節點，用到的名字當連線，從選股頁的入口走一遍；同一個函式裡自己宣告的名字不算（遮蔽）。寧可多報。
const acorn = require(process.argv[2]), src = require('fs').readFileSync(0, 'utf8');
const ROOTS = ['vPkTw', 'vPkUs', 'vStk', 'vChip', 'vIdx', 'renderStock', 'renderCo', 'ucRender', 'openGl', 'jump', 'buildNav'];
const STOP = new Set(['VIEWS', 'go', 'vOpp', 'vSt', 'vMac', 'vMacSt', 'vCfgPlan', 'vCfgSt', 'vBo']);
const ALIAS = {ADV: 'adv', MAC: 'mac', CFG: 'cfg', HL: 'hl', OPT: 'opt', VL: 'vlog', SJ: 'sigj'};
const units = {};
function names(p, o) {
  if (!p) return o;
  if (p.type === 'Identifier') o.push(p.name);
  else if (p.type === 'ObjectPattern') p.properties.forEach(q => names(q.value || q.argument, o));
  else if (p.type === 'ArrayPattern') p.elements.forEach(q => names(q, o));
  else if (p.type === 'AssignmentPattern') names(p.left, o);
  else if (p.type === 'RestElement') names(p.argument, o);
  return o;
}
function each(n, f) {
  if (!n || typeof n !== 'object') return;
  if (Array.isArray(n)) { n.forEach(x => each(x, f)); return; }
  if (!n.type) return;
  f(n);
  for (const k in n) {
    if (k === 'start' || k === 'end') continue;
    if (n.type === 'MemberExpression' && k === 'property' && !n.computed) continue;
    if (n.type === 'Property' && k === 'key' && !n.computed) continue;
    each(n[k], f);
  }
}
function scan(n) {
  const loc = new Set(), ids = new Set(), use = new Set();
  each(n, x => {
    if (x.type === 'VariableDeclarator') names(x.id, []).forEach(v => loc.add(v));
    if (/Function/.test(x.type)) x.params.forEach(p => names(p, []).forEach(v => loc.add(v)));
  });
  each(n, x => {
    if (x.type === 'Identifier' && !loc.has(x.name)) ids.add(x.name);
    if (x.type !== 'MemberExpression') return;
    const o = x.object, f = x.computed ? '*' : x.property.name;
    if (o.type === 'Identifier' && !loc.has(o.name)) {
      if (o.name === 'D') use.add(f);
      else if (ALIAS[o.name]) use.add(ALIAS[o.name] + '.' + f);
    } else if (o.type === 'LogicalExpression' && o.left.type === 'MemberExpression' && o.left.object.type === 'Identifier' && o.left.object.name === 'D'
               && !o.left.computed && !loc.has('D')) use.add(o.left.property.name + '.' + f);      // (D.x||{}).y
  });
  return {ids, use};
}
for (const s of acorn.parse(src, {ecmaVersion: 2023}).body) {
  if (s.type === 'FunctionDeclaration') units[s.id.name] = scan(s);
  else if (s.type === 'VariableDeclaration') s.declarations.forEach(d => { const r = scan(d.init); names(d.id, []).forEach(v => { units[v] = r; }); });
}
const seen = new Set(), q = [...ROOTS], out = new Set();
for (const r of ROOTS) if (!units[r]) { console.error('找不到入口 ' + r); process.exit(1); }
while (q.length) {
  const n = q.shift();
  if (seen.has(n) || STOP.has(n) || !Object.prototype.hasOwnProperty.call(units, n)) continue;
  seen.add(n); units[n].use.forEach(u => out.add(u)); q.push(...units[n].ids);
}
console.log([...out].sort().join('\n'));
