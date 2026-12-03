import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Landmark, Scale } from 'lucide-react';
import { liensApi, errorMessage, shortHash } from '../../services/api/tokenestate';
import { useAsync } from '../../hooks/useAsync';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { Card, CardContent, CardHeader } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { TxLink } from '../../components/common/ChainBits';

/** Lender workspace (record/release liens) and the officer's caveat queue. */
export const LiensPage: React.FC = () => {
  const { user } = useAuth();
  const toast = useToast();
  const role = user?.role || '';
  const isLender = ['lender', 'admin'].includes(role);
  const isOfficer = ['officer', 'admin', 'registrar', 'auditor'].includes(role);
  const liens = useAsync(() => liensApi.list({ mine: isLender && !isOfficer }), [role]);
  const caveats = useAsync(() => liensApi.caveats(isOfficer ? { status: 'OPEN' } : {}), [role]);
  const [propertyId, setPropertyId] = useState('');
  const [loanRef, setLoanRef] = useState('');
  const [amount, setAmount] = useState('');
  const [busy, setBusy] = useState<string | null>(null);

  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try {
      await fn();
      toast.success(ok);
      liens.reload();
      caveats.reload();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Liens &amp; Caveats</h1>
        <p className="text-xs text-slate-500 mt-1">Recorded in the LienRegistry contract. Any active lien or open caveat freezes the title until cleared.</p>
      </div>

      {isLender && (
        <Card>
          <CardHeader title="Record a lien" subtitle="Use the property UUID from its record page. The lien is recorded on-chain with your wallet as lender." />
          <CardContent className="flex flex-col md:flex-row gap-2">
            <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm flex-1 font-mono" placeholder="Property UUID" value={propertyId} onChange={(e) => setPropertyId(e.target.value.trim())} />
            <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm" placeholder="Loan reference" value={loanRef} onChange={(e) => setLoanRef(e.target.value)} />
            <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm w-36" placeholder="Amount (₹)" value={amount} onChange={(e) => setAmount(e.target.value)} />
            <Button
              size="sm"
              disabled={!propertyId || loanRef.trim().length < 3}
              isLoading={busy === 'new'}
              onClick={() => act('new', () => liensApi.register({ property_id: propertyId, loan_reference: loanRef.trim(), amount_inr: amount || undefined }), 'Lien recorded')}
            >
              Record lien
            </Button>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader title={isOfficer ? 'All liens' : 'My liens'} />
        <CardContent className="space-y-2">
          {(liens.data || []).length === 0 && <p className="text-sm text-slate-500">No liens.</p>}
          {(liens.data || []).map((l) => (
            <div key={l.id} className="flex flex-wrap items-center gap-2 text-sm p-2 border border-slate-200 rounded-lg">
              <Landmark className="w-4 h-4 text-slate-500" />
              <Badge variant={l.status === 'ACTIVE' ? 'amber' : 'neutral'}>{l.status}</Badge>
              <Link to={`/properties/${l.property_id}`} className="text-blue-700 font-mono text-xs">
                {l.property_id.slice(0, 8)}
              </Link>
              <span>{l.loan_reference}</span>
              {l.amount_inr && <span className="text-slate-500">₹{Number(l.amount_inr).toLocaleString('en-IN')}</span>}
              <TxLink hash={l.register_tx} />
              {l.status === 'ACTIVE' && (l.lender_wallet.toLowerCase() === (user?.wallet_address || '').toLowerCase() || ['officer', 'admin'].includes(role)) && (
                <Button size="sm" variant="outline" className="ml-auto" isLoading={busy === l.id} onClick={() => act(l.id, () => liensApi.release(l.id), 'Lien released')}>
                  Release
                </Button>
              )}
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader title={isOfficer ? 'Open caveats awaiting a decision' : 'Caveats I filed'} />
        <CardContent className="space-y-2">
          {(caveats.data || []).length === 0 && <p className="text-sm text-slate-500">No caveats.</p>}
          {(caveats.data || []).map((c) => (
            <div key={c.id} className="text-sm p-2 border border-slate-200 rounded-lg space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Scale className="w-4 h-4 text-slate-500" />
                <Badge variant={c.status === 'DISMISSED' ? 'neutral' : 'red'}>{c.status}</Badge>
                <Link to={`/properties/${c.property_id}`} className="text-blue-700 font-mono text-xs">
                  {c.property_id.slice(0, 8)}
                </Link>
                <span className="text-xs text-slate-500">by {shortHash(c.filer_wallet, 4)}</span>
                <TxLink hash={c.file_tx} />
                {c.status === 'OPEN' && ['officer', 'admin'].includes(role) && (
                  <span className="ml-auto flex gap-2">
                    <Button size="sm" variant="outline" isLoading={busy === `d${c.id}`} onClick={() => act(`d${c.id}`, () => liensApi.resolveCaveat(c.id, false, window.prompt('Notes') || undefined), 'Caveat dismissed')}>
                      Dismiss
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      isLoading={busy === `u${c.id}`}
                      onClick={() => window.confirm('Upholding revokes the title on-chain. Continue?') && act(`u${c.id}`, () => liensApi.resolveCaveat(c.id, true, window.prompt('Notes') || undefined), 'Caveat upheld')}
                    >
                      Uphold
                    </Button>
                  </span>
                )}
              </div>
              <p className="text-slate-700">{c.reason}</p>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
};

export default LiensPage;
