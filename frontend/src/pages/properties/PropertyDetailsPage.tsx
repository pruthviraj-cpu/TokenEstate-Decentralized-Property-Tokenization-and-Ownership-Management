import React, { useState, useEffect } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { propertyService } from '../../services/blockchain/propertyService';
import { auditService } from '../../services/blockchain/auditService';
import { propertiesApi, type ApiProperty, type AuditRow } from '../../services/api/tokenestate';
import { useAuth } from '../../context/AuthContext';
import { AuditEventList } from '../audit/AuditTrailPage';
import { DocumentsPanel } from '../../components/property/DocumentsPanel';
import { EncumbrancePanel } from '../../components/property/EncumbrancePanel';
import { ListingPanel } from '../../components/property/ListingPanel';
import { EncumbranceBadge, RegistryStatusBadge, TxLink } from '../../components/common/ChainBits';
import { useWallet } from '../../context/WalletContext';
import type { Property } from '../../types';
import { PropertyHeader } from '../../components/property/PropertyHeader';
import { PropertyDetails } from '../../components/property/PropertyDetails';
import { PropertyOwnership } from '../../components/property/PropertyOwnership';
import { Tabs } from '../../components/ui/Tabs';
import { Button } from '../../components/ui/Button';
import { Card, CardHeader, CardContent } from '../../components/ui/Card';
import { HashDisplay } from '../../components/ui/HashDisplay';
import { AddressDisplay } from '../../components/ui/AddressDisplay';
import { ExplorerLink } from '../../components/ui/ExplorerLink';
import { GovernmentApprovalPanel } from '../../components/government/GovernmentApprovalPanel';
import {
  Layers,
  ArrowRightLeft,
  ShieldCheck,
  CheckCircle2,
  FileSearch,
  ExternalLink,
  QrCode,
  AlertTriangle,
} from 'lucide-react';
import { APP_CONFIG } from '../../constants';

