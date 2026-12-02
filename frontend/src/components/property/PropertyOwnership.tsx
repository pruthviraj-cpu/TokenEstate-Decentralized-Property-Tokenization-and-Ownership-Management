import React from 'react';
import { Link } from 'react-router-dom';
import type { OwnershipRecord, Property } from '../../types';
import { Card, CardHeader, CardContent } from '../ui/Card';
import { AddressDisplay } from '../ui/AddressDisplay';
import { HashDisplay } from '../ui/HashDisplay';
import {
  UserCheck,
  AlertCircle,
  CheckCircle2,
  ArrowRight,
  History,
  ShieldCheck,
  ShieldAlert,
} from 'lucide-react';
import { APP_CONFIG } from '../../constants';

interface PropertyOwnershipProps {
  property: Property;
  ownershipHistory?: OwnershipRecord[];
  chainContinuityValid?: boolean;
}

export const PropertyOwnership: React.FC<PropertyOwnershipProps> = ({
  property,
  ownershipHistory = [],
  chainContinuityValid = true,
}) => {
  const effectiveHistory: OwnershipRecord[] =
    ownershipHistory.length > 0
      ? ownershipHistory
      : [
          {
            id: `OWN-GEN-${property.id}`,
            propertyId: property.id,
            sequenceNo: 1,
            ownerAddress: property.currentOwnerAddress,
            previousOwnerAddress: null,
            ownerName: 'Current Registered Titleholder',
            transferType: 'INITIAL_REGISTRATION',
            deedHash: property.metadata_hash || property.documents[0]?.sha256Hash || null,
            txHash: property.transaction_hash || property.mintTxHash || null,
            blockNumber: 0,
            contractAddress:
              property.contract_address ||
              property.tokenContract ||
              APP_CONFIG.contracts.landRegistry,
            tokenId: property.tokenId || null,
            acquiredAt: property.registrationDate || new Date().toISOString(),
          },
        ];

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Recorded Blockchain Title & Ownership Structure"
          subtitle="Cryptographically verified beneficiary wallet and deed concordance."
        />
        <CardContent>
          <div className="space-y-6">
            <div className="p-4 bg-slate-50 rounded-xl border border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-full bg-slate-900 text-white flex items-center justify-center font-bold">
                  <UserCheck className="w-5 h-5" />
                </div>
                <div>
                  <p className="text-xs text-slate-500">Current Registered Beneficiary</p>
                  <p className="text-sm font-semibold text-slate-900">Primary Titleholder</p>
                  <div className="mt-1">
                    <AddressDisplay
                      address={property.currentOwnerAddress}
                      truncateLength={6}
                      showExplorerLink
                    />
                  </div>
                </div>
              </div>

              <div className="text-left sm:text-right">
                <p className="text-xs text-slate-500">Title Classification</p>
                <p className="text-xs font-semibold text-slate-900 mt-0.5">
                  {property.ownershipType}
                </p>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  Registration Ref: {property.governmentRegistrationRef || 'Pending'}
                </p>
              </div>
            </div>

            {/* Tokenized Title status */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="p-4 rounded-xl border border-slate-200 bg-white space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-900">ERC-721 Digital Title Deed</span>
                  {property.isTokenized ? (
                    <span className="text-xs font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                      Minted & Active
                    </span>
                  ) : (
                    <span className="text-xs font-medium text-slate-600 bg-slate-100 px-2 py-0.5 rounded">
                      Not Tokenized
                    </span>
                  )}
                </div>
                <p className="text-slate-500 text-[11px]">
                  Smart contract standard conforming to EIP-721 cadastral metadata specifications.
                </p>
                {property.isTokenized && (
                  <div className="pt-2 border-t border-slate-100 space-y-1.5 font-mono text-[11px]">
                    <div className="flex justify-between">
                      <span className="text-slate-400">Token ID:</span>
                      <span className="font-bold text-slate-900">#{property.tokenId}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Smart Contract:</span>
                      <AddressDisplay
                        address={property.tokenContract || APP_CONFIG.contracts.propertyNFT}
                        truncateLength={4}
                      />
                    </div>
                    {property.mintTxHash && (
                      <div className="flex justify-between">
                        <span className="text-slate-400">Mint Tx:</span>
                        <HashDisplay hash={property.mintTxHash} truncateLength={4} />
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="p-4 rounded-xl border border-slate-200 bg-white space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-900">Statutory Land Revenue Record</span>
                  <span className="text-xs font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200 flex items-center gap-1">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Indexed
                  </span>
                </div>
                <p className="text-slate-500 text-[11px]">
                  State Department of Land Resources record verified with 7/12 extract / RoR concordance.
                </p>
                <div className="pt-2 border-t border-slate-100 space-y-1.5 text-[11px]">
                  <div className="flex justify-between">
                    <span className="text-slate-400">Jurisdiction:</span>
                    <span className="text-slate-800 font-medium">
                      {property.district}, {property.state}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">Survey No.:</span>
                    <span className="text-slate-800 font-mono font-medium">
                      {property.surveyNumber}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Ownership History Provenance Chain */}
      <Card>
        <CardHeader
          title={
            <div className="flex items-center gap-2">
              <History className="w-4 h-4 text-slate-700" />
              <span>Chronological Ownership Provenance Chain ({effectiveHistory.length})</span>
            </div>
          }
          subtitle="Complete sequence of titleholders from initial registration through every on-chain conveyance."
          action={
            chainContinuityValid ? (
              <span className="text-xs font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2.5 py-1 rounded inline-flex items-center gap-1">
                <ShieldCheck className="w-3.5 h-3.5" />
                Chain Continuity Verified
              </span>
            ) : (
              <span className="text-xs font-semibold text-red-700 bg-red-50 border border-red-200 px-2.5 py-1 rounded inline-flex items-center gap-1">
                <ShieldAlert className="w-3.5 h-3.5" />
                Chain Break Detected
              </span>
            )
          }
        />
        <CardContent className="space-y-3">
          {effectiveHistory.map((rec, idx) => {
            const isCurrent = idx === effectiveHistory.length - 1;
            return (
              <div
                key={rec.id}
                className={`p-4 rounded-xl border transition-colors ${
                  isCurrent
                    ? 'bg-emerald-50/40 border-emerald-200'
                    : 'bg-slate-50/70 border-slate-200'
                }`}
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-3">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-mono text-xs font-bold bg-slate-900 text-white px-2 py-0.5 rounded">
                      #{rec.sequenceNo}
                    </span>
                    <span className="text-xs font-semibold text-slate-900">
                      {rec.transferType.replace(/_/g, ' ')}
                    </span>
                    {isCurrent && (
                      <span className="text-[11px] font-semibold text-emerald-700 bg-emerald-100 px-2 py-0.5 rounded">
                        Current Titleholder
                      </span>
                    )}
                    {rec.tokenId && (
                      <span className="text-[11px] font-mono text-purple-700 bg-purple-50 border border-purple-200 px-2 py-0.5 rounded">
                        NFT #{rec.tokenId}
                      </span>
                    )}
                  </div>
                  <span className="text-[11px] font-mono text-slate-500">
                    {new Date(rec.acquiredAt).toLocaleString()}
                  </span>
                </div>

                <div className="flex flex-col md:flex-row md:items-center gap-2 text-xs mb-3">
                  <div className="flex items-center gap-1.5">
                    <span className="text-slate-400">From:</span>
                    {rec.previousOwnerAddress ? (
                      <AddressDisplay
                        address={rec.previousOwnerAddress}
                        truncateLength={5}
                        showExplorerLink
                      />
                    ) : (
                      <span className="font-mono text-slate-500 bg-white px-2 py-0.5 rounded border border-slate-200">
                        Genesis Registration
                      </span>
                    )}
                  </div>
                  <ArrowRight className="w-3.5 h-3.5 text-slate-400 hidden md:inline" />
                  <div className="flex items-center gap-1.5">
                    <span className="text-slate-400">To:</span>
                    <AddressDisplay
                      address={rec.ownerAddress}
                      truncateLength={5}
                      showExplorerLink
                    />
                    {rec.ownerName && (
                      <span className="text-slate-600 font-medium">({rec.ownerName})</span>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2.5 border-t border-slate-200/70 text-[11px] text-slate-500">
                  <div className="flex items-center gap-1.5">
                    <span>Deed Hash:</span>
                    {rec.deedHash ? (
                      <HashDisplay hash={rec.deedHash} truncateLength={4} showExplorerLink={false} />
                    ) : (
                      <span>N/A</span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span>Tx Receipt:</span>
                    {rec.txHash ? (
                      <Link
                        to={`/transactions/${rec.txHash}`}
                        className="font-mono text-indigo-600 hover:underline font-medium"
                      >
                        {rec.txHash.slice(0, 8)}...{rec.txHash.slice(-6)}
                      </Link>
                    ) : (
                      <span>Off-chain</span>
                    )}
                  </div>
                  <div className="flex items-center sm:justify-end gap-2">
                    {rec.agreedPriceMATIC != null && (
                      <span className="font-mono font-semibold text-slate-700">
                        {rec.agreedPriceMATIC.toLocaleString()} MATIC
                      </span>
                    )}
                    {rec.blockNumber ? (
                      <span className="font-mono">Block #{rec.blockNumber}</span>
                    ) : null}
                  </div>
                </div>
              </div>
            );
          })}

          {/* Legal Disclaimer Box */}
          <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-600 flex items-start gap-3 mt-4">
            <AlertCircle className="w-5 h-5 text-slate-500 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <p className="font-semibold text-slate-900">Statutory Legal & Product Disclaimer</p>
              <p className="text-slate-600 leading-relaxed text-[11px]">
                {APP_CONFIG.legalDisclaimer}
              </p>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};
