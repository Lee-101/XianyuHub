import { downloadBlob, http } from './http'
import type { GrowthPeriod } from './dashboard'

export interface UploadedDocument {
  id: string
  title: string
  filename: string
  source: string
}

export interface UploadedReading extends UploadedDocument {
  reading_text: string
}

export const listOperationsDocuments = () =>
  http.get<UploadedDocument[]>('/operations/documents').then((response) => response.data)

export const listBundledOperationsMaterials = () =>
  http.get<string[]>('/operations/materials').then((response) => response.data)

export function uploadOperationsDocument(file: File, title: string) {
  const form = new FormData()
  form.append('file', file)
  form.append('title', title)
  return http.post<UploadedDocument>('/operations/documents', form).then((response) => response.data)
}

export const readOperationsDocument = (id: string) =>
  http.get<UploadedReading>(`/operations/documents/${id.slice('upload-'.length)}`).then((response) => response.data)

export function downloadOperationsMaterial(id: string, filename: string) {
  const url = id.startsWith('upload-')
    ? `/operations/documents/${id.slice('upload-'.length)}/original`
    : `/operations/materials/${id}`
  return downloadBlob(url, filename)
}

export type CandidateStage = 'candidate' | 'sampled' | 'listed' | 'paused'

export interface CandidateInput {
  title: string
  stage: CandidateStage
  supplier: string
  price_cents: number | null
  cost_cents: number | null
  shipping_cents: number | null
  extras_cents: number | null
  next_step: string
}

export interface Candidate extends CandidateInput {
  id: number
  account_id: number | null
  source_item_id: string | null
  estimated_profit_cents: number | null
  draft_id: number | null
  draft_status: string | null
  listing_id: number | null
  listing_item_id: string | null
  published_item_id: string | null
}

export interface ReviewInput {
  paid_orders: number | null
  refunds: number | null
  settlement_cents: number | null
  expenses_cents: number | null
  findings: string
  next_step: string
}

export interface WeeklyReview extends ReviewInput {
  week: string
  net_cents: number | null
}

const WORKBENCH = '/operations/workbench'

export interface SourcingProfile {
  keywords: string[]
  excluded_keywords: string[]
  min_price_cents: number | null
  max_price_cents: number | null
  target_profit_cents: number | null
}

export interface SourcingRecommendation {
  item_id: string
  title: string
  keyword: string
  task_name: string
  listing_price_cents: number
  want_count: number | null
  browse_count: number | null
  last_seen_at: string
  verdict: 'recommend' | 'conditional'
  max_total_cost_cents: number | null
  candidate_id: number | null
  checks: string[]
  comparison_prices: { min_cents: number; max_cents: number; count: number }
}

export interface SourcingRecommendations {
  configured: boolean
  sample_days: number
  sample_count: number
  matched_count: number
  items: SourcingRecommendation[]
}

export const getSourcingProfile = (accountId: number, signal: AbortSignal) =>
  http.get<SourcingProfile>(`${WORKBENCH}/sourcing-profile/${accountId}`, { signal }).then((response) => response.data)
export const saveSourcingProfile = (accountId: number, profile: SourcingProfile, signal: AbortSignal) =>
  http.put<SourcingProfile>(`${WORKBENCH}/sourcing-profile/${accountId}`, profile, { signal }).then((response) => response.data)
export const getSourcingRecommendations = (accountId: number, signal: AbortSignal) =>
  http.get<SourcingRecommendations>(`${WORKBENCH}/candidate-recommendations/${accountId}`, { signal }).then((response) => response.data)

export interface ProductMetrics {
  inquiries: number
  paid_orders: number
  paid_amount: number | null
}

export interface ProductReviewRow {
  id: number
  account_id: number
  item_id: string
  title: string
  status: string
  current: ProductMetrics
  previous: ProductMetrics
}

interface ProductReviewWindow {
  start: string
  end: string
  totals: ProductMetrics
}

export interface ProductReviewReport {
  current: ProductReviewWindow
  previous: ProductReviewWindow
  clipped: boolean
  diagnosis: {
    code: string
    title: string
    level: 'observed' | 'hypothesis' | 'insufficient'
    evidence: string[]
    action: string
    verify: string
    destination: 'catalog' | 'orders' | 'messages'
    synced_at: string | null
    stats_at: string | null
    browse: number | null
    want: number | null
    peer_inquiries: { eligible: number; dropped: number } | null
    payment_breakdown: { total: number; volume: number; average_order: number } | null
    payment_data_gap: string | null
  } | null
  products: ProductReviewRow[]
}

