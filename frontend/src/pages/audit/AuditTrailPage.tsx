import React, { useState, useEffect } from 'react';
import { auditService } from '../../services/blockchain/auditService';
import type { AuditEvent, AuditEventType, AuditVerificationReport } from '../../types';
import { DataTable, type Column } from '../../components/ui/DataTable';
import { HashDisplay } from '../../components/ui/HashDisplay';
import { AddressDisplay } from '../../components/ui/AddressDisplay';
import { Button } from '../../components/ui/Button';
import { Tabs } from '../../components/ui/Tabs';
import { Card, CardHeader, CardContent } from '../../components/ui/Card';
import { Input } from '../../components/ui/Input';
import {
  ShieldCheck,
  ShieldAlert,
  RefreshCw,
  Download,
  CheckCircle2,
  XCircle,
  ExternalLink,
  History,
  Layers,
  ArrowRightLeft,
  Activity,
} from 'lucide-react';
import { Link } from 'react-router-dom';

export const AuditTrailPage: React.FC = () => {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [filterType, setFilterType] = useState<string>('ALL');
  const [isLoading, setIsLoading] = useState(false);

  // Live cryptographic verification console state
  const [verifyPropId, setVerifyPropId] = useState<string>('PROP-001');
  const [isVerifying, setIsVerifying] = useState(false);
  const [verificationReport, setVerificationReport] =
    useState<AuditVerificationReport | null>(null);

  const loadData = async () => {
    setIsLoading(true);
    try {
      const fetched = await auditService.fetchEvents();
      setEvents(fetched);
      if (fetched.length > 0 && !verifyPropId) {
        setVerifyPropId(fetched[0].propertyId);
      }
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    return auditService.subscribe(() => {
      setEvents(auditService.getAllEvents());
    });
  }, []);

  const handleVerifyParcel = async () => {
    if (!verifyPropId.trim()) return;
    setIsVerifying(true);
    try {
      const report = await auditService.verifyPropertyAuditTrail(
        verifyPropId.trim(),
      );
      setVerificationReport(report);
    } finally {
      setIsVerifying(false);
    }
  };

  const handleExportJson = () => {
    const blob = new Blob([JSON.stringify(filteredEvents, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `tokenestate-audit-trail-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const filteredEvents = auditService.filterEvents({
    eventType: filterType === 'ALL' ? 'ALL' : (filterType as AuditEventType),
  });

  const uniqueParcels = new Set(events.map((e) => e.propertyId)).size;
  const transferCount = events.filter(
    (e) =>
      e.eventType === 'TransferCompleted' ||
      e.eventType === 'TransferRequested' ||
      e.eventType === 'TransferApproved',
  ).length;
  const latestBlock = events.reduce(
    (max, e) => (e.blockNumber > max ? e.blockNumber : max),
    0,
  );

  const eventTabs = [
    { id: 'ALL', label: 'All Consensus Events', badge: events.length },
    {
      id: 'PropertyRegistered',
      label: 'Registrations',
      badge: events.filter((e) => e.eventType === 'PropertyRegistered').length,
    },
    {
      id: 'DocumentVerified',
      label: 'Document Checks',
      badge: events.filter(
        (e) =>
          e.eventType === 'DocumentVerified' || e.eventType === 'DocumentAdded',
      ).length,
    },
    {
      id: 'PropertyApproved',
      label: 'Registrar Approvals',
      badge: events.filter((e) => e.eventType === 'PropertyApproved').length,
    },
    {
      id: 'NFTMinted',
      label: 'NFT Mints',
      badge: events.filter((e) => e.eventType === 'NFTMinted').length,
    },
    {
      id: 'TransferCompleted',
      label: 'Conveyance',
      badge: events.filter((e) => e.eventType === 'TransferCompleted').length,
    },
  ];

  const columns: Column<AuditEvent>[] = [
    {
      key: 'id',
      header: 'Event ID',
      render: (e) => (
        <span className="font-mono font-bold text-slate-900">{e.id}</span>
      ),
      sortable: true,
      width: '105px',
    },
    {
      key: 'eventType',
      header: 'Event Classification',
      render: (e) => (
        <div>
          <span className="font-semibold text-slate-900 text-xs">
            {e.eventType}
          </span>
          <span className="text-[11px] text-slate-400 block">{e.role}</span>
        </div>
      ),
      sortable: true,
    },
    {
      key: 'propertyId',
      header: 'Parcel ID',
      render: (e) => (
        <Link
          to={`/properties/${e.propertyId}`}
          className="font-mono text-slate-900 font-semibold hover:underline"
        >
          {e.propertyId}
        </Link>
      ),
      sortable: true,
    },
    {
      key: 'details',
      header: 'State Transformation Description',
      render: (e) => (
        <p className="text-xs text-slate-600 line-clamp-1 max-w-xs" title={e.details}>
          {e.details}
        </p>
      ),
    },
    {
      key: 'actorAddress',
      header: 'Actor Wallet',
      render: (e) => (
        <AddressDisplay
          address={e.actorAddress}
          truncateLength={4}
          showExplorerLink
        />
      ),
    },
    {
      key: 'blockNumber',
      header: 'Block Height',
      render: (e) => (
        <span className="font-mono tabular-nums text-slate-700">
          #{e.blockNumber}
        </span>
      ),
      sortable: true,
      align: 'right',
    },
    {
      key: 'txHash',
      header: 'Transaction Receipt',
      render: (e) =>
        e.txHash ? (
          <div className="inline-flex items-center gap-1.5">
            <HashDisplay hash={e.txHash} truncateLength={4} />
            <Link
              to={`/transactions/${e.txHash}`}
              title="Open Transaction Ledger"
              className="text-indigo-600 hover:text-indigo-800"
            >
              <ExternalLink className="w-3.5 h-3.5" />
            </Link>
          </div>
        ) : (
          <span className="text-slate-400 text-xs font-mono">N/A</span>
        ),
    },
    {
      key: 'timestamp',
      header: 'Timestamp',
      render: (e) => (
        <span className="text-slate-400 font-mono text-[11px]">
          {new Date(e.timestamp).toLocaleDateString()}{' '}
          {new Date(e.timestamp).toLocaleTimeString([], {
            hour: '2-digit',
            minute: '2-digit',
          })}
        </span>
      ),
      align: 'right',
    },
  ];

  const distinctPropertyIds = Array.from(new Set(events.map((e) => e.propertyId)));

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
            Immutable Cadastral Audit & Ownership Trail
          </h1>
          <p className="text-xs text-slate-500 mt-1">
            Complete cryptographic audit trail of land registrations, ownership transitions, document hashes, and smart contract events.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={loadData}
            isLoading={isLoading}
            leftIcon={<RefreshCw className="w-4 h-4" />}
          >
            Refresh Ledger
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={handleExportJson}
            leftIcon={<Download className="w-4 h-4" />}
          >
            Export Audit JSON
          </Button>
          <Link to="/admin/fraud-detection">
            <Button
              variant="primary"
              size="sm"
              leftIcon={<ShieldCheck className="w-4 h-4" />}
            >
              Heuristic Fraud Audit
            </Button>
          </Link>
        </div>
      </div>

      {/* KPI Metrics Summary */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card>
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <span className="text-[11px] font-medium text-slate-500 block">
                Total Consensus Events
              </span>
              <span className="text-xl font-bold text-slate-900 font-mono">
                {events.length}
              </span>
            </div>
            <History className="w-5 h-5 text-indigo-600" />
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <span className="text-[11px] font-medium text-slate-500 block">
                Audited Parcels
              </span>
              <span className="text-xl font-bold text-slate-900 font-mono">
                {uniqueParcels}
              </span>
            </div>
            <Layers className="w-5 h-5 text-emerald-600" />
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <span className="text-[11px] font-medium text-slate-500 block">
                Transfer & Escrow Logs
              </span>
              <span className="text-xl font-bold text-slate-900 font-mono">
                {transferCount}
              </span>
            </div>
            <ArrowRightLeft className="w-5 h-5 text-amber-600" />
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4 flex items-center justify-between">
            <div>
              <span className="text-[11px] font-medium text-slate-500 block">
                Latest Indexed Block
              </span>
              <span className="text-xl font-bold text-slate-900 font-mono">
                #{latestBlock.toLocaleString()}
              </span>
            </div>
            <Activity className="w-5 h-5 text-blue-600" />
          </CardContent>
        </Card>
      </div>

      {/* Cryptographic Audit & Ownership Chain Verifier */}
      <Card>
        <CardHeader
          title="Cryptographic Audit & Ownership Chain Verifier"
          subtitle="Recomputes event payload digests, validates previous-owner chain continuity, and cross-checks on-chain state."
        />
        <CardContent className="space-y-4">
          <div className="flex flex-col sm:flex-row gap-2">
            <Input
              placeholder="Enter Parcel ID (e.g. PROP-001 or PROP-...)"
              value={verifyPropId}
              onChange={(e) => setVerifyPropId(e.target.value)}
              className="flex-1 font-mono"
            />
            {distinctPropertyIds.length > 0 && (
              <select
                value={verifyPropId}
                onChange={(e) => setVerifyPropId(e.target.value)}
                aria-label="Select parcel to verify"
                className="px-3 py-2 text-xs rounded-lg border border-slate-200 bg-white text-slate-700 font-mono"
              >
                {distinctPropertyIds.map((pid) => (
                  <option key={pid} value={pid}>
                    {pid}
                  </option>
                ))}
              </select>
            )}
            <Button
              variant="primary"
              size="md"
              onClick={handleVerifyParcel}
              isLoading={isVerifying}
              leftIcon={<ShieldCheck className="w-4 h-4" />}
            >
              Verify Parcel Integrity
            </Button>
          </div>

          {verificationReport && (
            <div
              className={`p-4 rounded-xl border text-xs space-y-3 ${
                verificationReport.verified
                  ? 'bg-emerald-50/70 border-emerald-200 text-emerald-950'
                  : 'bg-red-50/70 border-red-200 text-red-950'
              }`}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 font-bold text-sm">
                  {verificationReport.verified ? (
                    <ShieldCheck className="w-5 h-5 text-emerald-600" />
                  ) : (
                    <ShieldAlert className="w-5 h-5 text-red-600" />
                  )}
                  <span>
                    {verificationReport.propertyId}: {verificationReport.status}
                  </span>
                </div>
                <Link
                  to={`/properties/${verificationReport.propertyId}`}
                  className="text-indigo-700 font-semibold hover:underline"
                >
                  Open Parcel Timeline →
                </Link>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <div className="p-2.5 bg-white rounded-lg border border-slate-200/70 flex items-center justify-between">
                  <span>Event Hash Digests</span>
                  {verificationReport.eventHashesValid ? (
                    <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Valid ({verificationReport.eventCount})
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-red-700 font-semibold">
                      <XCircle className="w-3.5 h-3.5" /> Failed
                    </span>
                  )}
                </div>

                <div className="p-2.5 bg-white rounded-lg border border-slate-200/70 flex items-center justify-between">
                  <span>Ownership Chain Links</span>
                  {verificationReport.ownershipChainValid ? (
                    <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Intact ({verificationReport.ownershipCount})
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-red-700 font-semibold">
                      <XCircle className="w-3.5 h-3.5" /> Broken
                    </span>
                  )}
                </div>

                <div className="p-2.5 bg-white rounded-lg border border-slate-200/70 flex items-center justify-between">
                  <span>On-Chain Owner Check</span>
                  {verificationReport.onChainOwnerMatches === true ? (
                    <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Matched
                    </span>
                  ) : verificationReport.onChainOwnerMatches === false ? (
                    <span className="inline-flex items-center gap-1 text-red-700 font-semibold">
                      <XCircle className="w-3.5 h-3.5" /> Mismatch
                    </span>
                  ) : (
                    <span className="text-slate-500">Mock / Off-Chain</span>
                  )}
                </div>
              </div>

              {verificationReport.notes.length > 0 && (
                <ul className="list-disc list-inside text-[11px] space-y-0.5">
                  {verificationReport.notes.map((n, idx) => (
                    <li key={idx}>{n}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      <div className="border-b border-slate-200 pb-3">
        <Tabs tabs={eventTabs} activeTab={filterType} onChange={setFilterType} />
      </div>

      <DataTable
        columns={columns}
        data={filteredEvents}
        keyExtractor={(e) => e.id}
        searchPlaceholder="Filter events by tx hash, parcel ID, actor..."
        pageSize={10}
      />
    </div>
  );
};
