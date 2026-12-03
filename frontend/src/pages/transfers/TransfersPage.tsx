import React, { useEffect, useMemo, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ArrowRightLeft, RefreshCw } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { transferService } from '../../services/blockchain/transferService';
import { formatWei, shortHash, type ApiTransfer } from '../../services/api/tokenestate';
import { useAsync } from '../../hooks/useAsync';
import { Tabs } from '../../components/ui/Tabs';
import { Card } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { EmptyState } from '../../components/ui/EmptyState';
import { TransferStateBadge } from '../../components/common/ChainBits';
import { TransferActions, WithdrawPanel } from '../../components/transfer/TransferActions';
import { APP_CONFIG } from '../../constants';

const INSTITUTIONAL = ['admin', 'officer', 'registrar', 'auditor'];

export const TransfersPage: React.FC = () => {
  const { user } = useAuth();
  const location = useLocation();
  const isOfficer = INSTITUTIONAL.includes(user?.role || '');
  const initial = location.pathname.endsWith('incoming') ? 'selling' : location.pathname.endsWith('outgoing') ? 'buying' : isOfficer ? 'queue' : 'all';
  const [tab, setTab] = useState(initial);
  const { data, loading, error, reload, setData } = useAsync(() => transferService.list(), []);

  useEffect(() => transferService.subscribe(reload), [reload]);

  const wallet = (user?.wallet_address || '').toLowerCase();
  const rows = useMemo(() => {
    const all = data || [];
    switch (tab) {
      case 'buying':
        return all.filter((t) => t.buyer_wallet.toLowerCase() === wallet);
      case 'selling':
        return all.filter((t) => t.seller_wallet.toLowerCase() === wallet);
      case 'queue':
        return all.filter((t) => t.state === 'ACCEPTED');
      case 'open':
        return all.filter((t) => ['OFFERED', 'ACCEPTED', 'APPROVED'].includes(t.state));
      case 'closed':
        return all.filter((t) => ['COMPLETED', 'CANCELLED', 'EXPIRED'].includes(t.state));
      default:
        return all;
    }
  }, [data, tab, wallet]);

  const replace = (t: ApiTransfer) => setData((prev) => (prev || []).map((x) => (x.id === t.id ? t : x)));
  const tabs = [
    ...(isOfficer ? [{ id: 'queue', label: 'Awaiting approval', badge: (data || []).filter((t) => t.state === 'ACCEPTED').length }] : []),
    { id: 'all', label: 'All' },
    ...(!isOfficer ? [{ id: 'buying', label: 'Buying' }, { id: 'selling', label: 'Selling' }] : []),
    { id: 'open', label: 'Open' },
    { id: 'closed', label: 'Closed' },
  ];

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Escrow Transfers</h1>
          <p className="text-xs text-slate-500 mt-1">
            Buyers deposit into the EscrowManager contract; the seller accepts, a registrar approves, and completion conveys the title NFT and
            releases payment atomically.
          </p>
        </div>
        <Button variant="outline" size="sm" leftIcon={<RefreshCw className="w-4 h-4" />} onClick={reload}>
          Refresh
        </Button>
      </div>

      <WithdrawPanel />

      <Tabs tabs={tabs} activeTab={tab} onChange={setTab} variant="underline" />

      {error && <p className="text-sm text-red-600">{error}</p>}
      {!loading && rows.length === 0 ? (
        <EmptyState
          icon={<ArrowRightLeft className="w-6 h-6 text-slate-400" />}
          title="No transfers here"
          description={isOfficer ? 'Deals accepted by sellers appear here for approval.' : 'Make an offer on a listed property in the marketplace to start an escrow transfer.'}
        />
      ) : (
        <div className="space-y-3">
          {rows.map((t) => (
            <Card key={t.id} className="p-4">
              <div className="flex flex-col lg:flex-row lg:items-center gap-4">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <Link to={`/transfers/${t.id}`} className="font-semibold text-slate-900 hover:underline truncate">
                      {t.property_title || t.property_code || 'Property'}
                    </Link>
                    <TransferStateBadge state={t.state} />
                    <span className="text-xs text-slate-400">Deal #{t.deal_id}</span>
                  </div>
                  <p className="text-xs text-slate-500 mt-1">
                    {formatWei(t.price_wei)} {APP_CONFIG.network.currencySymbol} · fee {formatWei(t.fee_wei)} · seller {shortHash(t.seller_wallet, 4)} → buyer{' '}
                    {shortHash(t.buyer_wallet, 4)} · deadline {new Date(t.deadline).toLocaleDateString()}
                  </p>
                </div>
                <TransferActions transfer={t} onChange={replace} compact />
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
};

export default TransfersPage;