export const createCandidateDraft = (id: number, accountId: number) =>
  http.post<{ draft_id: number }>(`${WORKBENCH}/candidates/${id}/draft`, { account_id: accountId }).then((response) => response.data)

export const linkCandidateListing = (id: number, listingId: number) =>
  http.put<Candidate>(`${WORKBENCH}/candidates/${id}/listing`, { listing_id: listingId }).then((response) => response.data)

export const getProductReview = (params: { period: GrowthPeriod; account_id?: number; product_id?: number; week?: string }, signal: AbortSignal) =>
  http.get<ProductReviewReport>(`${WORKBENCH}/product-review`, { params, signal, silent: true }).then((response) => response.data)

type WeeklyMetrics = ProductMetrics & { order_average: number | null }
type WeeklyWindow = Omit<ProductReviewWindow, 'totals'> & { totals: WeeklyMetrics }

export interface WeeklyReport {
  has_accounts: boolean
  completed: boolean
  current: WeeklyWindow
  previous: WeeklyWindow
  points: { label: string; current: WeeklyMetrics | null; previous: WeeklyMetrics | null }[]
  unmatched: Record<'current' | 'previous', Pick<ProductMetrics, 'paid_orders' | 'inquiries'>>
  products: (ProductReviewRow & { delta: ProductMetrics })[]
  findings: { title: string; evidence: string; action: string; product_id: number | null }[]
}

export const getWeeklyReport = (params: { week?: string; account_id?: number }, signal: AbortSignal) =>
  http.get<WeeklyReport>(`${WORKBENCH}/weekly-report`, { params, signal, silent: true }).then((response) => response.data)

export const listCandidates = (accountId?: number, signal?: AbortSignal) =>
  http.get<Candidate[]>(`${WORKBENCH}/candidates`, { params: { account_id: accountId }, signal }).then((response) => response.data)
export const listWeeklyReviews = () =>
  http.get<WeeklyReview[]>(`${WORKBENCH}/reviews`).then((response) => response.data)
export const createCandidate = (body: CandidateInput & { account_id?: number | null }) =>
  http.post<Candidate>(`${WORKBENCH}/candidates`, body).then((response) => response.data)
export const addRecommendedCandidate = (accountId: number, itemId: string, signal: AbortSignal) =>
  http.post<Candidate>(`${WORKBENCH}/candidates/from-recommendation`, { account_id: accountId, source_item_id: itemId }, { signal })
    .then((response) => response.data)
export const updateCandidate = (id: number, body: CandidateInput) =>
  http.put<Candidate>(`${WORKBENCH}/candidates/${id}`, body).then((response) => response.data)
export const saveWeeklyReview = (week: string, body: ReviewInput) =>
  http.put<WeeklyReview>(`${WORKBENCH}/reviews/${week}`, body).then((response) => response.data)

export interface KnowledgeCitation {
  material_id: string
  title: string
  section: string
  anchor: string | null
  excerpt: string
}

export interface KnowledgeAnswer {
  mode: 'answer' | 'clarify' | 'retrieval' | 'not_found'
  answer: string
  citations: KnowledgeCitation[]
}

export interface KnowledgeProgress {
  stage: 'retrieving' | 'generating' | 'refining'
  matches: number | null
}

export async function askOperationsKnowledge(
  question: string,
  history: { question: string; answer: string }[],
  onProgress: (progress: KnowledgeProgress) => void,
): Promise<KnowledgeAnswer> {
  let cursor = 0
  let answer: KnowledgeAnswer | undefined
  function consume(text: string) {
    for (let end = text.indexOf('\n\n', cursor); end >= 0; end = text.indexOf('\n\n', cursor)) {
      const frame = text.slice(cursor, end)
      cursor = end + 2
      if (!frame.startsWith('data: ')) continue
      const event: KnowledgeProgress | KnowledgeAnswer = JSON.parse(frame.slice(6))
      if ('stage' in event) onProgress(event)
      else answer = event
    }
  }
  const { data } = await http.post<string>('/operations/knowledge/ask', { question, history }, {
    headers: { Accept: 'text/event-stream' },
    adapter: 'xhr',
    responseType: 'text',
    onDownloadProgress: ({ event }) => {
      const xhr = event?.target
      if (xhr instanceof XMLHttpRequest && xhr.status === 200) consume(xhr.responseText)
    },
  })
  consume(data)
  if (answer) return answer
  // 服务端滚动更新期间，旧版本仍可返回完整的 JSON 答复。
  if (data.trimStart().startsWith('{')) {
    const legacy = JSON.parse(data) as KnowledgeAnswer
    if (legacy && typeof legacy.answer === 'string' && Array.isArray(legacy.citations)) return legacy
  }
  throw new Error('答复中断，请重试')
}
