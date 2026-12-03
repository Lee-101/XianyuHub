export const operationsLessons = [
  {
    id: 'account',
    title: '账号与平台规则',
    summary: '准备店铺和协作权限，确认平台要求后再试卖。',
    checks: [
      '用一个店铺账号起步，核对所卖类目的发布、资质、费用和买家保障要求。',
      '核清新品或二手、发货地、退货信息。发布规则和收费按闲鱼当前页面确认。',
      '伙伴先通过自己的工作台账号学习和协作。要代回闲鱼消息时，先核实平台允许的授权方式。',
    ],
    action: { label: '打开账号配置', path: '/accounts' },
  },
  {
    id: 'selection',
    title: '选品',
    summary: '从一个细分类目挑出首批值得买样的商品。',
    checks: [
      '先选 3–5 款同类商品。便于买样、拍照、核实规格和处理退货的小件适合首轮试卖。',
      '用闲鱼同类挂牌价、商品描述和公开评价了解价格区间及买家关心的问题。',
      '从同类商品的差评和买家提问里，找出容易造成退货的规格和使用场景。',
      '同时考虑运费、破损、缺货和退货处理成本，优先验证自己能稳定交付的商品。',
    ],
    action: { label: '打开选品雷达', path: '/radar/smart' },
  },
  {
    id: 'sourcing',
    title: '核验货源',
    summary: '对比供应商，用正常订单验证真实履约。',
    checks: [
      '问清是否支持一件代发、日常采购价、现货规格、发货地、出单时间和偏远地区运费。',
      '优先通过可留存凭证的渠道下单，把样品寄到自己手里，核对实物、包裹、物流和签收。',
      '提前问清缺货通知、破损补寄、退货地址和运费责任，并保留可替换的供应商。',
    ],
  },
  {
    id: 'listing',
    title: '定价与上架',
    summary: '核对实际成本，把买家需要的规格和服务写清楚。',
    checks: [
      '用日常采购价算预计单笔利润，计入运费、平台费用和预计售后成本。',
      '核对售价对应的规格、新旧状态、发货地和发货时效。配件与整机按实际可购价格展示。',
      '使用自己拍摄或有权使用的图片，首图展示实际商品，详情补齐尺寸和售后约定。',
    ],
    action: { label: '打开发布商品', path: '/goods/publish' },
  },
  {
    id: 'service',
    title: '客服与转化',
    summary: '用准确的回复解决买家的购买顾虑。',
    checks: [
      '先答买家问的规格、价格或到货时间，再补一个能帮助判断适配性的问题。',
      '把核实过的参数、交期和售后说明整理成商品 FAQ，拿不准的事项由人工核对后回复。',
      '需要伙伴代回或启用第三方智能客服时，先确认闲鱼允许的授权方式。',
    ],
    action: { label: '打开在线消息', path: '/messages/inbox' },
  },
  {
    id: 'fulfillment',
    title: '发货与售后',
    summary: '确认真实物流，并按约定处理缺货、破损和退货。',
    checks: [
      '确认付款、规格和供应商库存后安排发货，买家联系方式和地址仅用于必要的履约。',
      '核对承运商、运单号和实际物流状态，在闲鱼 App 为实物订单填写运单。',
      '缺货或异常时及时联系买家，按照平台规则和对买家的承诺处理补发、退货或退款。',
    ],
    action: { label: '打开订单管理', path: '/orders/list' },
  },
  {
    id: 'review',
    title: '数据复盘',
    summary: '记录变化、找出卡点，再调整一个因素观察。',
    checks: [
      '按同一时间段对照浏览、真实咨询、付款和退款。把「想要」与会话咨询分开记录。',
      '有浏览没成交时，先看买家反复问什么，从规格图、适配说明、报价或交期里选一项验证。',
      '按实际结算和已知成本算收益，把仍缺平台费用或退款金额的订单标为待核对。',
    ],
    action: { label: '打开商品管理', path: '/goods/items' },
  },
  {
    id: 'scale',
    title: '分工与扩量',
    summary: '先跑通少量订单，再依据交期、售后和收益决定是否扩量。',
    checks: [
      '给每个商品明确一位负责人。伙伴可以维护货源比较、实拍图和常见问题，你核对发布和履约。',
      '先核对稳定采购价、可卖库存、实际结算、退款损失和每单占用的时间，再决定是否增加商品。',
      '有缺货、货不对版、未解决售后或单笔亏损时，先处理原因并确认供应商复测结果。',
      '考虑活动或付费推广时，用当前实际费率重算利润，并记录新增费用与带来的有效订单。',
    ],
  },
] as const

