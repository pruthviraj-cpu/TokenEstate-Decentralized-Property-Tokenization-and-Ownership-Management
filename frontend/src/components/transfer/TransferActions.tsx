import React, { useState } from 'react';
import { Button } from '../ui/Button';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { transferService } from '../../services/blockchain/transferService';
import { errorMessage, formatWei, type ApiTransfer } from '../../services/api/tokenestate';

const INSTITUTIONAL = ['admin', 'officer', 'registrar'];
const OPEN = ['OFFERED', 'ACCEPTED', 'APPROVED'];

export const TransferActions: React.FC<{ transfer: ApiTransfer; onChange: (t: ApiTransfer) => void; compact?: boolean }> = ({
  transfer: t,
  onChange,
  compact = false,
}) => {
  const { user } = useAuth();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const wallet = (user?.wallet_address || '').toLowerCase();
  const isSeller = wallet !== '' && wallet === t.seller_wallet.toLowerCase();
  const isBuyer = wallet !== '' && wallet === t.buyer_wallet.toLowerCase();
  const isOfficer = INSTITUTIONAL.includes(user?.role || '');
  const expired = new Date(t.deadline).getTime() < Date.now();
  const size = compact ? 'sm' : 'md';

  const run = async (key: string, fn: () => Promise<ApiTransfer>, ok: string) => {
    setBusy(key);
    try {
      const out = await fn();
      onChange(out);
      toast.success(ok);
    } catch (e) {
      toast.error(errorMessage(e), 'Transfer action failed');
    } finally {
      setBusy(null);
    }
  };

  const buttons: React.ReactNode[] = [];
  if (OPEN.includes(t.state) && expired) {
    buttons.push(
      <Button key="expire" size={size} variant="outline" isLoading={busy === 'expire'} onClick={() => run('expire', () => transferService.expire(t), 'Deal expired; buyer refunded')}>
        Expire &amp; refund
      </Button>,
    );
  }
  if (t.state === 'OFFERED' && isSeller && !expired) {
    buttons.push(
      <Button key="accept" size={size} variant="success" isLoading={busy === 'accept'} onClick={() => run('accept', () => transferService.accept(t), 'Offer accepted on-chain')}>
        Accept offer
      </Button>,
    );
  }
  if (t.state === 'ACCEPTED' && isOfficer && !expired) {
    buttons.push(
      <Button
        key="approve"
        size={size}
        variant="success"
        isLoading={busy === 'approve'}
        onClick={() => {
          const notes = window.prompt('Approval notes (stamp duty, verification reference):', 'Stamp duty verified') ?? undefined;
          run('approve', () => transferService.approve(t, notes), 'Transfer approved');
        }}
      >
        Approve transfer
      </Button>,
    );
  }
  if (t.state === 'APPROVED' && (isBuyer || isSeller || isOfficer) && !expired) {
    buttons.push(
      <Button key="complete" size={size} isLoading={busy === 'complete'} onClick={() => run('complete', () => transferService.complete(t), 'Title conveyed to the buyer')}>
        Complete &amp; convey title
      </Button>,
    );
  }
  const partyCanCancel = (isBuyer || isSeller) && (t.state === 'OFFERED' || t.state === 'ACCEPTED');
  if (partyCanCancel || (isOfficer && OPEN.includes(t.state))) {
    buttons.push(
      <Button
        key="cancel"
        size={size}
        variant="danger"
        isLoading={busy === 'cancel'}
        onClick={() => {
          const reason = window.prompt('Reason for cancelling this deal?') ?? undefined;
          if (reason === undefined) return;
          run('cancel', () => transferService.cancel(t, { asOfficer: !partyCanCancel && isOfficer, reason }), 'Deal cancelled; escrow refunded');
        }}
      >
        Cancel
      </Button>,
    );
  }
  if (OPEN.includes(t.state)) {
    buttons.push(
      <Button key="sync" size={size} variant="ghost" isLoading={busy === 'sync'} onClick={() => run('sync', () => transferService.sync(t), 'Synced with the chain')}>
        Sync
      </Button>,
    );
  }
  if (!buttons.length) return null;
  return <div className="flex flex-wrap gap-2">{buttons}</div>;
};

/** Pull-payment balance in EscrowManager with a MetaMask withdraw button. */
export const WithdrawPanel: React.FC = () => {
  const toast = useToast();
  const [amount, setAmount] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = React.useCallback(() => {
    transferService.withdrawable().then((r) => setAmount(r.amount_wei)).catch(() => setAmount(null));
  }, []);
  React.useEffect(() => {
    load();
    return transferService.subscribe(load);
  }, [load]);
  if (!amount || amount === '0') return null;
  return (
    <div className="flex items-center justify-between gap-3 p-4 rounded-xl border border-emerald-200 bg-emerald-50">
      <div>
        <p className="text-sm font-semibold text-emerald-900">{formatWei(amount)} available to withdraw</p>
        <p className="text-xs text-emerald-800">Sale proceeds and refunds are held in the escrow contract until you withdraw them to your wallet.</p>
      </div>
      <Button
        variant="success"
        isLoading={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await transferService.withdraw();
            toast.success('Funds withdrawn to your wallet');
            load();
          } catch (e) {
            toast.error(errorMessage(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        Withdraw
      </Button>
    </div>
  );
};
