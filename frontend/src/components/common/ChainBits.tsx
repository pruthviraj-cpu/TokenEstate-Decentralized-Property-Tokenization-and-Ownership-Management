import React from 'react';
import { Link } from 'react-router-dom';
import { Badge } from '../ui/Badge';
import { shortHash, type ApiTransfer, type Encumbrance } from '../../services/api/tokenestate';
import { TRANSFER_STEPS } from '../../services/blockchain/transferService';
import { CheckCircle2, Circle, XCircle } from 'lucide-react';

/** Links a tx hash to the in-app transaction explorer (decoded events, attestations). */
export const TxLink: React.FC<{ hash?: string | null; className?: string }> = ({ hash, className = '' }) =>
  hash ? (
    <Link to={`/transactions/${hash}`} className={`font-mono text-xs text-blue-700 hover:underline ${className}`} title={hash}>
      {shortHash(hash)}
    </Link>
  ) : (
    <span className="text-xs text-slate-400">—</span>
  );

const STATE_VARIANT: Record<string, 'neutral' | 'blue' | 'emerald' | 'amber' | 'red'> = {
  OFFERED: 'amber',
  ACCEPTED: 'blue',
  APPROVED: 'blue',
  COMPLETED: 'emerald',
  CANCELLED: 'red',
  EXPIRED: 'neutral',
};
export const TransferStateBadge: React.FC<{ state: string }> = ({ state }) => <Badge variant={STATE_VARIANT[state] || 'neutral'}>{state}</Badge>;

const ENC_VARIANT = { CLEAR: 'emerald', ENCUMBERED: 'amber', DISPUTED: 'red' } as const;
export const EncumbranceBadge: React.FC<{ value?: Encumbrance | null }> = ({ value }) =>
  value ? (
    <Badge variant={ENC_VARIANT[value.status]}>
      {value.status === 'CLEAR' ? 'No encumbrances' : value.status === 'ENCUMBERED' ? `${value.active_liens} active lien(s)` : `${value.open_caveats} open caveat(s)`}
    </Badge>
  ) : null;

const REG_VARIANT: Record<string, 'neutral' | 'blue' | 'emerald' | 'amber' | 'red'> = {
  REGISTERED: 'blue',
  VERIFIED: 'emerald',
  TOKENIZED: 'emerald',
  FROZEN: 'amber',
  REVOKED: 'red',
  REJECTED: 'red',
  PENDING_BLOCKCHAIN: 'amber',
  FAILED: 'red',
};
export const RegistryStatusBadge: React.FC<{ status?: string | null }> = ({ status }) =>
  status ? <Badge variant={REG_VARIANT[status] || 'neutral'}>{status.replace(/_/g, ' ')}</Badge> : null;

/** Offer -> accept -> approve -> complete progress for an escrow deal. */
export const TransferTimeline: React.FC<{ transfer: ApiTransfer }> = ({ transfer }) => {
  const order = TRANSFER_STEPS.map((s) => s.state);
  const reached = order.indexOf(transfer.state as any);
  const terminated = transfer.state === 'CANCELLED' || transfer.state === 'EXPIRED';
  const txFor: Record<string, string | null> = {
    OFFERED: transfer.offer_tx,
    ACCEPTED: transfer.accept_tx,
    APPROVED: transfer.approve_tx,
    COMPLETED: transfer.complete_tx,
  };
  return (
    <ol className="space-y-3">
      {TRANSFER_STEPS.map((step, i) => {
        const done = txFor[step.state] || (!terminated && reached >= i);
        return (
          <li key={step.state} className="flex items-center gap-3">
            {done ? <CheckCircle2 className="w-5 h-5 text-emerald-600" /> : <Circle className="w-5 h-5 text-slate-300" />}
            <span className={`text-sm ${done ? 'text-slate-900 font-medium' : 'text-slate-400'}`}>{step.label}</span>
            <span className="ml-auto">
              <TxLink hash={txFor[step.state]} />
            </span>
          </li>
        );
      })}
      {terminated && (
        <li className="flex items-center gap-3">
          <XCircle className="w-5 h-5 text-red-600" />
          <span className="text-sm text-red-700 font-medium">
            {transfer.state === 'CANCELLED' ? 'Cancelled — escrow refunded to buyer' : 'Expired — escrow refunded to buyer'}
          </span>
          <span className="ml-auto">
            <TxLink hash={transfer.cancel_tx} />
          </span>
        </li>
      )}
    </ol>
  );
};
