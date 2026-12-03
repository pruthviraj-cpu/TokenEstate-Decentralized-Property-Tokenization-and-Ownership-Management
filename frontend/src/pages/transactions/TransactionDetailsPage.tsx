import React, { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ExternalLink, Search } from 'lucide-react';
import { chainApi, formatWei } from '../../services/api/tokenestate';
import { useAsync } from '../../hooks/useAsync';
import { Card, CardContent, CardHeader } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { AddressDisplay } from '../../components/ui/AddressDisplay';
import { APP_CONFIG } from '../../constants';

const HASH_RE = /^0x[0-9a-fA-F]{64}$/;

export const TransactionDetailsPage: React.FC = () => {
  const { hash = '' } = useParams<{ hash: string }>();
  const navigate = useNavigate();
  const [input, setInput] = useState(hash);
  const { data: tx, loading, error } = useAsync(() => (HASH_RE.test(hash) ? chainApi.tx(hash) : Promise.resolve(null)), [hash]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Transaction Explorer</h1>
        <p className="text-xs text-slate-500 mt-1">Decoded TokenEstate contract events and attestations for any transaction hash.</p>
      </div>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (HASH_RE.test(input.trim())) navigate(`/transactions/${input.trim()}`);
        }}
      >
        <input className="flex-1 h-10 px-3 rounded-lg border border-slate-200 font-mono text-sm" placeholder="0x… transaction hash" value={input} onChange={(e) => setInput(e.target.value)} />
        <Button type="submit" leftIcon={<Search className="w-4 h-4" />}>
          Look up
        </Button>
      </form>
      {hash && !HASH_RE.test(hash) && <p className="text-sm text-red-600">That is not a valid transaction hash.</p>}
      {loading && hash && <p className="text-sm text-slate-500">Loading…</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {tx && (
        <div className="grid lg:grid-cols-3 gap-6">
          <Card className="lg:col-span-1">
            <CardHeader
              title="Overview"
              action={
                tx.explorer_url ? (
                  <a href={tx.explorer_url} target="_blank" rel="noreferrer" className="text-xs text-blue-700 inline-flex items-center gap-1">
                    Explorer <ExternalLink className="w-3 h-3" />
                  </a>
                ) : null
              }
            />
            <CardContent className="space-y-2 text-sm">
              <p className="font-mono text-xs break-all">{tx.tx_hash}</p>
              <p>
                Status: <Badge variant={tx.status === 'confirmed' || tx.status === 'success' ? 'emerald' : 'red'}>{tx.status}</Badge>
              </p>
              <p>Block: {tx.block_number ?? 'pending'}</p>
              <p>Time: {tx.block_time ? new Date(tx.block_time).toLocaleString() : '—'}</p>
              <div className="flex items-center gap-2">
                From: <AddressDisplay address={tx.from} truncateLength={6} />
              </div>
              {tx.to && (
                <div className="flex items-center gap-2">
                  To: <AddressDisplay address={tx.to} truncateLength={6} />
                </div>
              )}
              <p>
                Value: {formatWei(tx.value_wei)} {APP_CONFIG.network.currencySymbol}
              </p>
              <p>Gas used: {tx.gas_used ?? '—'}</p>
              <p>Chain: {tx.chain_id}</p>
            </CardContent>
          </Card>
          <Card className="lg:col-span-2">
            <CardHeader title={`Events (${tx.events.length})`} subtitle="Decoded with the TokenEstate contract ABIs" />
            <CardContent className="space-y-3">
              {tx.events.map((e) => (
                <div key={e.log_index} className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                  <div className="flex items-center gap-2 mb-2">
                    <Badge variant="blue">{e.contract}</Badge>
                    <span className="font-semibold text-sm">{e.event}</span>
                    <span className="text-xs text-slate-400">log #{e.log_index}</span>
                  </div>
                  <dl className="grid grid-cols-1 sm:grid-cols-[140px_1fr] gap-x-3 gap-y-1 text-xs">
                    {Object.entries(e.args).map(([k, v]) => (
                      <React.Fragment key={k}>
                        <dt className="text-slate-500">{k}</dt>
                        <dd className="font-mono break-all">{String(v)}</dd>
                      </React.Fragment>
                    ))}
                  </dl>
                </div>
              ))}
              {tx.attestations.map((a) => (
                <p key={a.uid} className="text-xs">
                  EAS attestation <span className="font-mono">{a.uid}</span>{' '}
                  {a.url && (
                    <a className="text-blue-700" href={a.url} target="_blank" rel="noreferrer">
                      view on EASScan
                    </a>
                  )}
                </p>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
};

export default TransactionDetailsPage;
