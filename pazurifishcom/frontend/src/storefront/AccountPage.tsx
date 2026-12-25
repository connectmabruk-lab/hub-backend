import React, { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  ChevronRight,
  Gift,
  LogOut,
  Shield,
  UserRound,
  Wallet,
  WalletCards,
} from 'lucide-react'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand.jsx'
import { formatKenyanPhone } from '../lib/phone'
import {
  customerApi,
  walletApi,
  formatKsh,
  type LoyaltyAccount,
  type WalletAccount,
  type WalletTransaction,
  type RechargeRequest,
  type Order,
} from './shared'
import WalletRechargeSheet from './WalletRechargeSheet'
import TurnstileWidget from '../components/TurnstileWidget'
import './AccountPage.css'

export default function AccountPage() {
  const navigate = useNavigate()
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('pazuri-loyalty-token'))
  const [customer, setCustomer] = useState<any>(null)
  const [loyaltyAccount, setLoyaltyAccount] = useState<LoyaltyAccount | null>(null)
  const [wallet, setWallet] = useState<WalletAccount | null>(null)
  const [pendingRecharge, setPendingRecharge] = useState(0)
  const [transactions, setTransactions] = useState<WalletTransaction[]>([])
  const [recharges, setRecharges] = useState<RechargeRequest[]>([])
  const [orders, setOrders] = useState<Order[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [rechargeOpen, setRechargeOpen] = useState(false)
  const [showPinModal, setShowPinModal] = useState(false)
  const [pinMode, setPinMode] = useState<'login' | 'change' | 'forgot'>('login')
  const [forgotStep, setForgotStep] = useState<'email-request' | 'email-confirm' | 'reset-request' | 'reset-confirm'>('email-request')
  const [turnstileToken, setTurnstileToken] = useState('')
  const [flowNotice, setFlowNotice] = useState('')
  const [pinForm, setPinForm] = useState({ phone: '', pin: '', confirmPin: '', newPin: '' })

  const loadAccount = useCallback(async (activeToken: string) => {
    setLoading(true)
    setError('')
    const [meResult, walletResult, ordersResult, rechargeResult] = await Promise.allSettled([
      customerApi.me(activeToken),
      walletApi.getSummary(activeToken),
      customerApi.orders(activeToken),
      walletApi.getRechargeHistory(activeToken, 1, 20),
    ])
    if (meResult.status === 'fulfilled') {
      setCustomer(meResult.value.customer)
      setLoyaltyAccount(meResult.value.loyalty)
    }
    if (walletResult.status === 'fulfilled') {
      setWallet(walletResult.value.wallet)
      setTransactions(walletResult.value.transactions || [])
      setPendingRecharge(Number(walletResult.value.pending_recharge ?? walletResult.value.totals?.pending_recharge ?? 0))
    }
    if (ordersResult.status === 'fulfilled') {
      setOrders((ordersResult.value.orders || []).slice(0, 3))
    }
    if (rechargeResult.status === 'fulfilled') {
      setRecharges(rechargeResult.value.recharges || [])
    }
    if (meResult.status === 'rejected' && meResult.reason instanceof Error) setError(meResult.reason.message)
    if (walletResult.status === 'rejected' && walletResult.reason instanceof Error) setError(walletResult.reason.message)
    setLoading(false)
  }, [])

  useEffect(() => {
    if (token) void loadAccount(token)
  }, [loadAccount, token])

  const handleLogin = async (event: React.FormEvent) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      const result = await customerApi.login(pinForm.phone, pinForm.pin)
      localStorage.setItem('pazuri-loyalty-token', result.token)
      setToken(result.token)
      setCustomer(result.customer)
      setLoyaltyAccount(result.loyalty)
      setShowPinModal(false)
      setPinForm({ phone: '', pin: '', confirmPin: '', newPin: '' })
    } catch (loginError) {
      setError(loginError instanceof Error ? loginError.message : 'Login failed.')
    } finally {
      setLoading(false)
    }
  }

  const handleLogout = () => {
    if (token) void customerApi.logout(token).catch(() => undefined)
    localStorage.removeItem('pazuri-loyalty-token')
    setToken(null)
    setCustomer(null)
    setLoyaltyAccount(null)
    setWallet(null)
    setPendingRecharge(0)
    setTransactions([])
    setOrders([])
  }

  const formatPhone = (phone: string) => formatKenyanPhone(phone || '')
  const initials = customer?.full_name
    ? customer.full_name.split(' ').map((part: string) => part[0]).join('').toUpperCase().slice(0, 2)
    : 'IM'
  const accountPhone = customer?.phone || ''

  const handleChangePin = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!token) return
    setLoading(true)
    setError('')
    try {
      await customerApi.changePin(token, pinForm.phone || accountPhone, pinForm.pin, pinForm.newPin)
      setShowPinModal(false)
      setPinForm({ phone: '', pin: '', confirmPin: '', newPin: '' })
    } catch (changeError) {
      setError(changeError instanceof Error ? changeError.message : 'Unable to change PIN.')
    } finally {
      setLoading(false)
    }
  }

  const handleEmailVerificationRequest = async (event: React.FormEvent) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    setFlowNotice('')
    try {
      await customerApi.requestEmailVerification(pinForm.phone || accountPhone, turnstileToken)
      setTurnstileToken('')
      setForgotStep('email-confirm')
      setFlowNotice('If this mobile number has an account email, a verification code was sent to that registered address.')
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to request email verification.')
    } finally {
      setLoading(false)
    }
  }

  const handleEmailVerificationConfirm = async (event: React.FormEvent) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    setFlowNotice('')
    try {
      await customerApi.confirmEmailVerification(pinForm.phone || accountPhone, pinForm.pin, turnstileToken)
      setPinForm((current) => ({ ...current, pin: '' }))
      setTurnstileToken('')
      setForgotStep('reset-request')
      setFlowNotice('Email verified. Request your PIN recovery code to continue.')
    } catch (confirmError) {
      setError(confirmError instanceof Error ? confirmError.message : 'Unable to verify the registered email.')
    } finally {
      setLoading(false)
    }
  }

  const handleForgotRequest = async (event: React.FormEvent) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    setFlowNotice('')
    try {
      await customerApi.requestPinReset(pinForm.phone || accountPhone, turnstileToken)
      setTurnstileToken('')
      setForgotStep('reset-confirm')
      setFlowNotice('If your account is eligible, a recovery code was sent to the registered email address.')
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to request PIN reset.')
    } finally {
      setLoading(false)
    }
  }

  const handleForgotConfirm = async (event: React.FormEvent) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      await customerApi.confirmPinReset(pinForm.phone || accountPhone, pinForm.pin, pinForm.newPin, turnstileToken)
      setShowPinModal(false)
      setForgotStep('email-request')
      setFlowNotice('')
      setTurnstileToken('')
      setPinForm({ phone: '', pin: '', confirmPin: '', newPin: '' })
    } catch (confirmError) {
      setError(confirmError instanceof Error ? confirmError.message : 'Unable to confirm PIN reset.')
    } finally {
      setLoading(false)
    }
  }

  const initiateRecharge = async (amount: number) => {
    if (!token) throw new Error('Sign in to recharge your wallet.')
    const result = await walletApi.initiateMpesaRecharge(token, { phone: accountPhone, amount })
    const paymentStatus: 'pending' | 'processing' = result.payment.status === 'processing' ? 'processing' : 'pending'
    return {
      rechargeId: result.recharge.id,
      paymentStatus,
    }
  }

  const pollRecharge = async (rechargeId: number): Promise<'pending' | 'processing' | 'verified_and_credited' | 'failed' | 'cancelled'> => {
    if (!token) throw new Error('Your account session expired.')
    const result = await walletApi.getRechargeStatus(token, rechargeId)
    if (result.wallet) setWallet(result.wallet)
    const rechargeStatus = result.recharge.status
    const paymentStatus = (result.payment?.status || 'pending') as 'pending' | 'processing' | 'completed' | 'failed' | 'cancelled'

    if (rechargeStatus === 'verified_and_credited' || rechargeStatus === 'approved') return 'verified_and_credited'
    if (['rejected', 'failed', 'cancelled', 'expired', 'payment_mismatch'].includes(rechargeStatus)) return 'failed'
    if (paymentStatus === 'failed') return 'failed'
    if (paymentStatus === 'cancelled') return 'cancelled'
    if (paymentStatus === 'completed') return 'processing'
    return paymentStatus
  }

  const refreshWallet = useCallback(async () => {
    if (!token) return
    const [walletResult, rechargeResult] = await Promise.allSettled([
      walletApi.getSummary(token),
      walletApi.getRechargeHistory(token, 1, 20),
    ])
    if (walletResult.status === 'fulfilled') {
      setWallet(walletResult.value.wallet)
      setTransactions(walletResult.value.transactions || [])
      setPendingRecharge(Number(walletResult.value.pending_recharge ?? walletResult.value.totals?.pending_recharge ?? 0))
    } else {
      setError(walletResult.reason instanceof Error ? walletResult.reason.message : 'Unable to refresh your wallet.')
    }
    if (rechargeResult.status === 'fulfilled') {
      setRecharges(rechargeResult.value.recharges || [])
    } else {
      setError(rechargeResult.reason instanceof Error ? rechargeResult.reason.message : 'Unable to refresh recharge history.')
    }
  }, [token])

  const renderForgotPinFlow = () => (
    <>
      {flowNotice && <p className="account-flow-notice" role="status">{flowNotice}</p>}
      {forgotStep === 'email-request' && (
        <form onSubmit={handleEmailVerificationRequest}>
          {!accountPhone && (
            <>
              <label htmlFor="account-forgot-phone">Phone Number</label>
              <input id="account-forgot-phone" type="tel" inputMode="tel" autoComplete="tel" value={pinForm.phone} onChange={(event) => setPinForm({ ...pinForm, phone: event.target.value })} required />
            </>
          )}
          {accountPhone && <p>First verify the email registered to {formatPhone(accountPhone)}.</p>}
          <TurnstileWidget key="email-verification-request" onToken={setTurnstileToken} action="email_verification" />
          <button type="submit" disabled={loading}>Send Email Verification Code</button>
        </form>
      )}
      {forgotStep === 'email-confirm' && (
        <form onSubmit={handleEmailVerificationConfirm}>
          <p>Enter the six-digit code sent to your registered email address.</p>
          {!accountPhone && (
            <>
              <label htmlFor="verify-email-phone">Phone Number</label>
              <input id="verify-email-phone" type="tel" inputMode="tel" autoComplete="tel" value={pinForm.phone} onChange={(event) => setPinForm({ ...pinForm, phone: event.target.value })} required />
            </>
          )}
          <label htmlFor="verify-email-code">Email verification code</label>
          <input id="verify-email-code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={pinForm.pin} onChange={(event) => setPinForm({ ...pinForm, pin: event.target.value.replace(/\D/g, '').slice(0, 6) })} required />
          <TurnstileWidget key="email-verification-confirm" onToken={setTurnstileToken} action="email_verification_confirm" />
          <button type="submit" disabled={loading}>Verify Email</button>
        </form>
      )}
      {forgotStep === 'reset-request' && (
        <form onSubmit={handleForgotRequest}>
          <p>Request a PIN recovery code for {formatPhone(pinForm.phone || accountPhone)}. It will be sent only to your verified registered email address.</p>
          {!accountPhone && (
            <>
              <label htmlFor="reset-request-phone">Phone Number</label>
              <input id="reset-request-phone" type="tel" inputMode="tel" autoComplete="tel" value={pinForm.phone} onChange={(event) => setPinForm({ ...pinForm, phone: event.target.value })} required />
            </>
          )}
          <TurnstileWidget key="pin-reset-request" onToken={setTurnstileToken} action="pin_reset" />
          <button type="submit" disabled={loading}>Request PIN Recovery Code</button>
        </form>
      )}
      {forgotStep === 'reset-confirm' && (
        <form onSubmit={handleForgotConfirm}>
          {!accountPhone && (
            <>
              <label htmlFor="reset-confirm-phone">Phone Number</label>
              <input id="reset-confirm-phone" type="tel" inputMode="tel" autoComplete="tel" value={pinForm.phone} onChange={(event) => setPinForm({ ...pinForm, phone: event.target.value })} required />
            </>
          )}
          <label htmlFor="reset-code">Reset code</label>
          <input id="reset-code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={pinForm.pin} onChange={(event) => setPinForm({ ...pinForm, pin: event.target.value.replace(/\D/g, '').slice(0, 6) })} required />
          <label htmlFor="reset-new-pin">New PIN</label>
          <input id="reset-new-pin" type="password" inputMode="numeric" autoComplete="new-password" maxLength={4} value={pinForm.newPin} onChange={(event) => setPinForm({ ...pinForm, newPin: event.target.value.replace(/\D/g, '').slice(0, 4) })} required />
          <TurnstileWidget key="pin-reset-confirm" onToken={setTurnstileToken} action="pin_reset_confirm" />
          <button type="submit" disabled={loading}>Confirm PIN Reset</button>
        </form>
      )}
    </>
  )

  useEffect(() => {
    if (!token) return
    const interval = window.setInterval(() => { void refreshWallet() }, 15000)
    return () => window.clearInterval(interval)
  }, [refreshWallet, token])

  if (!token) {
    return (
      <div className="account-page account-page--signed-out">
        <header className="account-topbar">
          <button type="button" className="account-back" onClick={() => navigate('/')} aria-label="Back to homepage"><ArrowLeft size={20} /></button>
          <div className="account-brand"><PazuriBrand iconSize={40} /></div>
          <button type="button" className="account-logout" onClick={() => navigate('/loyalty')} aria-label="Customer sign in"><UserRound size={20} /></button>
        </header>
        <main className="account-main account-main--signed-out">
          <div className="account-hero-icon"><UserRound size={34} /></div>
          <p className="account-eyebrow">PAZURI FISH CUSTOMER ACCOUNT</p>
          <h1>Your Pazuri Fish Account</h1>
          <p>Sign in to view your wallet, rewards, security settings, and order history.</p>
          <button type="button" className="account-primary-action" onClick={() => { setPinMode('login'); setShowPinModal(true) }}>Log in</button>
        </main>
        {showPinModal && (
          <div className="account-pin-backdrop" role="presentation" onMouseDown={(event) => {
            if (event.target === event.currentTarget) setShowPinModal(false)
          }}>
            <section className="account-pin-sheet" role="dialog" aria-modal="true" aria-labelledby="account-pin-title">
              <h2 id="account-pin-title">{pinMode === 'forgot' ? 'Forgot your PIN' : 'Welcome back'}</h2>
              {error && <p className="wallet-sheet-error" role="alert">{error}</p>}
              {pinMode === 'forgot' ? (
                renderForgotPinFlow()
              ) : (
                <form onSubmit={handleLogin}>
                  <label htmlFor="account-login-phone">Phone Number</label>
                  <input id="account-login-phone" type="tel" inputMode="numeric" value={pinForm.phone} onChange={(event) => setPinForm({ ...pinForm, phone: event.target.value })} />
                  <label htmlFor="account-login-pin">4-Digit PIN</label>
                  <input id="account-login-pin" type="password" inputMode="numeric" maxLength={4} value={pinForm.pin} onChange={(event) => setPinForm({ ...pinForm, pin: event.target.value.replace(/\D/g, '').slice(0, 4) })} />
                  <button type="submit" disabled={loading}>Log in</button>
                  <Link to="#" onClick={(event) => {
                    event.preventDefault()
                    setError('')
                    setFlowNotice('')
                    setPinMode('forgot')
                    setForgotStep('email-request')
                  }}>Forgot your PIN?</Link>
                </form>
              )}
            </section>
          </div>
        )}
      </div>
    )
  }

  const formatOrderDate = (value?: string) => {
    if (!value) return '—'
    return new Intl.DateTimeFormat('en-US', { month: 'short', day: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value))
  }

  return (
    <div className="account-page" id="account">
      <header className="account-topbar">
        <button type="button" className="account-back" onClick={() => navigate('/')} aria-label="Back to homepage"><ArrowLeft size={20} /></button>
        <div className="account-brand"><PazuriBrand iconSize={40} /></div>
        <button type="button" className="account-logout" onClick={handleLogout} aria-label="Log out"><LogOut size={20} /></button>
      </header>

      <main className="account-main">
        {error && <p className="account-inline-error" role="alert"><AlertCircle size={16} /> {error}</p>}

        <section className="account-profile-card">
          <div className="account-avatar" aria-label={`${initials} customer avatar`}>{initials}</div>
          <div className="account-profile-copy">
            <p className="account-eyebrow">WELCOME BACK · CUSTOMER ACCOUNT</p>
            <h1>{customer?.full_name || 'Customer'}</h1>
            <p className="account-phone">{formatPhone(accountPhone)}</p>
          </div>
          <span className="account-points-pill"><Gift size={14} /> {loyaltyAccount ? loyaltyAccount.available_points.toLocaleString() : '0'} points</span>
        </section>

        <section className="account-section account-wallet-section" aria-labelledby="wallet-title">
          <p className="account-section-eyebrow">WALLET & ACTIVITY</p>
          <h2 id="wallet-title">Wallet</h2>
          <p className="account-section-subtitle">Prepaid account for eligible orders</p>

          <div className="account-wallet-card">
            <div className="account-wallet-top">
              <div>
                <p>Available balance</p>
                <strong>{loading && !wallet ? 'Loading…' : formatKsh(wallet?.balance || 0)}</strong>
              </div>
              <button type="button" className="account-recharge-button" onClick={() => setRechargeOpen(true)}>
                <span aria-hidden="true">+</span> Recharge
              </button>
            </div>
            <p className="account-wallet-helper">Use your wallet balance to pay for eligible orders at checkout.</p>
            {pendingRecharge > 0 && (
              <p className="account-wallet-pending" role="status">
                Pending recharge: <strong>{formatKsh(pendingRecharge)}</strong>
                <span> Not available for spending until approved.</span>
              </p>
            )}
            <div className="account-wallet-stats">
              <span>Deposited <strong>{formatKsh(wallet?.total_deposited || 0)}</strong></span>
              <span>Spent <strong>{formatKsh(wallet?.total_spent || 0)}</strong></span>
            </div>
          </div>

          <div className="account-activity-card">
            <div className="account-card-header">
              <h3>Wallet Activity</h3>
              <button type="button" onClick={() => navigate('/account')}>View all <ChevronRight size={14} /></button>
            </div>
            {transactions.length === 0 && recharges.length === 0 ? (
              <div className="account-empty-state">
                <span className="account-empty-icon"><WalletCards size={28} /></span>
                <strong>No wallet activity yet</strong>
                <p>Your wallet transactions will appear here.</p>
              </div>
            ) : (
              <div className="account-activity-list">
                {transactions.slice(0, 4).map((transaction) => {
                  const transactionLabel: Record<string, string> = {
                    recharge_approved: 'Wallet Deposit',
                    recharge_pending: 'Pending Deposit',
                    recharge_rejected: 'Rejected Deposit',
                    purchase_deduction: 'Purchase',
                    refund: 'Refund',
                    adjustment: 'Adjustment',
                  }
                  return (
                    <div className="account-activity-row" key={transaction.id}>
                      <div>
                        <strong>{transactionLabel[transaction.transaction_type] || transaction.transaction_type}</strong>
                        <small>{transaction.description || 'Wallet transaction'}</small>
                        <small>{formatOrderDate(transaction.created_at)}</small>
                      </div>
                      <span className={`numeric-text ${transaction.amount >= 0 ? 'is-positive is-credit' : 'is-negative is-debit'}`}>
                        {transaction.amount >= 0 ? '+' : ''}{formatKsh(transaction.amount)}
                      </span>
                    </div>
                  )
                })}
                {recharges.slice(0, 4).map((recharge) => {
                  const status = recharge.recharge_status || recharge.status
                  const statusLabel = ['approved', 'verified_and_credited'].includes(status)
                    ? 'Approved'
                    : ['failed', 'cancelled', 'expired', 'payment_mismatch', 'rejected'].includes(status)
                      ? 'Failed'
                      : 'Pending'
                  return (
                    <div className="account-activity-row" key={`recharge-${recharge.id}`}>
                      <div>
                        <strong>Recharge · {statusLabel}</strong>
                        <small>{recharge.transaction_reference || recharge.payment_reference}</small>
                        <small>{formatOrderDate(recharge.created_at)}</small>
                      </div>
                      <span className="numeric-text is-positive is-credit">{formatKsh(recharge.amount)}</span>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </section>

        <section className="account-section account-orders-section" aria-labelledby="orders-title">
          <p className="account-section-eyebrow">ORDER HISTORY</p>
          <h2 id="orders-title">Recent orders</h2>
          <p className="account-section-subtitle">Orders associated with your verified mobile number</p>
          <div className="account-orders-card">
            {orders.length === 0 ? (
              <div className="account-empty-state account-empty-state--orders">
                <strong>No recent orders</strong>
                <p>Your orders will appear here.</p>
              </div>
            ) : (
              <>
                <div className="account-order-table-head" aria-hidden="true">
                  <span>ORDER</span><span>DATE</span><span>STATUS</span>
                </div>
                {orders.map((order) => (
                  <Link className="account-order-row" aria-label={order.order_number} to={`/track/${encodeURIComponent(order.tracking_number || order.order_number)}`} key={order.id}>
                    <strong>{order.order_number}</strong>
                    <span>{formatOrderDate(order.created_at)}</span>
                    <b className="account-status-pending">{order.order_status || 'PENDING'}</b>
                  </Link>
                ))}
              </>
            )}
            <button type="button" className="account-view-all" onClick={() => navigate('/track')}>View all orders <ChevronRight size={14} /></button>
          </div>
        </section>

        <section className="account-section account-security-section" aria-labelledby="security-title">
          <p className="account-section-eyebrow">SECURITY</p>
          <h2 id="security-title">Profile & security</h2>
          <p className="account-section-subtitle">Manage your sign-in details and PIN</p>
          <div className="account-security-card">
            <div className="account-security-row">
              <div><span>Mobile number</span><strong>{formatPhone(accountPhone)}</strong></div>
              <Shield size={18} />
            </div>
            <div className="account-security-row">
              <div><span>Sign-in security</span><strong>Protected by your PIN</strong></div>
              <Shield size={18} />
            </div>
          </div>
          <div className="account-security-actions">
            <button type="button" onClick={() => { setPinMode('change'); setShowPinModal(true) }}>Change PIN</button>
            <button type="button" onClick={() => { setError(''); setFlowNotice(''); setPinMode('forgot'); setForgotStep('email-request'); setShowPinModal(true) }}>Forgot PIN</button>
            <button type="button" onClick={() => navigate('/loyalty')}>Reward Points</button>
          </div>
        </section>
      </main>

      {showPinModal && (
        <div className="account-pin-backdrop" role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setShowPinModal(false)
        }}>
          <section className="account-pin-sheet" role="dialog" aria-modal="true" aria-labelledby="account-pin-title">
            <h2 id="account-pin-title">{pinMode === 'change' ? 'Change your PIN' : 'Forgot your PIN'}</h2>
            {pinMode === 'change' ? (
              <form onSubmit={handleChangePin}>
                <label htmlFor="current-pin">Current PIN</label>
                <input id="current-pin" type="password" inputMode="numeric" maxLength={4} value={pinForm.pin} onChange={(event) => setPinForm({ ...pinForm, pin: event.target.value.replace(/\D/g, '').slice(0, 4) })} />
                <label htmlFor="new-pin">New PIN</label>
                <input id="new-pin" type="password" inputMode="numeric" maxLength={4} value={pinForm.newPin} onChange={(event) => setPinForm({ ...pinForm, newPin: event.target.value.replace(/\D/g, '').slice(0, 4) })} />
                <button type="submit" disabled={loading}>Change PIN</button>
              </form>
            ) : renderForgotPinFlow()}
          </section>
        </div>
      )}

      <WalletRechargeSheet
        open={rechargeOpen}
        phone={accountPhone}
        onClose={() => setRechargeOpen(false)}
        onSubmit={initiateRecharge}
        onStatusPoll={pollRecharge}
        onResend={async (rechargeId) => {
          if (!token) throw new Error('Your account session expired.')
          await walletApi.resendMpesaRecharge(token, rechargeId)
        }}
        onSuccess={refreshWallet}
        formatPhone={formatPhone}
        formatAmount={(amount) => formatKsh(amount)}
      />
    </div>
  )
}
