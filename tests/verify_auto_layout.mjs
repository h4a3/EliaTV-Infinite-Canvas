// 一键整理的规则验证（对 canvasLayout.layoutCanvasAuto 做单元测试）。
//
// 跑法（不需要浏览器）：
//   npx esbuild frontend/src/canvasLayout.ts --bundle --format=esm --outfile=<tmp>.mjs
//   node tests/verify_auto_layout.mjs <tmp>.mjs
//
// 断言（用户 2026-10-17 定的规则）：
//   1. 同一类节点**每行最多 6 个**，不会一直向下延伸
//   2. 图片节点分**人物 / 场景 / 道具**三类，各自单独一行
//   3. **视频组**离上下其他组更远
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'

const modPath = process.argv[2]
if (!modPath) {
  console.error('用法：node tests/verify_auto_layout.mjs <esbuild 输出的 .mjs>')
  process.exit(2)
}
// ⚠️ 必须转成 file:// URL：相对路径的 import() 在 ESM 里会被当成包名
const { layoutCanvasAuto, groupOf, imageGroupOf } = await import(pathToFileURL(resolve(modPath)).href)

let ok = true
const check = (name, cond, extra = '') => {
  console.log(`  ${cond ? '✓' : '✗'} ${name}${extra ? ' — ' + extra : ''}`)
  if (!cond) ok = false
}

const node = (id, type, x, y, extra = {}) => ({
  id, type, position: { x, y }, data: { title: '', width: 320, height: 320, ...extra },
})

// ── 造数据：文本 8、人物 7、场景 5、道具 4、其他图 3、视频 3、音频 2 ──
const nodes = []
const plan = []
// ⚠️ id 必须带组标签：只有 type 的话三组 image 会生成同名 id，
//    Map 里互相覆盖 → 断言「覆盖了全部节点」直接失败（第一版就踩了）。
const add = (n, type, tag, extra) => {
  for (let k = 0; k < n; k++) {
    const id = `${tag}-${k}`
    nodes.push(node(id, type, 100 + (k % 5) * 400, 2000 - k * 330, extra))
    plan.push({ id, type })
  }
}
add(8, 'text', 'text')
add(7, 'image', 'person', { imgRole: 'person' })
add(5, 'image', 'scene', { imgRole: 'scene' })
add(4, 'image', 'prop', { imgRole: 'prop' })
add(3, 'image', 'other', { imgRole: '' })
add(3, 'video', 'video')
add(2, 'audio', 'audio')

// 故意加一些连线 —— 新规则**不看连线**（用户要的是分组换行）
const edges = [{ source: 'text-0', target: 'person-0' }]

console.log(`节点 ${nodes.length} 个`)
const pos = layoutCanvasAuto(nodes, edges)
const at = (id) => pos.get(id)
if (!at || pos.size !== nodes.length) {
  console.log(`  ✗ 覆盖了全部节点：${pos ? pos.size : 0}/${nodes.length}`)
  process.exit(1)
}

// ── 1. 每行最多 6 个 ──
console.log('\n=== 每行最多 6 个 ===')
// 现在是**横排**：一行最多 6 个，第 7 个换行；组与组纵向换行（人物一行、场景一行）。
// 所以「一行」= 同一个 y；要数的是**每行最多几个**、总行数 = ceil(n/6)。
const rowsOf = (ids) => {
  const rows = new Map()
  for (const id of ids) {
    const p = at(id)
    const key = `${p.y}`
    if (!rows.has(key)) rows.set(key, 0)
    rows.set(key, rows.get(key) + 1)
  }
  return new Map([...rows.entries()].sort((a, b) => Number(a[0]) - Number(b[0])))
}
const byGroup = {}
for (const { id, type } of plan) {
  const g = groupOf(nodes.find((n) => n.id === id))
  ;(byGroup[g] = byGroup[g] || []).push(id)
}
for (const [g, ids] of Object.entries(byGroup)) {
  const rows = rowsOf(ids)
  const perRow = [...rows.values()]
  const expectRows = Math.ceil(ids.length / 6)
  check(`${g}（${ids.length} 个）每行 ≤ 6`, Math.max(...perRow) <= 6, `最多 ${Math.max(...perRow)} 个/行`)
  check(`${g} 排了 ${expectRows} 行`, rows.size === expectRows, `实际 ${rows.size} 行`)
  check(`${g} 首行放满 ${Math.min(6, ids.length)} 个`,
    perRow[0] === Math.min(6, ids.length), `首行 ${perRow[0]} 个`)
}

// ── 2. 图片三类各自单独一行（不同组的 y 不能相同） ──
console.log('\n=== 人物 / 场景 / 道具 各自成组 ===')
// 只有 ≤6 个节点的组才应该整组一行；超过 6 个（人物 7 个）本来就该换行
for (const g of ['person', 'scene', 'prop']) {
  const ids = byGroup[g] || []
  const rows = rowsOf(ids)
  check(`${g} 单独成行（不与别的类共用同一行）`, rows.size === Math.ceil(ids.length / 6),
    `${rows.size} 行`)
}
const rowY = (g) => (byGroup[g] || []).map((id) => at(id).y)[0]
check('人物行与场景行不在同一水平线', rowY('person') !== rowY('scene'))
check('场景行与道具行不在同一水平线', rowY('scene') !== rowY('prop'))

// ── 3. 视频组离上下更远 ──
console.log('\n=== 视频组间距更大 ===')
// 组是纵向排开的 → 比较「视频组上边界」与「上一组下边界」的空档
const bottomOf = (g) => Math.max(...(byGroup[g] || []).map((id) => at(id).y + 320))
const topOf = (g) => Math.min(...(byGroup[g] || []).map((id) => at(id).y))
const videoGap = topOf('video') - bottomOf('prop')
const normalGap = topOf('person') - bottomOf('text')
check('视频组与上一组的间距明显更大',
  videoGap > normalGap * 2, `视频侧 ${videoGap} vs 普通 ${normalGap}`)

// ── 4. 关键词兜底（没标 imgRole 时） ──
console.log('\n=== 未标注时的关键词兜底 ===')
check('标题含「人物」→ person',
  imageGroupOf(node('x', 'image', 0, 0, { title: '人物立绘' })) === 'person')
check('提示词含「场景」→ scene',
  imageGroupOf(node('x', 'image', 0, 0, { genPrompt: '雨夜街道场景' })) === 'scene')
check('提示词含「道具」→ prop',
  imageGroupOf(node('x', 'image', 0, 0, { genPrompt: '一把长剑道具' })) === 'prop')
check('都没命中 → 其他图片',
  imageGroupOf(node('x', 'image', 0, 0, { title: '图片节点 3' })) === 'image')

console.log('\n结果：' + (ok ? '全部通过' : '有失败项'))
process.exit(ok ? 0 : 1)