export const PropertyDetailsPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { role } = useWallet();
  const { user } = useAuth();
  const [raw, setRaw] = useState<ApiProperty | null>(null);

  const [property, setProperty] = useState<Property | null>(null);
  const [events, setEvents] = useState<AuditRow[]>([]);
  const [activeTab, setActiveTab] = useState('overview');
  const [isLoading, setIsLoading] = useState(true);

  const loadData = async () => {
    if (!id) return;
    setIsLoading(true);
    try {
      const api = await propertiesApi.get(id);
      setRaw(api);
      setProperty(propertyService.mapProperty(api));
      auditService.byProperty(id).then((r) => setEvents(r.items)).catch(() => setEvents([]));
    } catch {
      setProperty(null);
    }
    setIsLoading(false);
  };

  useEffect(() => {
    loadData();
    const unsubProp = propertyService.subscribe(() => {
      const found = propertyService.getSharedProperties().find(p => p.id === id);
      if (found) {
        setProperty(found);
      }
    });
    return () => {
      unsubProp();
    };
  }, [id]);

  if (isLoading) {
    return (
      <div className="p-12 text-center text-xs text-slate-500">
        Loading cadastral ledger record...
      </div>
    );
  }

  if (!property) {
    return (
      <div className="p-12 text-center space-y-4">
        <h2 className="text-lg font-bold text-slate-900">Property Record Not Found</h2>
        <p className="text-xs text-slate-500">
          No cadastral record matching ID "{id}" exists in the current state ledger.
        </p>
        <Link to="/properties">
          <Button variant="primary" size="sm">
            Back to Property Ledger
          </Button>
        </Link>
      </div>
    );
  }

  const isOwner = !!user?.wallet_address && user.wallet_address.toLowerCase() === property.currentOwnerAddress.toLowerCase();
  const isInstitutional = ['officer', 'registrar', 'admin'].includes(user?.role || '');
  const canTokenize = property.status === 'verified' && !property.isTokenized;

  const detailTabs = [
    { id: 'overview', label: 'Cadastral Overview' },
    { id: 'ownership', label: 'Ownership & Title' },
    { id: 'documents', label: `Documents (${raw?.documents.length ?? 0})` },
    { id: 'encumbrance', label: 'Liens & Caveats' },
    { id: 'timeline', label: `Chain of Title (${events.length})` },
    { id: 'verification', label: 'Blockchain Proofs' },
  ];

  return (
    <div className="space-y-6">
      {/* Property Header */}
      <PropertyHeader
        property={property}
        actions={
          <div className="flex items-center gap-2">
            {canTokenize && (
              <Link to={`/tokenization/${property.id}`}>
                <Button variant="primary" size="sm" leftIcon={<Layers className="w-4 h-4" />}>
                  Mint Property NFT
                </Button>
              </Link>
            )}
            {property.isTokenized && (
              <Link to={`/marketplace/${property.id}`}>
                <Button variant="outline" size="sm" leftIcon={<ArrowRightLeft className="w-4 h-4" />}>
                  Transfer / Purchase
                </Button>
              </Link>
            )}
            <Link to={`/verify/${property.id}`}>
              <Button variant="ghost" size="sm" leftIcon={<QrCode className="w-4 h-4" />}>
                Public record &amp; QR
              </Button>
            </Link>
          </div>
        }
      />

      {/* Officer Adjudication Panel (Shown when role is officer or pending verification) */}
      {raw && (
        <div className="flex flex-wrap items-center gap-2">
          <RegistryStatusBadge status={raw.registration_status} />
          <EncumbranceBadge value={raw.encumbrance} />
          {raw.ulpin && <span className="text-xs text-slate-500">ULPIN {raw.ulpin}</span>}
          {(raw.geo_flags || []).map((f, i) => (
            <span key={i} className="text-xs text-amber-700 inline-flex items-center gap-1">
              <AlertTriangle className="w-3 h-3" /> {f.detail}
            </span>
          ))}
        </div>
      )}

      {isInstitutional && raw && ['REGISTERED', 'PENDING_BLOCKCHAIN'].includes(raw.registration_status) && (
        <GovernmentApprovalPanel
          property={property}
          onApproveSuccess={loadData}
          onRejectSuccess={loadData}
        />
      )}

      {/* Tabs */}
      <Tabs
        tabs={detailTabs}
        activeTab={activeTab}
        onChange={setActiveTab}
        variant="underline"
      />

      {/* Tab Panels */}
      {activeTab === 'overview' && <PropertyDetails property={property} />}

      {activeTab === 'ownership' && (
        <div className="space-y-6">
          {isOwner && raw && <ListingPanel property={raw} onChange={loadData} />}
          <PropertyOwnership property={property} />
        </div>
      )}

      {activeTab === 'documents' && (
        <DocumentsPanel
          propertyId={property.id}
          documents={raw?.documents || []}
          canUpload={isOwner || isInstitutional}
          canReview={isInstitutional}
          onChange={loadData}
        />
      )}

      {activeTab === 'encumbrance' && <EncumbrancePanel propertyId={property.id} onChange={loadData} />}

      {activeTab === 'timeline' && (
        <Card className="px-4">
          {events.length === 0 ? <p className="py-6 text-sm text-slate-500">No recorded events yet.</p> : <AuditEventList rows={events} />}
        </Card>
      )}

      {activeTab === 'verification' && (
        <div className="space-y-6">
          <Card>
            <CardHeader
              title="Cryptographic State Verification"
              subtitle="Hashes the registry contract holds for this parcel; the public verification page re-checks them live."
            />
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div className="p-4 bg-slate-50 rounded-xl border border-slate-200 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900">Smart Contract Ledger</span>
                    <span className="text-emerald-700 font-medium flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Synchronized
                    </span>
                  </div>
                  <div className="space-y-1.5 font-mono text-[11px] pt-2 border-t border-slate-200">
                    <div className="flex justify-between">
                      <span className="text-slate-400">LandRegistry Contract:</span>
                      <AddressDisplay address={APP_CONFIG.contracts.landRegistry} truncateLength={4} />
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Property Token Contract:</span>
                      <AddressDisplay address={APP_CONFIG.contracts.propertyNFT} truncateLength={4} />
                    </div>
                  </div>
                </div>

                <div className="p-4 bg-slate-50 rounded-xl border border-slate-200 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900">Document Cryptography</span>
                    <span className="text-blue-700 font-medium flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Keccak-256 anchored
                    </span>
                  </div>
                  <div className="space-y-1.5 font-mono text-[11px] pt-2 border-t border-slate-200">
                    <div className="flex justify-between">
                      <span className="text-slate-400">Metadata hash:</span>
                      <HashDisplay hash={raw?.metadata_hash || ''} truncateLength={4} />
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Registry key:</span>
                      <HashDisplay hash={raw?.blockchain_property_id || ''} truncateLength={4} />
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Registration tx:</span>
                      <TxLink hash={raw?.transaction_hash} />
                    </div>
                    {raw?.boundary_hash && (
                      <div className="flex justify-between">
                        <span className="text-slate-400">Boundary hash:</span>
                        <HashDisplay hash={raw.boundary_hash} truncateLength={4} />
                      </div>
                    )}
                    {raw?.attestation_uid && (
                      <div className="flex justify-between">
                        <span className="text-slate-400">EAS attestation:</span>
                        <HashDisplay hash={raw.attestation_uid} truncateLength={4} />
                      </div>
                    )}
                  </div>
                </div>
              </div>

              <div className="pt-2 flex justify-end">
                <Link to="/verification/document">
                  <Button variant="outline" size="sm" leftIcon={<FileSearch className="w-4 h-4" />}>
                    Upload Deed for SHA-256 Tamper Audit
                  </Button>
                </Link>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
};
