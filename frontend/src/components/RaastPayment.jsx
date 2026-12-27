import { useEffect, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { paymentService } from '../services/api';
import { paymentMessage } from '../services/safepay';

export default function RaastPayment({ order, refresh }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [payer, setPayer] = useState('');
  const [kind, setKind] = useState('RAAST_ID');
  const [showForm, setShowForm] = useState(false);
  const [now, setNow] = useState(Date.now());
  const rail = order.raast;
  const seconds = Math.max(0, Math.ceil((rail?.expires_at * 1000 - now) / 1000)) || 0;
  const active = ['INITIATED', 'AUTHORIZED', 'RECEIVED', 'UNSPECIFIED'].includes(rail?.status);
  const showQr = active && seconds > 0 && rail.kind === 'DYNAMIC_QR';

  useEffect(() => {
    if (!active || !seconds) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active, Boolean(seconds)]);

  async function start(request) {
    if (busy) return;
    setBusy(true);
    setError('');
    setPayer('');
    try {
      await paymentService.startRaast(order.order_number, request);
      setShowForm(false);
      refresh();
    } catch (err) {
      setError(paymentMessage(err, 'Unable to start Raast. Check the payment status before retrying.'));
    } finally {
      setBusy(false);
    }
  }

  if (order.requires_review || (!order.can_retry && !active)) return null;
  return (
    <div className="space-y-4">
      {showQr && !showForm && (
        <>
          <p>Scan with your bank or wallet app. Sandbox QR codes are for testing only.</p>
          <QRCodeSVG className="mx-auto max-w-full" value={rail.qr} size={232} marginSize={4} />
        </>
      )}
      {active && !showQr && seconds > 0 && <p>Approve the request in your banking app.</p>}
      {active && seconds > 0 && <p>Expires in {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</p>}
      {rail && !seconds && <p>Request expired. Check the status before trying again.</p>}
      {error && <p role="alert">{error}</p>}
      {(!active || !seconds) && !showForm && order.can_retry && !(rail?.kind === 'RTP' && rail.status === 'EXPIRED') && (
        <button className="btn-primary w-full" disabled={busy} onClick={() => start()}>
          {busy ? 'Preparing payment...' : 'Generate Raast QR'}
        </button>
      )}
      {(showQr && rail.status === 'INITIATED' || !active) && order.can_retry && !showForm &&
        !(rail?.kind === 'RTP' && rail.status === 'EXPIRED') && (
        <button className="btn-outline w-full" disabled={busy} onClick={() => setShowForm(true)}>
          Request to Pay using IBAN or Raast ID
        </button>
      )}
      {showForm && (
        <form className="space-y-3" onSubmit={event => {
          event.preventDefault();
          start({ identifier_kind: kind, identifier: payer });
        }}>
          <select className="input" aria-label="Payer identifier" value={kind}
            onChange={event => { setKind(event.target.value); setPayer(''); }}>
            <option value="RAAST_ID">Raast ID</option>
            <option value="IBAN">IBAN</option>
          </select>
          <input required className="input" autoComplete="off" maxLength={40} value={payer}
            aria-label={kind === 'IBAN' ? 'IBAN' : 'Raast mobile number'}
            onChange={event => setPayer(event.target.value)} />
          {showQr && <p>The earlier QR stays valid until expiry. Use only one payment method.</p>}
          <button className="btn-primary w-full" disabled={busy}>Send request</button>
          <button className="btn-outline w-full" type="button" disabled={busy}
            onClick={() => { setShowForm(false); setPayer(''); }}>Back</button>
        </form>
      )}

    </div>
  );
}
