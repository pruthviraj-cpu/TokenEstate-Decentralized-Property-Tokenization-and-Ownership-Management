import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Download, History, Link2, Server } from 'lucide-react';
import { auditService, labelFor } from '../../services/blockchain/auditService';
import { chainApi, errorMessage, shortHash, type AuditRow } from '../../services/api/tokenestate';
import { useAsync } from '../../hooks/useAsync';
import { Card } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Badge } from '../../components/ui/Badge';
import { Tabs } from '../../components/ui/Tabs';
import { EmptyState } from '../../components/ui/EmptyState';
import { TxLink } from '../../components/common/ChainBits';
import { useToast } from '../../context/ToastContext';

const PAGE_SIZE = 50;

export const AuditEventList: React.FC<{ rows: AuditRow[] }> = ({ rows }) => (
  <div className="divide-y divide-slate-100">
    {rows.map((r) => (
      <div key={r.id} className="py-3 flex flex-col sm:flex-row sm:items-center gap-2">
        <div className="flex items-center gap-2 sm:w-64 shrink-0">
          {r.source === 'chain' ? <Link2 className="w-4 h-4 text-blue-600" /> : <Server className="w-4 h-4 text-slate-500" />}
          <span className="text-sm font-medium text-slate-900">{labelFor(r)}</span>
        </div>
        <div className="flex-1 min-w-0 text-xs text-slate-500 truncate">
          {r.contract && <Badge variant="blue">{r.contract}</Badge>} {r.role && <Badge>{r.role}</Badge>}{' '}
          {r.actor && <span className="font-mono">{shortHash(r.actor, 4)}</span>}{' '}
          {r.property_id && (
            <Link to={`/properties/${r.property_id}`} className="text-blue-700 hover:underline">
              property
            </Link>
          )}{' '}
          <span className="font-mono">{summarize(r.details)}</span>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <TxLink hash={r.tx_hash} />
          <span className="text-xs text-slate-400 w-36 text-right">{r.occurred_at ? new Date(r.occurred_at).toLocaleString() : ''}</span>
        </div>
      </div>
    ))}
  </div>
);

function summarize(details: Record<string, any>): string {
  const keys = Object.keys(details || {}).filter((k) => !['propertyId'].includes(k));
  return keys
    .slice(0, 3)
    .map((k) => {
      const v = String(details[k]);
      return `${k}=${v.length > 14 ? v.slice(0, 10) + '…' : v}`;
    })
    .join(' ');
}

export const AuditTrailPage: React.FC = () => {
  const toast = useToast();
  const [source, setSource] = useState<'all' | 'chain' | 'app'>('all');
  const [action, setAction] = useState('');
  const [page, setPage] = useState(1);
  const { data, loading, error } = useAsync(() => auditService.events({ source, action: action || undefined, page, page_size: PAGE_SIZE }), [source, action, page]);
  const { data: info } = useAsync(() => chainApi.info(), []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Audit Trail</h1>
          <p className="text-xs text-slate-500 mt-1">
            Contract events indexed from chain {info?.chain_id ?? '…'} (block {info?.indexed_block ?? '—'} of {info?.latest_block ?? '—'}
            {info?.indexer_lag ? `, ${info.indexer_lag} behind` : ''}) merged with application actions.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          leftIcon={<Download className="w-4 h-4" />}
          onClick={() => auditService.downloadCsv({ source, action: action || undefined }).catch((e) => toast.error(errorMessage(e)))}
        >
          Export CSV
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <Tabs
          tabs={[
            { id: 'all', label: 'All' },
            { id: 'chain', label: 'On-chain' },
            { id: 'app', label: 'Application' },
          ]}
          activeTab={source}
          onChange={(id) => {
            setSource(id as any);
            setPage(1);
          }}
        />
        <input
          className="h-9 px-3 rounded-lg border border-slate-200 text-sm"
          placeholder="Filter by action (e.g. DealCompleted)"
          value={action}
          onChange={(e) => {
            setAction(e.target.value.trim());
            setPage(1);
          }}
        />
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <Card className="px-4">
        {!loading && data && data.items.length === 0 ? (
          <EmptyState icon={<History className="w-6 h-6 text-slate-400" />} title="No events" description="Nothing matches these filters yet." />
        ) : (
          <AuditEventList rows={data?.items || []} />
        )}
      </Card>
      <div className="flex justify-between">
        <Button variant="outline" size="sm" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>
          Previous
        </Button>
        <span className="text-xs text-slate-500">Page {page}</span>
        <Button variant="outline" size="sm" disabled={!data?.has_more} onClick={() => setPage((p) => p + 1)}>
          Next
        </Button>
      </div>
    </div>
  );
};

export default AuditTrailPage;
