import React, { useState } from 'react';
import { CheckCircle2, ExternalLink, FileText, ShieldAlert, Upload } from 'lucide-react';
import { Card, CardContent, CardHeader } from '../ui/Card';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { TxLink } from '../common/ChainBits';
import { useToast } from '../../context/ToastContext';
import { DOC_TYPE_LABELS, errorMessage, propertiesApi, shortHash, type ApiDocument, type DocType } from '../../services/api/tokenestate';
import { APP_CONFIG } from '../../constants';

const STATUS_VARIANT = { PENDING_REVIEW: 'amber', FRAUD_DETECTED: 'red', VERIFIED: 'emerald', REJECTED: 'red', REVOKED: 'neutral' } as const;
const MAX_MB = 20;

/** Forensic summary from the 3-layer pipeline (metadata, ELA/visual, OCR consistency). */
export const ForensicReportCard: React.FC<{ report: Record<string, any> | null; risk: number | null }> = ({ report, risk }) => {
  if (!report) return null;
  const checks: Array<{ name?: string; check?: string; passed?: boolean; status?: string; detail?: string; message?: string }> =
    report.checks || report.forensic_checks || [];
  return (
    <div className="mt-2 p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs space-y-1">
      <div className="flex items-center gap-2">
        {risk !== null && risk >= 50 ? <ShieldAlert className="w-4 h-4 text-red-600" /> : <CheckCircle2 className="w-4 h-4 text-emerald-600" />}
        <span className="font-semibold">Forensic risk score: {risk ?? '—'}/100</span>
        {report.verdict && <Badge>{String(report.verdict)}</Badge>}
      </div>
      {checks.slice(0, 6).map((c, i) => (
        <p key={i} className={c.passed === false || c.status === 'FAIL' ? 'text-red-700' : 'text-slate-600'}>
          • {c.name || c.check}: {c.detail || c.message || (c.passed === false ? 'failed' : 'passed')}
        </p>
      ))}
      {report.summary && <p className="text-slate-600">{String(report.summary)}</p>}
    </div>
  );
};

export const DocumentsPanel: React.FC<{
  propertyId: string;
  documents: ApiDocument[];
  canUpload: boolean;
  canReview: boolean;
  onChange: () => void;
}> = ({ propertyId, documents, canUpload, canReview, onChange }) => {
  const toast = useToast();
  const [docType, setDocType] = useState<DocType>('DEED');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  const upload = async () => {
    if (!file) return;
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) return toast.error('Only PDF documents are accepted.');
    if (file.size > MAX_MB * 1024 * 1024) return toast.error(`Files must be under ${MAX_MB} MB.`);
    setBusy('upload');
    try {
      const doc = await propertiesApi.uploadDocument(propertyId, docType, file);
      if (doc.status === 'FRAUD_DETECTED') toast.warning('Forensics flagged this document. An officer will review it.', 'Uploaded with warnings');
      else toast.success('Document uploaded and queued for officer review.');
      setFile(null);
      setExpanded(doc.id);
      onChange();
    } catch (e) {
      toast.error(errorMessage(e), 'Upload failed');
    } finally {
      setBusy(null);
    }
  };

  const review = async (doc: ApiDocument, action: 'approve' | 'reject' | 'revoke') => {
    const text =
      action === 'approve'
        ? window.prompt('Review notes (optional):', 'Matches revenue records') ?? undefined
        : window.prompt(action === 'reject' ? 'Reason for rejection:' : 'Reason for revocation:') ?? undefined;
    if (action !== 'approve' && !text) return;
    setBusy(`${action}-${doc.id}`);
    try {
      await propertiesApi.reviewDocument(propertyId, doc.id, action, text);
      toast.success(action === 'approve' ? 'Document anchored on-chain' : `Document ${action}ed`);
      onChange();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card>
      <CardHeader title="Title documents" subtitle="Each file is forensically checked, pinned to IPFS and, once an officer approves it, anchored by hash on-chain." />
      <CardContent className="space-y-4">
        {canUpload && (
          <div className="flex flex-col md:flex-row gap-2 p-3 rounded-lg border border-dashed border-slate-300 bg-slate-50">
            <select className="h-9 px-2 rounded-lg border border-slate-200 text-sm" value={docType} onChange={(e) => setDocType(e.target.value as DocType)}>
              {Object.entries(DOC_TYPE_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <input type="file" accept="application/pdf" className="flex-1 text-sm" onChange={(e) => setFile(e.target.files?.[0] || null)} />
            <Button size="sm" leftIcon={<Upload className="w-4 h-4" />} disabled={!file} isLoading={busy === 'upload'} onClick={upload}>
              Upload &amp; analyse
            </Button>
          </div>
        )}
        {documents.length === 0 && <p className="text-sm text-slate-500">No documents yet. A sale deed and a 7/12 extract are required before tokenization.</p>}
        {documents.map((d) => (
          <div key={d.id} className="p-3 rounded-lg border border-slate-200">
            <div className="flex flex-col md:flex-row md:items-center gap-2">
              <div className="flex items-center gap-2 flex-1 min-w-0">
                <FileText className="w-4 h-4 text-slate-500 shrink-0" />
                <span className="font-medium text-sm truncate">{DOC_TYPE_LABELS[d.doc_type]}</span>
                <span className="text-xs text-slate-400 truncate">{d.file_name}</span>
                <Badge variant={STATUS_VARIANT[d.status]}>{d.status.replace('_', ' ')}</Badge>
              </div>
              <div className="flex items-center gap-3 text-xs">
                <span className="font-mono text-slate-500" title={d.keccak256_hash}>
                  {shortHash(d.keccak256_hash)}
                </span>
                <TxLink hash={d.anchored_tx_hash} />
                {d.ipfs_cid && !d.is_mock_cid && (
                  <a href={`${APP_CONFIG.ipfsGateway}/${d.ipfs_cid}`} target="_blank" rel="noreferrer" className="text-blue-700 inline-flex items-center gap-1">
                    IPFS <ExternalLink className="w-3 h-3" />
                  </a>
                )}
                <button className="text-slate-500 hover:text-slate-900" onClick={() => setExpanded(expanded === d.id ? null : d.id)}>
                  {expanded === d.id ? 'Hide report' : 'Report'}
                </button>
              </div>
            </div>
            {expanded === d.id && <ForensicReportCard report={d.fraud_report} risk={d.risk_score} />}
            {d.review_notes && <p className="text-xs text-slate-500 mt-1">Officer: {d.review_notes}</p>}
            {canReview && (
              <div className="flex gap-2 mt-2">
                {d.status === 'PENDING_REVIEW' && (
                  <Button size="sm" variant="success" isLoading={busy === `approve-${d.id}`} onClick={() => review(d, 'approve')}>
                    Approve &amp; anchor
                  </Button>
                )}
                {(d.status === 'PENDING_REVIEW' || d.status === 'FRAUD_DETECTED') && (
                  <Button size="sm" variant="danger" isLoading={busy === `reject-${d.id}`} onClick={() => review(d, 'reject')}>
                    Reject
                  </Button>
                )}
                {d.status === 'VERIFIED' && (
                  <Button size="sm" variant="outline" isLoading={busy === `revoke-${d.id}`} onClick={() => review(d, 'revoke')}>
                    Revoke
                  </Button>
                )}
              </div>
            )}
          </div>
        ))}
      </CardContent>
    </Card>
  );
};
