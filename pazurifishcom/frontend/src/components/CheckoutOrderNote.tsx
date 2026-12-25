import { Info } from 'lucide-react'

export default function CheckoutOrderNote() {
  return (
    <section className="checkout-order-note" aria-labelledby="checkout-order-note-title">
      <div className="checkout-order-note-icon" aria-hidden="true">
        <Info size={20} />
      </div>
      <div>
        <h3 id="checkout-order-note-title">A Note About Your Order</h3>
        <p>
          Freshness takes time! Our team carefully prepares every order to ensure you receive the best quality.
          Preparation takes approximately 45 minutes, and delivery typically takes 90–120 minutes after your order is confirmed.
        </p>
        <p>Thank you for choosing Pazuri Fish. We truly appreciate your trust and support!</p>
      </div>
    </section>
  )
}
