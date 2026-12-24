export const allocation = [
  { name: 'Investments', value: 9350000, color: '#c6ac7a' },
  { name: 'Cash & savings', value: 5800000, color: '#799582' },
  { name: 'Real estate', value: 14800000, color: '#9eab8e' },
  { name: 'Other assets', value: 1250000, color: '#a88869' },
]

export const obligations = [
  { name: 'Home loan EMI', category: 'Mortgage', amount: 45000, days: 3, icon: 'home' },
  { name: 'Credit card', category: 'Credit card', amount: 18500, days: 7, icon: 'card' },
  { name: 'Vehicle loan', category: 'Loan', amount: 12800, days: 12, icon: 'car' },
] as const

export const activity = [
  { title: 'Bank statement added', detail: 'Document vault', time: 'Today', icon: 'file' },
  { title: 'Trusted contact reviewed', detail: 'Trusted contacts', time: 'Yesterday', icon: 'contact' },
  { title: 'Investment account updated', detail: 'Financial passport', time: '3 days ago', icon: 'chart' },
]

export const money = (value: number) => new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', maximumFractionDigits: 0,
}).format(value)

export function dueDate(days: number) {
  const date = new Date()
  date.setDate(date.getDate() + days)
  return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}
