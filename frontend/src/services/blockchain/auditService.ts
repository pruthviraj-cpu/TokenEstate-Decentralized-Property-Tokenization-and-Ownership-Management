/** Audit trail backed by the indexer (`chain` events) and application records (`app`). */
import { auditApi, type AuditQuery, type AuditRow } from '../api/tokenestate';

export const ACTION_LABELS: Record<string, string> = {
  PropertyRegistered: 'Property registered on-chain',
  PropertyStatusChanged: 'Registry status changed',
  OwnershipUpdated: 'Ownership updated',
  DocumentAnchored: 'Document anchored',
  DocumentRevoked: 'Document revoked',
  TitleMinted: 'Title NFT minted',
  TitleConveyed: 'Title NFT conveyed',
  DealOffered: 'Escrow offer',
  DealAccepted: 'Offer accepted',
  DealApproved: 'Transfer approved',
  DealCompleted: 'Transfer completed',
  DealCancelled: 'Transfer cancelled',
  DealLapsed: 'Transfer expired',
  Withdrawn: 'Escrow withdrawal',
  LienRegistered: 'Lien registered',
  LienReleased: 'Lien released',
  CaveatFiled: 'Caveat filed',
  CaveatResolved: 'Caveat resolved',
  Attested: 'EAS attestation',
};

export const labelFor = (row: AuditRow) => ACTION_LABELS[row.action] || row.action.replace(/_/g, ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase());

class AuditService {
  events(params: AuditQuery = {}) {
    return auditApi.events(params);
  }

  byProperty(propertyId: string, pageSize = 100) {
    return auditApi.events({ property_id: propertyId, page_size: pageSize });
  }

  async downloadCsv(params: AuditQuery = {}) {
    const blob = await auditApi.exportCsv(params);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'tokenestate-audit.csv';
    a.click();
    URL.revokeObjectURL(url);
  }
}

export const auditService = new AuditService();
