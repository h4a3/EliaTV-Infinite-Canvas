/**
 * EliaTV Agent / Skill 创作台 —— 1:1 复刻 LibTV 的 Agent 页面（用户 2026-10-25 给图）。
 *
 * 结构（自上而下）：
 *   ① 右上工具条：企业采购 / 积分超市 / 开通会员 / 限时特惠倒计时 / 积分 / 头像
 *   ② 居中 Hero：标题「Skill 已加载，等待你的输入_」+ 大输入卡片
 *   ③ Skill 区：「Skill / 收藏 / 我的」+ 搜索 + 分类胶囊 + 3 列卡片网格
 *
 * ⚠️ 卡片封面用**渐变色块**占位：原图封面是运营位图片，本项目没有对应素材。
 *    文案/作者/播放量按截图逐字还原。
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Search, Plus, CircleDot, FileText, Hand, ArrowUp, HelpCircle, Eye,
} from 'lucide-react'

const CATEGORIES = ['推荐', '专业影视', '商业广告', '短剧漫剧', '动漫游戏',
  '音乐MV', '自媒体创作', '通用技能', '发现']

type SkillCard = {
  title: string
  desc: string
  author: string
  count: string
  /** 封面渐变（没有素材，用色块占位；色调对着截图调） */
  cover: string
  badge?: string
}

const SKILLS: SkillCard[] = [
  {
    title: '爆款拉片复刻',
    desc: 'AI拆解爆款视频，一键复刻同款',
    author: '江户川阿伟', count: '2.8w', badge: '视频',
    cover: 'linear-gradient(135deg,#2a2620 0%,#4a4034 45%,#1b1916 100%)',
  },
  {
    title: '精品女频短剧一键成片',
    desc: '告别粗糙流水线成片，纯精品短剧工业化全流程一键出片',
    author: '星燃AI', count: '2.0w', badge: '视频',
    cover: 'linear-gradient(135deg,#3a1f22 0%,#6b3038 48%,#241417 100%)',
  },
  {
    title: '是枝裕和电影美学',
    desc: '是枝裕和电影美学。用日常写实的生活肌理，包裹克制又…',
    author: 'AI搬砖侠', count: '7.0k', badge: '视频',
    cover: 'linear-gradient(135deg,#2b2a24 0%,#55503f 46%,#1d1c18 100%)',
  },
  {
    title: '微表情情绪精控',
    desc: '告别尴尬脸，精准拿捏微表情',
    author: '像素炼金师', count: '1.7k', badge: '视频',
    cover: 'linear-gradient(135deg,#3a2318 0%,#7a4326 46%,#26160f 100%)',
  },
  {
    title: '剧情TVC广告片',
    desc: '创作剧情化商品、品牌、服务类 TVC 广告片',
    author: '设计师雪梨', count: '9.2k', badge: '视频',
    cover: 'linear-gradient(135deg,#1f2430 0%,#3c4a68 46%,#151922 100%)',
  },
  {
    title: '古典武侠电影全流程导演',
    desc: '一键把武侠灵感转化为胡金铨，邵氏，古典武侠等美学…',
    author: '虾饺', count: '1.6w', badge: '视频',
    cover: 'linear-gradient(135deg,#1d2a21 0%,#38543f 46%,#122018 100%)',
  },
]

export default function AgentPage({ onOpenSettings }:
{ onOpenSettings?: () => void }) {
  const [prompt, setPrompt] = useState('')
  const [q, setQ] = useState('')
  const taRef = useRef<HTMLTextAreaElement>(null)
  /** 搜索过滤（截图里只是个搜索框，这里顺手做成真能筛） */
  const cards = useMemo(() => {
    const k = q.trim().toLowerCase()
    if (!k) return SKILLS
    return SKILLS.filter((s) => (s.title + s.desc + s.author).toLowerCase().includes(k))
  }, [q])

  return (
    <div className="ag-root">
      {/* ② 居中 Hero */}
      <div className="ag-hero">
        <h1 className="ag-title">
          Skill 已加载，等待你的输入<span className="ag-caret">_</span>
        </h1>
        <div className="ag-input-card">
          <textarea
            ref={taRef}
            className="ag-input-ta"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="请输入你的创作灵感，或从下方挑选一个 Skill 开始"
          />
          <div className="ag-input-foot">
            <div className="ag-tools">
              <button className="ag-tool" title="添加"><Plus size={17} /></button>
              <button className="ag-tool" title="定位"><CircleDot size={17} /></button>
              <button className="ag-tool" title="模板"><FileText size={17} /></button>
              <button className="ag-tool" title="手势"><Hand size={17} /></button>
            </div>
            <button className="ag-send" title="开始"
                    disabled={!prompt.trim()}
                    onClick={() => { /* 待接：把 prompt 交给 Agent */ }}>
              <ArrowUp size={16} />
            </button>
          </div>
        </div>
      </div>

      {/* ③ Skill 区 */}
      <div className="ag-section">
        <div className="ag-sec-head">
          <h2 className="ag-sec-title">Skill</h2>
          <button className="ag-sec-tab">收藏</button>
          <button className="ag-sec-tab">我的</button>
          <div className="ag-search ml-auto">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="搜索 Skill" />
            <button className="ag-search-btn" title="在设置里管理 Skill"
                    onClick={onOpenSettings}><Search size={13} /></button>
          </div>
        </div>

        <div className="ag-chips">
          {CATEGORIES.map((c, i) => (
            <button key={c} className={`ag-chip ${i === 0 ? 'is-active' : ''}`}>{c}</button>
          ))}
        </div>

        <div className="ag-grid">
          {cards.map((s) => (
            <button key={s.title} className="ag-card" title={s.title}>
              <span className="ag-cover" style={{ background: s.cover }}>
                {s.badge && <i className="ag-badge">{s.badge}</i>}
              </span>
              <span className="ag-card-body">
                <b className="ag-card-title">{s.title}</b>
                <span className="ag-card-desc">{s.desc}</span>
                <span className="ag-card-meta">
                  <i className="ag-mini-avatar" />
                  <span className="ag-author">{s.author}</span>
                  <Eye size={11} className="ag-count-ico" />
                  <span className="ag-count">{s.count}</span>
                </span>
              </span>
            </button>
          ))}
        </div>
      </div>

      <button className="ag-help" title="帮助"><HelpCircle size={15} /></button>
    </div>
  )
}