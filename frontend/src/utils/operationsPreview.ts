import MarkdownIt from 'markdown-it'

const markdown = new MarkdownIt({ html: false, linkify: true }).disable('image')

export function isOperationsMaterialLink(href: string) {
  return /^\/operations\/materials\/[a-z\d-]+(?:\?section=section-\d+)?$/.test(href)
}

markdown.renderer.rules.link_open = (tokens, index, options, _env, renderer) => {
  const link = tokens[index]!
  const href = link.attrGet('href')
  if (typeof href !== 'string' || !isOperationsMaterialLink(href)) {
    link.attrSet('target', '_blank')
    link.attrSet('rel', 'noopener noreferrer')
  }
  return renderer.renderToken(tokens, index, options)
}

export const renderOperationsAnswer = (content: string) => markdown.render(content)

const conflictStyles = new Map([
  ['停用', 'stop'],
  ['先核验', 'check'],
  ['待验证', 'observe'],
])

export function renderOperationsMarkdown(content: string, showConflictCards = false) {
  const env = {}
  const tokens = markdown.parse(content, env)
  const sections: { id: string; title: string }[] = []
  tokens.forEach((token, index) => {
    if (showConflictCards && token.type === 'blockquote_open') {
      const label = /^\*\*(.+)\*\*$/.exec(tokens[index + 2]?.content ?? '')?.[1] ?? ''
      const style = conflictStyles.get(label)
      if (style) token.attrJoin('class', `conflict-card conflict-card--${style}`)
    }
    if (token.type !== 'heading_open' || token.tag !== 'h2') return
    const title = tokens[index + 1]?.children?.map((child) => child.content).join('').trim()
    if (!title) return
    const id = `section-${sections.length + 1}`
    token.attrSet('id', id)
    sections.push({ id, title })
  })
  return { html: markdown.renderer.render(tokens, markdown.options, env), sections }
}

const MAP_CONTENT_POLICY =
  `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">`

export const MAP_POSITION_EVENT = 'operations-material-position'

export interface ReadingPosition {
  top: number
  collapsed?: boolean[]
  tab?: number
}

export function parseReadingPosition(value: unknown): ReadingPosition | null {
  if (!value || typeof value !== 'object' || !('top' in value)) return null
  const { top, collapsed, tab } = value as Partial<ReadingPosition>
  if (typeof top !== 'number' || !Number.isFinite(top) || top < 0) return null
  return {
    top: Math.round(top),
    collapsed: Array.isArray(collapsed) && collapsed.length <= 250 && collapsed.every((item) => typeof item === 'boolean')
      ? collapsed
      : undefined,
    tab: typeof tab === 'number' && Number.isInteger(tab) && tab >= 0 && tab < 20 ? tab : undefined,
  }
}

export function buildMindMapPreview(
  source: string,
  theme: Pick<CSSStyleDeclaration, 'getPropertyValue'>,
  position: ReadingPosition | null = null,
) {
  const head = /<head\b[^>]*>/i
  if (!head.test(source) || !/<\/head>/i.test(source)) throw new Error('导图文件缺少文档头')

  const color = (name: string) => theme.getPropertyValue(`--xh-${name}`).trim()
  const previewStyles = `<style>
    :root {
      --bg: ${color('bg')}; --card: ${color('card')}; --ink: ${color('text')};
      --sub: ${color('muted')}; --line: ${color('border')}; --brand: ${color('primary')};
      --soft: ${color('primary-soft')}; --radius: ${color('radius-md')};
    }
    body > header { background: var(--card); color: var(--ink); border-bottom: 1px solid var(--line); padding: 20px 24px; }
    body > header .meta span { background: var(--soft); border-color: var(--line); color: var(--brand); }
    nav { box-shadow: none; }
    .tabs button.active, .root, .tag { background: var(--soft); color: var(--brand); }
    .branch > header { background: var(--bg); }
    section.card, .root, .branch { border-radius: var(--radius); }
    section.card { box-shadow: none; }
    @media (max-width: 640px) {
      body > header, .tabs, main { padding-left: 12px; padding-right: 12px; }
      section.card { padding: 12px; }
      ul.nodes, .branch { overflow-wrap: anywhere; }
    }
  </style>`

  const positionScript = `<script>
    (() => {
      const saved = ${JSON.stringify(parseReadingPosition(position))};
      const branches = Array.from(document.querySelectorAll('.branch'));
      const tabs = Array.from(document.querySelectorAll('.tabs button'));
      if (saved?.collapsed) {
        branches.forEach((branch, index) => {
          if (typeof saved.collapsed[index] === 'boolean') branch.classList.toggle('collapsed', saved.collapsed[index]);
        });
      }
      if (tabs[saved?.tab]) tabs.forEach((tab, index) => tab.classList.toggle('active', index === saved.tab));
      let pending = false;
      function reportPosition() {
        if (pending) return;
        pending = true;
        requestAnimationFrame(() => {
          pending = false;
          parent.postMessage({
            type: '${MAP_POSITION_EVENT}',
            position: {
              top: Math.max(0, window.scrollY),
              collapsed: branches.map((branch) => branch.classList.contains('collapsed')),
              tab: tabs.findIndex((tab) => tab.classList.contains('active'))
            }
          }, '*');
        });
      }
      requestAnimationFrame(() => {
        if (saved) window.scrollTo(0, saved.top);
        window.addEventListener('scroll', reportPosition, { passive: true });
        document.addEventListener('click', reportPosition);
      });
    })();
  </script>`

  // Only the document's internal styles and the inline mind-map interactions are needed for the preview.
  return source
    .replace(/<link\b[^>]*>/gi, '')
    .replace(head, (openTag) => openTag + MAP_CONTENT_POLICY)
    .replace(/<\/head>/i, (closeTag) => previewStyles + closeTag)
    .replace(/<\/body>/i, (closeTag) => positionScript + closeTag)
}
