import React from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, ShieldAlert } from 'lucide-react';
import { fraudApi } from '../../services/api/tokenestate';
import { useAsync } from '../../hooks/useAsync';
import { Card, CardContent, CardHeader } from '../../components/ui/Card';
import { Badge } from '../../components/ui/Badge';
import { EmptyState } from '../../components/ui/EmptyState';

const SEVERITY = { HIGH: 'red', MEDIUM: 'amber', LOW: 'neutral' } as const;
const DESCRIPTIONS: Record<string, string> = {
  DUPLICATE_SURVEY: 'Same survey number registered more than once in a district',
  REUSED_DOCUMENT: 'Identical document attached to different parcels',
  FORGED_DOCUMENT: 'Forensics flagged a document as tampered or generated',
  RAPID_FLIP: 'Parcel sold repeatedly within 30 days',
  BULK_REGISTRATION: 'One wallet registered many parcels within 24 hours',
  BOUNDARY_OVERLAP: 'Mapped boundary overlaps another parcel',
  AREA_MISMATCH: 'Declared area differs from the mapped boundary',
};

export const FraudDetectionPage: React.FC = () => {
  const { data, loading, error } = useAsync(() => fraudApi.overview(), []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Fraud Intelligence</h1>
        <p className="text-xs text-slate-500 mt-1">Cross-record signals computed from registrations, documents, transfers and parcel geometry.</p>
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <div className="grid sm:grid-cols-3 gap-4">
        <Card className="p-4">
          <p className="text-xs text-slate-500">Signals</p>
          <p className="text-2xl font-bold">{loading ? '…' : data?.total_signals ?? 0}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Flagged properties</p>
          <p className="text-2xl font-bold">{loading ? '…' : data?.flagged_properties ?? 0}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Signal types</p>
          <div className="flex flex-wrap gap-1 mt-1">
            {Object.entries(data?.by_type || {}).map(([k, v]) => (
              <Badge key={k}>
                {k} · {v}
              </Badge>
            ))}
          </div>
        </Card>
      </div>
      <Card>
        <CardHeader title="Signals" subtitle="Highest severity first" />
        <CardContent>
          {!loading && !data?.signals.length ? (
            <EmptyState icon={<ShieldAlert className="w-6 h-6 text-emerald-500" />} title="No fraud signals" description="All checks passed across the registry." />
          ) : (
            <div className="divide-y divide-slate-100">
              {(data?.signals || []).map((s, i) => (
                <div key={i} className="py-3 flex items-start gap-3">
                  <AlertTriangle className={`w-4 h-4 mt-0.5 ${s.severity === 'HIGH' ? 'text-red-600' : s.severity === 'MEDIUM' ? 'text-amber-600' : 'text-slate-400'}`} />
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <Badge variant={SEVERITY[s.severity]}>{s.severity}</Badge>
                      <span className="text-sm font-semibold">{s.type.replace(/_/g, ' ')}</span>
                    </div>
                    <p className="text-sm text-slate-700 mt-1">{s.detail}</p>
                    <p className="text-xs text-slate-400">{DESCRIPTIONS[s.type]}</p>
                    <div className="flex flex-wrap gap-2 mt-1">
                      {s.property_ids.map((pid) => (
                        <Link key={pid} to={`/government/review/${pid}`} className="text-xs text-blue-700 hover:underline font-mono">
                          {pid.slice(0, 8)}
                        </Link>
                      ))}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
};

export default FraudDetectionPage;
