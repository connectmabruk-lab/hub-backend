import { useEffect, useState, type FormEvent } from 'react'
import { ArrowRight, FilePlus2, X } from 'lucide-react'
import CustomersByLocationCard from './CustomersByLocationCard'
import KpiCard from './KpiCard'
import RecentOrdersCard from './RecentOrdersCard'
import RevenueOverviewCard from './RevenueOverviewCard'
import SalesByCategoryDonut from './SalesByCategoryDonut'
import TopSellingProductsCard from './TopSellingProductsCard'
import {
  kpiMetrics,
  timeframeOptions,
  type AnalyticsMetric,
  type AnalyticsTimeframe,
} from './mockAnalyticsData'
import './AnalyticsDashboardPage.css'
import { apiUrl } from '../../lib/api'

export default function AnalyticsDashboardPage() {
  const [timeframe, setTimeframe] = useState<AnalyticsTimeframe>('this_month')
  const [metric, setMetric] = useState<AnalyticsMetric>('revenue')
  const [createReportOpen, setCreateReportOpen] = useState(false)
  const [reportName, setReportName] = useState('')
  const [notice, setNotice] = useState('')
  const [overview, setOverview] = useState<any>(null)
  const [visitorCount, setVisitorCount] = useState(0)
  const [customerActivity, setCustomerActivity] = useState<any[]>([])
  const [customerActivityLoading, setCustomerActivityLoading] = useState(true)
  const [customerActivityError, setCustomerActivityError] = useState('')
  const [customerSearch, setCustomerSearch] = useState('')
  const [customerPage, setCustomerPage] = useState(1)
  const [customerPages, setCustomerPages] = useState(1)

  useEffect(() => {
    const token = localStorage.getItem('pazuri-admin-token') || ''
    void fetch(apiUrl('admin/analytics/report'), {
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    })
      .then((response) => response.ok ? response.json() : null)
      .then((payload) => {
        if (payload?.overview) setOverview(payload.overview)
        if (payload?.visitor_analytics) setVisitorCount(payload.visitor_analytics.unique_visitors || 0)
      })
      .catch(() => setOverview(null))
  }, [])

  useEffect(() => {
    const token = localStorage.getItem('pazuri-admin-token') || ''
    setCustomerActivityLoading(true)
    setCustomerActivityError('')
    const params = new URLSearchParams({ page: String(customerPage), per_page: '20', search: customerSearch })
    void fetch(apiUrl(`admin/analytics/customer-activity?${params.toString()}`), {
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    })
      .then(async (response) => {
        const payload = await response.json().catch(() => ({}))
        if (!response.ok) throw new Error(payload.error || 'Unable to load customer activity.')
        setCustomerActivity(Array.isArray(payload.customers) ? payload.customers : [])
        setCustomerPages(Number(payload.pages || 1))
      })
      .catch((error) => {
        setCustomerActivity([])
        setCustomerActivityError(error instanceof Error ? error.message : 'Unable to load customer activity.')
      })
      .finally(() => setCustomerActivityLoading(false))
  }, [customerPage, customerSearch])

  const showNotice = (message: string) => {
    setNotice(message)
    window.setTimeout(() => setNotice(''), 3200)
  }

  const handleCreateReport = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!reportName.trim()) return
    showNotice(`"${reportName.trim()}" report created from mock data.`)
    setReportName('')
    setCreateReportOpen(false)
  }

  return (
    <div className="analytics-dashboard-content">
          <div className="analytics-page-heading">
            <div>
              <span className="analytics-eyebrow">OVERVIEW</span>
              <h1>Analytics Dashboard</h1>
              <p>Track your business performance and growth in real time.</p>
            </div>
            <button type="button" className="analytics-create-button" onClick={() => setCreateReportOpen(true)}>
              <FilePlus2 size={17} aria-hidden="true" />
              Create Report
            </button>
          </div>

          <section className="analytics-kpi-grid" aria-label="Key performance indicators">
            {[
              { ...kpiMetrics[0], value: `KSh ${Number(overview?.total_revenue || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` },
              { ...kpiMetrics[1], value: Number(overview?.total_orders || 0).toLocaleString() },
              { ...kpiMetrics[2], value: Number(overview?.total_customers || 0).toLocaleString() },
              { ...kpiMetrics[3], value: '0%' },
            ].map((metricItem) => (
              <KpiCard key={metricItem.label} {...metricItem} onAction={showNotice} />
            ))}
          </section>

          <div className="analytics-main-grid">
            <RevenueOverviewCard
              metric={metric}
              timeframe={timeframe}
              onMetricChange={setMetric}
              onTimeframeChange={setTimeframe}
              realChart={overview ? overview.sales_chart || [] : undefined}
            />
            <SalesByCategoryDonut
              timeframe={timeframe}
              onTimeframeChange={setTimeframe}
              categorySales={overview ? overview.category_sales || [] : undefined}
            />
          </div>

          <div className="analytics-operational-grid">
            <TopSellingProductsCard
              onViewAll={() => showNotice('Showing verified top-selling products.')}
              products={overview ? overview.top_selling_products || [] : undefined}
            />
            <RecentOrdersCard
              onViewAll={() => showNotice('Showing verified recent orders.')}
              orders={overview ? overview.recent_orders || [] : undefined}
            />
            <CustomersByLocationCard timeframe={timeframe} onTimeframeChange={setTimeframe} visitorCount={visitorCount} />
          </div>

          <section className="analytics-panel analytics-customer-activity" aria-labelledby="customer-activity-title">
            <div className="analytics-panel-heading">
              <div className="analytics-panel-title-group">
                <div>
                  <h2 id="customer-activity-title">CUSTOMER ACTIVITY &amp; REGISTRATION ANALYTICS</h2>
                  <p>Verified customer registrations and account activity.</p>
                </div>
              </div>
              <input
                className="analytics-customer-search"
                type="search"
                value={customerSearch}
                placeholder="Search customers"
                onChange={(event) => {
                  setCustomerPage(1)
                  setCustomerSearch(event.target.value)
                }}
              />
            </div>
            {customerActivityLoading ? (
              <p className="analytics-table-note" role="status">Loading customer activity…</p>
            ) : customerActivityError ? (
              <p className="analytics-table-note" role="alert">{customerActivityError}</p>
            ) : (
              <>
                <div className="analytics-table-scroll">
                  <table className="analytics-data-table analytics-customer-table">
                    <thead>
                      <tr>
                        <th>Customer Name</th>
                        <th>Phone Number</th>
                        <th>Email Address</th>
                        <th>Registration Date</th>
                        <th>First-Time Signup</th>
                        <th>Prepaid Account</th>
                        <th>Loyalty Account</th>
                        <th>Total Login Count</th>
                        <th>Last Login</th>
                        <th>Total Checkout Visits</th>
                        <th>Total Orders</th>
                        <th>Last Activity</th>
                        <th>Account Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {customerActivity.length === 0 ? (
                        <tr><td colSpan={13}>No customer activity found.</td></tr>
                      ) : customerActivity.map((customer) => (
                        <tr key={customer.customer_id}>
                          <td>{customer.customer_name}</td>
                          <td>{customer.phone}</td>
                          <td>{customer.email || '—'}</td>
                          <td>{customer.registration_date ? new Date(customer.registration_date).toLocaleString() : '—'}</td>
                          <td>{customer.first_time_signup ? 'YES' : 'NO'}</td>
                          <td>{customer.prepaid_account ? 'YES' : 'NO'}</td>
                          <td>{customer.loyalty_account ? 'YES' : 'NO'}</td>
                          <td>{customer.total_login_count}</td>
                          <td>{customer.last_login ? new Date(customer.last_login).toLocaleString() : '—'}</td>
                          <td>{customer.total_checkout_visits}</td>
                          <td>{customer.total_orders}</td>
                          <td>{customer.last_activity ? new Date(customer.last_activity).toLocaleString() : '—'}</td>
                          <td>{customer.account_status}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="analytics-customer-pagination">
                  <button type="button" disabled={customerPage <= 1} onClick={() => setCustomerPage((page) => Math.max(1, page - 1))}>Previous</button>
                  <span>Page {customerPage} of {customerPages}</span>
                  <button type="button" disabled={customerPage >= customerPages} onClick={() => setCustomerPage((page) => Math.min(customerPages, page + 1))}>Next</button>
                </div>
              </>
            )}
          </section>
          <footer className="analytics-page-footer">
            <span>Verified database analytics</span>
            <button type="button" onClick={() => showNotice(`Date range: ${timeframeOptions.find((option) => option.value === timeframe)?.label ?? 'This month'}`)}>
              View report details <ArrowRight size={13} aria-hidden="true" />
            </button>
          </footer>

      {createReportOpen && (
        <div className="analytics-modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setCreateReportOpen(false)
        }}>
          <section className="analytics-report-modal" role="dialog" aria-modal="true" aria-labelledby="analytics-report-title">
            <div className="analytics-modal-heading">
              <div>
                <span className="analytics-modal-icon"><FilePlus2 size={19} /></span>
                <h2 id="analytics-report-title">Create a report</h2>
              </div>
              <button type="button" aria-label="Close create report dialog" onClick={() => setCreateReportOpen(false)}><X size={19} /></button>
            </div>
            <p>Create a report from this dashboard’s sample analytics data.</p>
            <form onSubmit={handleCreateReport}>
              <label htmlFor="analytics-report-name">Report name</label>
              <input
                id="analytics-report-name"
                autoFocus
                value={reportName}
                onChange={(event) => setReportName(event.target.value)}
                placeholder="e.g. December sales summary"
                required
              />
              <label htmlFor="analytics-report-period">Date range</label>
              <select id="analytics-report-period" value={timeframe} onChange={(event) => setTimeframe(event.target.value as AnalyticsTimeframe)}>
                {timeframeOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
              <div className="analytics-modal-actions">
                <button type="button" className="analytics-modal-cancel" onClick={() => setCreateReportOpen(false)}>Cancel</button>
                <button type="submit" className="analytics-create-button">Create Report</button>
              </div>
            </form>
          </section>
        </div>
      )}

      {notice && <div className="analytics-toast" role="status">{notice}</div>}
    </div>
  )
}
