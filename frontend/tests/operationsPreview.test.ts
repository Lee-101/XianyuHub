import assert from 'node:assert/strict'
import test from 'node:test'
import { buildMindMapPreview, parseReadingPosition, renderOperationsAnswer, renderOperationsMarkdown } from '../src/utils/operationsPreview.ts'

test('资料预览保留表格、生成章节目录并隔离文档标记', () => {
  const source = [
    '# 开始',
    '## **选品**',
    '',
    '| 商品 | 成本 |',
    '| --- | --- |',
    '| 收纳盒 | 20 |',
    '',
    '## 复盘',
    '',
    '<span>原始 HTML</span>',
    '[文档](https://example.com/guide)',
    '![外部图片](https://example.com/image.png)',
  ].join('\n')
  const preview = renderOperationsMarkdown(source)
  assert.deepEqual(preview.sections, [
    { id: 'section-1', title: '选品' },
    { id: 'section-2', title: '复盘' },
  ])
  assert.match(preview.html, /<h2 id="section-1"><strong>选品<\/strong><\/h2>/)
  assert.match(preview.html, /<table>/)
  assert.match(preview.html, /&lt;span&gt;原始 HTML&lt;\/span&gt;/)
  assert.match(preview.html, /href="https:\/\/example\.com\/guide" target="_blank" rel="noopener noreferrer"/)
  assert.doesNotMatch(preview.html, /<img\b/)
})

test('导图预览保留交互并使用隔离策略和系统颜色', () => {
  const source = [
    '<!DOCTYPE html><html><head>',
    '<link rel="stylesheet" href="https://example.com/font.css">',
    '<style>.branch { display: block; }</style>',
    '</head><body><script>document.title = "导图";</script></body></html>',
  ].join('')
  const preview = buildMindMapPreview(source, {
    getPropertyValue: (name) => (name === '--xh-primary' ? '#059669' : '#ffffff'),
  })
  assert.match(preview, /<head><meta http-equiv="Content-Security-Policy" content="default-src 'none'/)
  assert.match(preview, /document\.title = "导图"/)
  assert.match(preview, /--brand: #059669/)
  assert.doesNotMatch(preview, /<link\b/)
})

test('风险提示显示状态卡片并保留资料章节链接', () => {
  const text = [
    '## 停用旧做法',
    '',
    '> **停用**',
    '>',
    '> ### 手机号写在地址备注',
    '>',
    '> [看现行做法](/operations/materials/methodology-current?section=section-11)',
    '',
    '## 上架或启用前核验',
    '',
    '> **先核验**',
    '>',
    '> ### 核对类目',
  ].join('\n')
  const preview = renderOperationsMarkdown(text, true)
  assert.match(preview.html, /blockquote class="conflict-card conflict-card--stop"/)
  assert.match(preview.html, /blockquote class="conflict-card conflict-card--check"/)
  assert.match(preview.html, /href="\/operations\/materials\/methodology-current\?section=section-11">/)
  assert.equal(preview.sections[1]?.id, 'section-2')
  assert.doesNotMatch(renderOperationsMarkdown(text).html, /conflict-card/)
})

test('阅读进度只接受滚动位置、折叠状态和标签索引', () => {
  assert.deepEqual(parseReadingPosition({ top: 392.6, collapsed: [true, false], tab: 1 }), {
    top: 393,
    collapsed: [true, false],
    tab: 1,
  })
  assert.deepEqual(parseReadingPosition({ top: 0, collapsed: ['unexpected'], tab: -1 }), {
    top: 0,
    collapsed: undefined,
    tab: undefined,
  })
  assert.equal(parseReadingPosition({ top: Infinity }), null)
})

test('问答总结渲染列表，并将原始 HTML 保留为文本', () => {
  const html = renderOperationsAnswer('**结论**\n\n1. 看需求\n2. 核成本\n\n<img src=x onerror=alert(1)>')
  assert.match(html, /<strong>结论<\/strong>/)
  assert.match(html, /<ol>/)
  assert.match(html, /&lt;img/)
  assert.doesNotMatch(html, /<img\b/)
})
