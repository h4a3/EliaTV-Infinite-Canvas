// 节点落点策略（frontend/src/placement.ts）回归测试
//
// 运行（在项目根目录 E:\EliaTV-Infinite-Canvas）：
//   cd frontend && node_modules/.bin/esbuild src/placement.ts --format=cjs --outfile=.tmp_placement.cjs
//   node tests/placement_test.cjs
//
// 覆盖：视口外的锚点要回落到视口内、视口内被占用要挪到最近空位、
//       视口被占满要贴到视口外侧、不传视口时退回旧行为。
// 这些用例是真机点击难以稳定复现的（依赖滚动位置），所以用纯逻辑回归来守。
const path = require('path')
const { findFreeSpot, DEFAULT_SIZE } = require(path.join(__dirname, '..', 'frontend', '.tmp_placement.cjs'))

const node = (id, x, y, type = 'image', w = 320, h = 300) => ({
  id, type, position: { x, y }, data: { width: w, height: h },
})
const SIZE = DEFAULT_SIZE.image
const VIEW = { x: 0, y: 0, w: 1000, h: 800 }        // 用户当前可视区域（flow 坐标）
const inside = (r, view) =>
  r.x >= view.x && r.y >= view.y &&
  r.x + SIZE.w <= view.x + view.w && r.y + SIZE.h <= view.y + view.h
const hit = (n, q) =>
  !(q.x + SIZE.w + 48 <= n.position.x || n.position.x + n.data.width + 48 <= q.x ||
    q.y + SIZE.h + 48 <= n.position.y || n.position.y + n.data.height + 48 <= q.y)

let pass = 0, fail = 0
const check = (name, cond, extra = '') => {
  if (cond) { pass++; console.log(`  [PASS] ${name}`) }
  else { fail++; console.log(`  [FAIL] ${name} ${extra}`) }
}

console.log('== 1. 锚点在视口外（源节点在看不见的地方）→ 必须落在视口内 ==')
{
  const nodes = [node('a', 3000, 300)]
  const p = findFreeSpot(nodes, { x: 3400, y: 340 }, SIZE, 1, VIEW)
  check('落点在视口内', inside(p, VIEW), JSON.stringify(p))
  console.log('       ->', JSON.stringify(p))
}

console.log('\n== 2. 锚点在视口内 → 应贴在锚点位置 ==')
{
  const nodes = [node('a', 200, 200)]
  const anchor = { x: 600, y: 240 }
  const p = findFreeSpot(nodes, anchor, SIZE, 1, VIEW)
  check('等于锚点位置', p.x === anchor.x && p.y === anchor.y, JSON.stringify(p))
}

console.log('\n== 3. 锚点被占用 → 视口内最近的空位，且不压住任何节点 ==')
{
  const BIG = { x: 0, y: 0, w: 1500, h: 1200 }
  const nodes = [node('a', 200, 200), node('b', 600, 240)]
  const p = findFreeSpot(nodes, { x: 600, y: 240 }, SIZE, 1, BIG)
  check('不与已有节点重叠', !nodes.some((n) => hit(n, p)), JSON.stringify(p))
  check('仍在视口内', inside(p, BIG), JSON.stringify(p))
  console.log('       ->', JSON.stringify(p))
}

console.log('\n== 4a. 锚点远在视口左侧外 → 应挑视口内离锚点最近（最靠左）的空位 ==')
{
  const nodes = [node('L0', 0, 0)]          // 视口左半被一个节点占住
  const p = findFreeSpot(nodes, { x: -2000, y: 0 }, SIZE, 1, VIEW)
  check('落在视口内', inside(p, VIEW), JSON.stringify(p))
  check('不与已有节点重叠', !hit(nodes[0], p), JSON.stringify(p))
  console.log('       ->', JSON.stringify(p))
}

console.log('\n== 4b. 锚点远在视口右侧外 → 应挑视口内离锚点最近（最靠右）的空位 ==')
{
  const nodes = [node('L0', 0, 0)]
  const p = findFreeSpot(nodes, { x: 5000, y: 0 }, SIZE, 1, VIEW)
  check('落在视口内', inside(p, VIEW), JSON.stringify(p))
  check('偏向右侧（离锚点更近）', p.x > 300, JSON.stringify(p))
  console.log('       ->', JSON.stringify(p))
}

console.log('\n== 5. 视口内被完全占满 → 贴到视口外侧，而不是丢到很远处 ==')
{
  const nodes = [node('big', 0, 0, 'image', 1000, 800)]
  const p = findFreeSpot(nodes, { x: 100, y: 100 }, SIZE, 1, VIEW)
  check('贴在视口右边界之外', p.x >= VIEW.x + VIEW.w, JSON.stringify(p))
  check('纵向未跑到视口下方', p.y <= VIEW.y + VIEW.h, JSON.stringify(p))
  console.log('       ->', JSON.stringify(p))
}

console.log('\n== 6. 不传视口 → 退回旧行为（锚点附近不重叠即可）==')
{
  const nodes = [node('a', 200, 200)]
  const anchor = { x: 600, y: 240 }
  const p = findFreeSpot(nodes, anchor, SIZE, 1)
  check('返回锚点位置', p.x === anchor.x && p.y === anchor.y, JSON.stringify(p))
}

console.log(`\n结果：${pass} 通过 / ${fail} 失败`)
process.exit(fail ? 1 : 0)