export const operationsTemplates = [
  {
    id: 'supplier',
    title: '供应商怎么问',
    lines: [
      '你好，我想先按正常订单买样，后续考虑一件代发。',
      '请问在售规格、现货数量、日常采购价和运费是多少？',
      '从哪里发货，付款后多久发出？缺货或物流异常怎么通知？',
      '货不对版、破损或退货时，收件地址和运费怎么处理？',
    ],
  },
  {
    id: 'sample',
    title: '样品怎么验',
    lines: [
      '商品和供应商｜____',
      '实物尺寸、材质、颜色和包装是否与描述一致｜____',
      '实付采购价、运费、发货及签收时间｜____',
      '异常反馈、退货流程及供应商答复｜____',
      '是否上架及原因｜____',
    ],
  },
  {
    id: 'margin',
    title: '单笔利润怎么算',
    lines: [
      '预计利润 = 成交价 − 采购价 − 发货运费 − 平台费用 − 预计售后成本',
      '成交价｜____ 元    采购价｜____ 元    发货运费｜____ 元',
      '平台费用｜____ 元    预计售后成本｜____ 元    预计利润｜____ 元',
      '实际复盘用平台结算金额，已扣除的费用无需再扣，另记录自己承担的退换运费。',
    ],
  },
  {
    id: 'reply',
    title: '售后问题怎么回',
    lines: [
      '收到，我先核对这笔订单和商品情况。方便描述一下问题，并通过闲鱼发张相关照片吗？',
      '我会在核实后告诉你可处理的方案。涉及补发、退货或退款，我们按这笔订单的售后流程处理。',
    ],
  },
  {
    id: 'listing',
    title: '发布前核对什么',
    lines: [
      '商品名、型号、规格、颜色、新旧状态｜____',
      '主图是否与售价对应，尺寸和配件是否写清｜____',
      '库存、发货地、交期、运费和退货条件是否核实｜____',
      '图片使用权、类目要求及预计单笔利润｜____',
    ],
  },
  {
    id: 'presale',
    title: '售前规格和交期怎么回',
    lines: [
      '你看的是____规格，目前核实的价格是____元。',
      '这款适合____。如果你方便说一下____，我可以帮你核对能否使用。',
      '库存和发货时间我再确认一下，确认后给你准确答复。',
    ],
  },
  {
    id: 'delivery',
    title: '待发货和物流异常怎么处理',
    lines: [
      '确认平台付款状态、商品规格和上游库存，再安排发货。',
      '核对真实承运商、运单号和物流记录，再回填闲鱼订单。',
      '遇到缺货或延迟，核实可发时间，告知买家并按平台流程处理改期或退款。',
      '订单、异常原因、处理人、下次核对时间｜____',
    ],
  },
  {
    id: 'handover',
    title: '今天怎么交接给伙伴',
    lines: [
      '已验证的商品、供应商与最新条件｜____',
      '待核实的采购、规格、运费或交期｜____',
      '正在处理的售后及下次跟进时间｜____',
      '下一项待办、负责人、完成标准｜____',
    ],
  },
  {
    id: 'weekly',
    title: '一周结束怎么复盘',
    lines: [
      '商品、统计时段及最近一次改动｜____',
      '浏览、真实咨询、付款订单、退款｜____',
      '买家最常问的规格、运费或交期问题｜____',
      '已核算的订单收益与缺失数据｜____',
      '下次只改一项，记录观察日期与判断依据｜____',
    ],
  },
] as const

export const materialCategories = [
  { id: 'guide', label: '运营方法论' },
  { id: 'rules', label: '平台规则' },
  { id: 'review', label: '复盘归因' },
  { id: 'supplement', label: '补充资料' },
  { id: 'archive', label: '历史参考与审查' },
] as const

export type MaterialCategory = typeof materialCategories[number]['id']

export const operationsMaterials = [
  {
    id: 'methodology-current',
    title: '闲鱼电商完整实操方法论',
    format: 'Markdown',
    filename: '闲鱼电商完整实操方法论（现行版）.md',
    category: 'guide',
    description: '完整版 · 十四章，涵盖起步、选品、供应商筛选、定价、客服、发货与复盘。',
  },
  {
    id: 'platform-rules',
    title: '闲鱼平台规则手册',
    format: 'Markdown',
    filename: '闲鱼平台规则要点.md',
    category: 'rules',
    description: '账号、发布、费用、售后与第三方工作台的规则。2026 年 12 月 2 日核对。',
  },
  {
    id: 'operating-guide',
    title: '闲鱼运营执行手册（速查）',
    format: 'Markdown',
    filename: '闲鱼运营执行手册.md',
    category: 'guide',
    description: '六步速查清单，适合首单和日常检查。',
  },
  {
    id: 'methodology-audit',
    title: '方法论风险提示',
    format: 'Markdown',
    filename: '闲鱼方法论冲突比对.md',
    category: 'rules',
    description: '先看需要停用或核验的做法，再跳到相关章节。',
  },
  {
    id: 'mind-map',
    title: '闲鱼电商思维导图（原件）',
    format: 'HTML',
    filename: '百万Sir闲鱼电商思维导图.html',
    category: 'archive',
    description: '折叠查看历史流程。原始文字大纲在导图页可打开。',
  },
  {
    id: 'outline',
    title: '思维导图大纲',
    format: 'Markdown',
    filename: '思维导图大纲.md',
    category: 'archive',
    listed: false,
    description: '与思维导图同源的文本大纲，可导入思维导图工具。',
  },
  {
    id: 'methodology',
    title: '闲鱼电商完整实操方法论（原稿）',
    format: 'Markdown',
    filename: '闲鱼电商完整实操方法论.md',
    category: 'archive',
    description: '保留旧案例与话术。涉及账号、宣传及履约的旧建议已在冲突清单中标注。',
  },
] as const satisfies readonly OperationsMaterial[]

export interface OperationsMaterial {
  id: string
  title: string
  format: string
  filename: string
  description: string
  category?: MaterialCategory
  listed?: boolean
}

export function uploadedMaterialCategory(filename: string): MaterialCategory {
  if (filename === '闲鱼单品复盘归因方法论.md') return 'review'
  return 'supplement'
}
