export type AnalyticsTimeframe = 'this_month' | 'last_7_days' | 'last_90_days' | 'this_year'
export type AnalyticsMetric = 'revenue' | 'orders'

export type AnalyticsPoint = {
  label: string
  revenue: number
  orders: number
}

export const timeframeOptions: Array<{ value: AnalyticsTimeframe; label: string }> = [
  { value: 'this_month', label: 'This month' },
  { value: 'last_7_days', label: 'Last 7 days' },
  { value: 'last_90_days', label: 'Last 90 days' },
  { value: 'this_year', label: 'This year' },
]

export const timeframeDescriptions: Record<AnalyticsTimeframe, string> = {
  this_month: '01 Dec - 31 Dec 2026',
  last_7_days: '25 Dec - 31 Dec 2026',
  last_90_days: '03 Oct - 31 Dec 2026',
  this_year: '01 Jan - 31 Dec 2026',
}

export const analyticsChartData: Record<AnalyticsTimeframe, AnalyticsPoint[]> = {
  this_month: [
    { label: 'Dec 1', revenue: 0, orders: 0 },
    { label: 'Dec 4', revenue: 0, orders: 0 },
    { label: 'Dec 7', revenue: 0, orders: 0 },
    { label: 'Dec 10', revenue: 0, orders: 0 },
    { label: 'Dec 13', revenue: 0, orders: 0 },
    { label: 'Dec 16', revenue: 0, orders: 0 },
    { label: 'Dec 19', revenue: 0, orders: 0 },
    { label: 'Dec 22', revenue: 0, orders: 0 },
    { label: 'Dec 25', revenue: 0, orders: 0 },
    { label: 'Dec 28', revenue: 0, orders: 0 },
    { label: 'Dec 30', revenue: 0, orders: 0 },
    { label: 'Dec 31', revenue: 0, orders: 0 },
  ],
  last_7_days: [
    { label: 'Dec 25', revenue: 0, orders: 0 },
    { label: 'Dec 26', revenue: 0, orders: 0 },
    { label: 'Dec 27', revenue: 0, orders: 0 },
    { label: 'Dec 28', revenue: 0, orders: 0 },
    { label: 'Dec 29', revenue: 0, orders: 0 },
    { label: 'Dec 30', revenue: 0, orders: 0 },
    { label: 'Dec 31', revenue: 0, orders: 0 },
  ],
  last_90_days: [
    { label: 'Oct 3', revenue: 0, orders: 0 },
    { label: 'Oct 15', revenue: 0, orders: 0 },
    { label: 'Oct 27', revenue: 0, orders: 0 },
    { label: 'Nov 8', revenue: 0, orders: 0 },
    { label: 'Nov 20', revenue: 0, orders: 0 },
    { label: 'Dec 2', revenue: 0, orders: 0 },
    { label: 'Dec 14', revenue: 0, orders: 0 },
    { label: 'Dec 31', revenue: 0, orders: 0 },
  ],
  this_year: [
    { label: 'Jan', revenue: 0, orders: 0 },
    { label: 'Feb', revenue: 0, orders: 0 },
    { label: 'Mar', revenue: 0, orders: 0 },
    { label: 'Apr', revenue: 0, orders: 0 },
    { label: 'May', revenue: 0, orders: 0 },
    { label: 'Jun', revenue: 0, orders: 0 },
    { label: 'Jul', revenue: 0, orders: 0 },
    { label: 'Aug', revenue: 0, orders: 0 },
    { label: 'Sep', revenue: 0, orders: 0 },
    { label: 'Oct', revenue: 0, orders: 0 },
    { label: 'Nov', revenue: 0, orders: 0 },
    { label: 'Dec', revenue: 0, orders: 0 },
  ],
}

export const kpiMetrics = [
  {
    label: 'Total Revenue',
    value: 'KSh 0',
    change: '0%',
    direction: 'up' as const,
    tone: 'orange' as const,
    icon: 'revenue' as const,
    sparkline: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  },
  {
    label: 'Total Orders',
    value: '0',
    change: '0%',
    direction: 'up' as const,
    tone: 'blue' as const,
    icon: 'orders' as const,
    sparkline: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  },
  {
    label: 'New Customers',
    value: '0',
    change: '0%',
    direction: 'up' as const,
    tone: 'orange' as const,
    icon: 'customers' as const,
    sparkline: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  },
  {
    label: 'Conversion Rate',
    value: '0%',
    change: '0%',
    direction: 'down' as const,
    tone: 'blue' as const,
    icon: 'conversion' as const,
    sparkline: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  },
]

export const salesCategories = [
  { name: 'Raw Fish Butchery', percentage: 0, revenue: 'KSh 0', color: '#f97316' },
  { name: 'Cooked Fish and Craft Kitchen', percentage: 0, revenue: 'KSh 0', color: '#1d4ed8' },
  { name: 'Combos and Snacks', percentage: 0, revenue: 'KSh 0', color: '#1e293b' },
  { name: 'Others', percentage: 0, revenue: 'KSh 0', color: '#fdba74' },
]

export const topSellingProducts = [
  { name: 'No products sold yet', orders: '0', revenue: 'KSh 0', growth: '0%', tone: 'orange' },
  { name: '', orders: '0', revenue: 'KSh 0', growth: '0%', tone: 'blue' },
  { name: '', orders: '0', revenue: 'KSh 0', growth: '0%', tone: 'green' },
  { name: '', orders: '0', revenue: 'KSh 0', growth: '0%', tone: 'orange' },
  { name: '', orders: '0', revenue: 'KSh 0', growth: '0%', tone: 'blue' },
]

export const recentOrders = [
  { name: 'No orders yet', initials: '—', id: '—', amount: 'KSh 0', status: 'Completed' as const },
  { name: '', initials: '', id: '', amount: 'KSh 0', status: 'Processing' as const },
  { name: '', initials: '', id: '', amount: 'KSh 0', status: 'Completed' as const },
  { name: '', initials: '', id: '', amount: 'KSh 0', status: 'Pending' as const },
]

export const customerLocations = [
  { name: 'Kenya', customers: '0', x: 56, y: 55, tone: 'orange' as const },
]
