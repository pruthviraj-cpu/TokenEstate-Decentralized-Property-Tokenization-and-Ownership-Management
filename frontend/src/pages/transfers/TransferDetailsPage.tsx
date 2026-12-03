import React from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ExternalLink } from 'lucide-react';
import { transferService } from '../../services/blockchain/transferService';
import { formatWei, type ApiTransfer } from '../../services/api/tokenestate';
import { useAsync } from '../../hooks/useAsync';
import { Card, CardContent, CardHeader } from '../../components/ui/Card';
import { AddressDisplay } from '../../components/ui/AddressDisplay';
import { Skeleton } from '../../components/ui/Skeleton';
import { TransferStateBadge, TransferTimeline } from '../../components/common/ChainBits';
import { TransferActions, WithdrawPanel } from '../../components/transfer/TransferActions';
import { APP_CONFIG } from '../../constants';

const Row: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div className="flex items-center justify-between gap-4 py-2 border-b border-slate-100 last:border-0 text-sm">
    <span className="text-slate-500">{label}</span>
    <span className="text-slate-900 text-right">{children}</span>
  </div>
);

export const TransferDetailsPage: React.FC = () => {
  const { id = '' } = useParams<{ id: string }>();
  const { data: t, loading, error, setData } = useAsync(() => transferService.get(id), [id]);

  if (loading && !t) return <Skeleton className="h-64 w-full" />;
  if (error || !t) return <p className="text-sm text-red-600">{error || 'Transfer not found'}</p>;
  const total = (BigInt(t.price_wei) + BigInt(t.fee_wei)).toString();
  const sym = APP_CONFIG.network.currencySymbol;

  return (
    <div className="space-y-6">
      <Link to="/transfers" className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800">
        <ArrowLeft className="w-4 h-4" /> All transfers
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900">{t.property_title || 'Property transfer'}</h1>
        <TransferStateBadge state={t.state} />
        <span className="text-xs text-slate-500">Deal #{t.deal_id}</span>
      </div>
      <WithdrawPanel />
      <TransferActions transfer={t} onChange={(x: ApiTransfer) => setData(x)} />

      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader title="Escrow progress" subtitle="Every step is an on-chain transaction" />
          <CardContent>
            <TransferTimeline transfer={t} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader title="Deal terms" />
          <CardContent>
            <Row label="Property">
              <Link to={`/properties/${t.property_id}`} className="text-blue-700 hover:underline">
                {t.property_code}
              </Link>
            </Row>
            <Row label="Title NFT">{t.token_id ? `#${t.token_id.slice(0, 10)}…` : '—'}</Row>
            <Row label="Seller">
              <AddressDisplay address={t.seller_wallet} truncateLength={6} />
            </Row>
            <Row label="Buyer">
              <AddressDisplay address={t.buyer_wallet} truncateLength={6} />
            </Row>
            <Row label="Price">
              {formatWei(t.price_wei)} {sym}
              {t.price_inr ? ` (≈ ₹${Number(t.price_inr).toLocaleString('en-IN')})` : ''}
            </Row>
            <Row label="Platform fee">
              {formatWei(t.fee_wei)} {sym}
            </Row>
            <Row label="Escrowed">
              {formatWei(total)} {sym}
            </Row>
            <Row label="Deadline">{new Date(t.deadline).toLocaleString()}</Row>
            {t.officer_wallet && (
              <Row label="Approved by">
                <AddressDisplay address={t.officer_wallet} truncateLength={6} />
              </Row>
            )}
            {t.notes && <Row label="Registrar notes">{t.notes}</Row>}
            {t.cancel_reason && <Row label="Cancellation reason">{t.cancel_reason}</Row>}
            {t.attestation_uid && (
              <Row label="EAS attestation">
                <Link to={`/transactions/${t.approve_tx}`} className="inline-flex items-center gap-1 text-blue-700 hover:underline font-mono text-xs">
                  {t.attestation_uid.slice(0, 12)}… <ExternalLink className="w-3 h-3" />
                </Link>
              </Row>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default TransferDetailsPage;
