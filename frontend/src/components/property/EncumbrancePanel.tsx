import React, { useState } from 'react';
import { Landmark, Scale } from 'lucide-react';
import { Card, CardContent, CardHeader } from '../ui/Card';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { EncumbranceBadge, TxLink } from '../common/ChainBits';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { useAsync } from '../../hooks/useAsync';
import { errorMessage, liensApi, propertiesApi, shortHash } from '../../services/api/tokenestate';

/** Liens (mortgages) and caveats (disputes) recorded in LienRegistry. Either freezes the parcel. */
export const EncumbrancePanel: React.FC<{ propertyId: string; onChange: () => void }> = ({ propertyId, onChange }) => {
  const { user } = useAuth();
  const toast = useToast();
  const { data, reload } = useAsync(() => propertiesApi.encumbrance(propertyId), [propertyId]);
  const [busy, setBusy] = useState<string | null>(null);
  const [loanRef, setLoanRef] = useState('');
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const role = user?.role || '';
  const wallet = (user?.wallet_address || '').toLowerCase();

  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try {
      await fn();
      toast.success(ok);
      await reload();
      onChange();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card>
      <CardHeader
        title="Encumbrances"
        subtitle="Active liens and open caveats freeze the title on-chain: it cannot be listed or sold until they are cleared."
        action={<EncumbranceBadge value={data ? { status: data.status as any, active_liens: data.liens.filter((l) => l.status === 'ACTIVE').length, open_caveats: data.caveats.filter((c) => c.status === 'OPEN').length } : null} />}
      />
      <CardContent className="space-y-5">
        <section className="space-y-2">
          <h4 className="text-sm font-semibold flex items-center gap-2">
            <Landmark className="w-4 h-4" /> Liens
          </h4>
          {data?.liens.length === 0 && <p className="text-xs text-slate-500">No liens recorded.</p>}
          {data?.liens.map((l) => (
            <div key={l.id} className="flex flex-wrap items-center gap-2 text-xs p-2 rounded border border-slate-200">
              <Badge variant={l.status === 'ACTIVE' ? 'amber' : 'neutral'}>{l.status}</Badge>
              <span className="font-medium">{l.lender_name || shortHash(l.lender_wallet, 4)}</span>
              <span className="text-slate-500">ref {l.loan_reference}</span>
              {l.amount_inr && <span>₹{Number(l.amount_inr).toLocaleString('en-IN')}</span>}
              <TxLink hash={l.register_tx} />
              {l.release_tx && (
                <>
                  released <TxLink hash={l.release_tx} />
                </>
              )}
              {l.status === 'ACTIVE' && (l.lender_wallet.toLowerCase() === wallet || ['officer', 'admin'].includes(role)) && (
                <Button size="sm" variant="outline" className="ml-auto" isLoading={busy === l.id} onClick={() => act(l.id, () => liensApi.release(l.id), 'Lien released')}>
                  Release
                </Button>
              )}
            </div>
          ))}
          {['lender', 'admin'].includes(role) && (
            <div className="flex flex-col sm:flex-row gap-2">
              <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm flex-1" placeholder="Loan reference" value={loanRef} onChange={(e) => setLoanRef(e.target.value)} />
              <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm w-40" placeholder="Amount (₹)" value={amount} onChange={(e) => setAmount(e.target.value)} />
              <Button
                size="sm"
                disabled={loanRef.trim().length < 3}
                isLoading={busy === 'lien'}
                onClick={() =>
                  act('lien', () => liensApi.register({ property_id: propertyId, loan_reference: loanRef.trim(), amount_inr: amount || undefined }), 'Lien recorded on-chain').then(() => {
                    setLoanRef('');
                    setAmount('');
                  })
                }
              >
                Record lien
              </Button>
            </div>
          )}
        </section>

        <section className="space-y-2">
          <h4 className="text-sm font-semibold flex items-center gap-2">
            <Scale className="w-4 h-4" /> Caveats
          </h4>
          {data?.caveats.length === 0 && <p className="text-xs text-slate-500">No caveats filed.</p>}
          {data?.caveats.map((c) => (
            <div key={c.id} className="text-xs p-2 rounded border border-slate-200 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={c.status === 'OPEN' ? 'red' : c.status === 'UPHELD' ? 'red' : 'neutral'}>{c.status}</Badge>
                <span className="text-slate-500">filed by {shortHash(c.filer_wallet, 4)}</span>
                <TxLink hash={c.file_tx} />
                {c.status === 'OPEN' && ['officer', 'admin'].includes(role) && (
                  <span className="ml-auto flex gap-2">
                    <Button size="sm" variant="outline" isLoading={busy === `d-${c.id}`} onClick={() => act(`d-${c.id}`, () => liensApi.resolveCaveat(c.id, false, window.prompt('Notes') || undefined), 'Caveat dismissed')}>
                      Dismiss
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      isLoading={busy === `u-${c.id}`}
                      onClick={() => {
                        if (window.confirm('Upholding a caveat REVOKES this title on-chain. Continue?'))
                          act(`u-${c.id}`, () => liensApi.resolveCaveat(c.id, true, window.prompt('Notes') || undefined), 'Caveat upheld; title revoked');
                      }}
                    >
                      Uphold
                    </Button>
                  </span>
                )}
              </div>
              <p className="text-slate-700">{c.reason}</p>
              {c.resolution_notes && <p className="text-slate-500">Resolution: {c.resolution_notes}</p>}
            </div>
          ))}
          {user?.wallet_verified && (
            <div className="flex flex-col sm:flex-row gap-2">
              <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm flex-1" placeholder="Grounds for the caveat (min. 10 characters)" value={reason} onChange={(e) => setReason(e.target.value)} />
              <Button
                size="sm"
                variant="outline"
                disabled={reason.trim().length < 10}
                isLoading={busy === 'caveat'}
                onClick={() => act('caveat', () => liensApi.fileCaveat({ property_id: propertyId, reason: reason.trim() }), 'Caveat filed; title frozen pending review').then(() => setReason(''))}
              >
                File caveat
              </Button>
            </div>
          )}
        </section>
      </CardContent>
    </Card>
  );
};
