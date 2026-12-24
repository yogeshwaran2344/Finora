export const categories = {
  bank_account: 'Bank account', fixed_deposit: 'Fixed deposit', investment: 'Investment',
  other_asset: 'Other asset', personal_loan: 'Personal loan', home_loan: 'Home loan',
  vehicle_loan: 'Vehicle loan', credit: 'Credit obligation', health_insurance: 'Health insurance',
  life_insurance: 'Life insurance', other_insurance: 'Other insurance',
  mutual_fund: 'Mutual fund', other_investment: 'Other investment', recurring: 'Recurring payment',
} as const
export type Category = keyof typeof categories
export const documentCategories = {
  other: 'Auto-detect / other', bank: 'Bank statement', loan: 'Loan agreement',
  health_insurance: 'Health insurance', life_insurance: 'Life insurance', insurance: 'Other insurance',
  fixed_deposit: 'Fixed deposit', mutual_fund: 'Mutual fund', investment: 'Investment statement', recurring: 'Recurring payment',
} as const
export type RecordData = {
  id: string; document_id: string | null; document_version_id: string | null; category: Category; name: string; amount: string | null
  payment_amount: string | null; currency: string; due_date: string | null; active: boolean
  reference_last_four: string; notes: string; source: string; updated_at: string
}
export type ExtractedField = { key: string; value: string | null; page: number | null; confidence: number | null; text_match?: boolean | null }
export type Extraction = { category: keyof typeof documentCategories; fields: ExtractedField[] }
export type Doc = { id: string; filename: string; category: keyof typeof documentCategories; status: string; created_at: string;
  extraction: Extraction | { original: Extraction; reviewed: Extraction } | null }
export type Summary = {
  monitor_upcoming: { id: string; name: string; due_date: string; payment_amount: string | null; currency: string }[]
  insurance_count: number; active_liability_count: number
  currencies: Record<string, { assets: number | null; liabilities: number | null; net: number | null; assets_complete: boolean; liabilities_complete: boolean; insurance: number; active_liabilities: number; allocation: Record<string, number> }>
  upcoming: RecordData[]; documents: Doc[]
}
export const formatMoney = (value: number | string | null, currency = 'INR') => value == null ? '—' :
  new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', {
    style: 'currency', currency, maximumFractionDigits: 2,
    ...(currency === 'INR' ? { minimumFractionDigits: Number.isInteger(Number(value)) ? 0 : 2 } : {}),
  }).format(Number(value))
export const niceDate = (date: string) => new Date(date.length === 10 ? date + 'T12:00:00' : date).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
export const human = (s: string) => s.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase())
export const statusLabel = (s: string) => ({ needs_review: 'Needs review', user_reviewed: 'User reviewed',
  awaiting_extraction: 'Awaiting extraction', processing_failed: 'Processing failed', queued: 'Queued', processing: 'Processing' }[s] || human(s))
