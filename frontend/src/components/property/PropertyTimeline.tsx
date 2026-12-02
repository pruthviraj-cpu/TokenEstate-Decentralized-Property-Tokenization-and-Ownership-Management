import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import type { AuditEvent, AuditVerificationReport } from '../../types';
import { auditService } from '../../services/blockchain/auditService';
import { Card, CardHeader, CardContent } from '../ui/Card';
import { AddressDisplay } from '../ui/AddressDisplay';
import { HashDisplay } from '../ui/HashDisplay';
import { Button } from '../ui/Button';
import {
  ShieldCheck,
  ShieldAlert,
  Layers,
  ArrowRightLeft,
  FileCheck,
  CheckCircle,
  CheckCircle2,
  XCircle,
  RefreshCw,
  ExternalLink,
} from 'lucide-react';

interface PropertyTimelineProps {
  propertyId?: string;
  events: AuditEvent[];
}

export const PropertyTimeline: React.FC<PropertyTimelineProps> = ({
  propertyId,
  events,
}) => {
  const [verification, setVerification] = useState<AuditVerificationReport | null>(null);
  const [isVerifying, setIsVerifying] = useState(false);

  const handleVerifyIntegrity = async () => {
    const targetId = propertyId || events[0]?.propertyId;
    if (!targetId) return;
    setIsVerifying(true);
    try {
      const result = await auditService.verifyPropertyAuditTrail(targetId);
      setVerification(result);
    } finally {
      setIsVerifying(false);
    }
  };

  const getEventIcon = (type: string) => {
    switch (type) {
      case 'PropertyRegistered':
        return <FileCheck className="w-4 h-4 text-blue-600" />;
      case 'PropertyApproved':
      case 'DocumentVerified':
        return <ShieldCheck className="w-4 h-4 text-emerald-600" />;
      case 'NFTMinted':
        return <Layers className="w-4 h-4 text-purple-600" />;
      case 'TransferRequested':
      case 'TransferApproved':
      case 'TransferCompleted':
        return <ArrowRightLeft className="w-4 h-4 text-amber-600" />;
      default:
        return <CheckCircle className="w-4 h-4 text-slate-600" />;
    }
  };

  return (
    <Card>
      <CardHeader
        title="Cadastral Chain of Title & Provenance Timeline"
        subtitle="Cryptographically verified chronology of all registration, certification, minting, and conveyancing events."
        action={
          (propertyId || events[0]?.propertyId) && (
            <Button
              variant="outline"
              size="sm"
              onClick={handleVerifyIntegrity}
              isLoading={isVerifying}
              leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
            >
              Verify Chain & Audit Integrity
            </Button>
          )
        }
      />
      <CardContent className="space-y-6">
        {/* Cryptographic Verification Result Banner */}
        {verification && (
          <div
            className={`p-4 rounded-xl border text-xs space-y-3 ${
              verification.verified
                ? 'bg-emerald-50/70 border-emerald-200 text-emerald-950'
                : 'bg-red-50/70 border-red-200 text-red-950'
            }`}
          >
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-bold text-sm">
                {verification.verified ? (
                  <ShieldCheck className="w-5 h-5 text-emerald-600" />
                ) : (
                  <ShieldAlert className="w-5 h-5 text-red-600" />
                )}
                <span>
                  Audit Verification Status: {verification.status}
                </span>
              </div>
              <span className="font-mono text-[11px] opacity-75">
                Checked {new Date(verification.checkedAt).toLocaleTimeString()}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <div className="p-2.5 bg-white/80 rounded-lg border border-slate-200/70 flex items-center justify-between">
                <span className="font-medium">Event Hash Integrity</span>
                {verification.eventHashesValid ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Valid ({verification.eventCount})
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-red-700 font-semibold">
                    <XCircle className="w-3.5 h-3.5" /> Mismatch
                  </span>
                )}
              </div>

              <div className="p-2.5 bg-white/80 rounded-lg border border-slate-200/70 flex items-center justify-between">
                <span className="font-medium">Ownership Continuity</span>
                {verification.ownershipChainValid ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Intact ({verification.ownershipCount})
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-red-700 font-semibold">
                    <XCircle className="w-3.5 h-3.5" /> Broken
                  </span>
                )}
              </div>

              <div className="p-2.5 bg-white/80 rounded-lg border border-slate-200/70 flex items-center justify-between">
                <span className="font-medium">On-Chain Owner Match</span>
                {verification.onChainOwnerMatches === true ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Matched
                  </span>
                ) : verification.onChainOwnerMatches === false ? (
                  <span className="inline-flex items-center gap-1 text-red-700 font-semibold">
                    <XCircle className="w-3.5 h-3.5" /> Diverged
                  </span>
                ) : (
                  <span className="text-slate-500 font-medium">Local / Mock Ledger</span>
                )}
              </div>
            </div>

            {verification.notes.length > 0 && (
              <ul className="space-y-1 text-[11px] list-disc list-inside opacity-90">
                {verification.notes.map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {events.length === 0 ? (
          <div className="p-8 text-center border border-dashed border-slate-200 rounded-xl text-xs text-slate-500">
            No audit events have been recorded for this parcel yet.
          </div>
        ) : (
          <div className="relative pl-6 space-y-8 before:absolute before:left-2.5 before:top-2 before:bottom-2 before:w-0.5 before:bg-slate-200">
            {events.map((evt) => (
              <div key={evt.id} className="relative group">
                {/* Event node */}
                <div className="absolute -left-[27px] top-0.5 w-6 h-6 rounded-full bg-white border-2 border-slate-300 group-hover:border-slate-800 flex items-center justify-center transition-colors">
                  {getEventIcon(evt.eventType)}
                </div>

                {/* Event content */}
                <div className="bg-slate-50/70 p-4 rounded-xl border border-slate-200/80 transition-colors hover:bg-slate-50">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 text-xs mb-1.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold text-slate-900 text-sm">
                        {evt.eventType.replace(/([A-Z])/g, ' $1').trim()}
                      </span>
                      <span className="text-[11px] bg-slate-200/70 text-slate-700 px-2 py-0.5 rounded font-medium">
                        {evt.role}
                      </span>
                      <span className="font-mono text-[10px] text-slate-400">
                        {evt.id}
                      </span>
                    </div>
                    <span className="text-slate-400 font-mono text-[11px]">
                      {new Date(evt.timestamp).toLocaleString()}
                    </span>
                  </div>

                  <p className="text-xs text-slate-600 leading-relaxed mb-3">
                    {evt.details}
                  </p>

                  {evt.detailsHash && (
                    <div className="mb-2.5 flex items-center gap-2 text-[11px] text-slate-500">
                      <span>Event Digest:</span>
                      <HashDisplay
                        hash={evt.detailsHash}
                        truncateLength={6}
                        showExplorerLink={false}
                      />
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-slate-200/60 text-[11px] text-slate-500">
                    <div className="flex items-center gap-1">
                      <span>Actor:</span>
                      <AddressDisplay
                        address={evt.actorAddress}
                        truncateLength={4}
                        showExplorerLink
                      />
                    </div>
                    <div className="flex items-center gap-1.5">
                      <span>Tx Hash:</span>
                      {evt.txHash ? (
                        <div className="inline-flex items-center gap-1">
                          <HashDisplay hash={evt.txHash} truncateLength={4} />
                          <Link
                            to={`/transactions/${evt.txHash}`}
                            title="Inspect Transaction Receipt"
                            className="text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-0.5 font-medium"
                          >
                            <span>Inspect</span>
                            <ExternalLink className="w-3 h-3" />
                          </Link>
                        </div>
                      ) : (
                        <span>N/A</span>
                      )}
                    </div>
                    <div className="flex items-center justify-between sm:justify-end gap-1">
                      <span className="font-mono">Block #{evt.blockNumber}</span>
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
};
