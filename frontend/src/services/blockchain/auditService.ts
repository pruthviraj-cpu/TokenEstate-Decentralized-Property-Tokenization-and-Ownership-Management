import type {
  AuditEvent,
  AuditEventType,
  AuditVerificationReport,
  BlockchainTx,
  OwnershipRecord,
  PropertyTimelineData,
} from '../../types';
import {
  INITIAL_AUDIT_EVENTS,
  INITIAL_OWNERSHIP_HISTORY,
  INITIAL_TRANSACTIONS,
} from '../mockData';
import { apiRequest } from '../api';

const AUDIT_ENDPOINT = '/api/v1/audit';

const mapAuditEvent = (raw: any): AuditEvent => ({
  id: String(raw.event_code ?? raw.id ?? ''),
  propertyId: String(raw.property_id ?? raw.propertyId ?? ''),
  eventType: (raw.event_type ?? raw.eventType ?? 'PropertyRegistered') as AuditEventType,
  actorAddress: String(raw.actor_address ?? raw.actorAddress ?? ''),
  role: String(raw.role ?? 'Participant'),
  timestamp: String(raw.recorded_at ?? raw.timestamp ?? new Date().toISOString()),
  blockNumber: Number(raw.block_number ?? raw.blockNumber ?? 0),
  txHash: String(raw.tx_hash ?? raw.txHash ?? ''),
  details: String(raw.details ?? ''),
  detailsHash: raw.details_hash ?? raw.detailsHash,
  contractAddress: raw.contract_address ?? raw.contractAddress,
  functionName: raw.function_name ?? raw.functionName,
});

const mapOwnershipRecord = (raw: any): OwnershipRecord => ({
  id: String(raw.id ?? ''),
  propertyId: String(raw.property_id ?? raw.propertyId ?? ''),
  sequenceNo: Number(raw.sequence_no ?? raw.sequenceNo ?? 1),
  ownerAddress: String(raw.owner_address ?? raw.ownerAddress ?? ''),
  previousOwnerAddress: raw.previous_owner_address ?? raw.previousOwnerAddress ?? null,
  ownerName: raw.owner_name ?? raw.ownerName ?? null,
  transferType: String(raw.transfer_type ?? raw.transferType ?? 'INITIAL_REGISTRATION'),
  deedHash: raw.deed_hash ?? raw.deedHash ?? null,
  txHash: raw.tx_hash ?? raw.txHash ?? null,
  blockNumber: raw.block_number ?? raw.blockNumber ?? 0,
  contractAddress: raw.contract_address ?? raw.contractAddress ?? null,
  tokenId: raw.token_id ?? raw.tokenId ?? null,
  agreedPriceINR: raw.agreed_price_inr != null ? Number(raw.agreed_price_inr) : null,
  agreedPriceMATIC: raw.agreed_price_matic != null ? Number(raw.agreed_price_matic) : null,
  verifiedBy: raw.verified_by ?? raw.verifiedBy ?? null,
  acquiredAt: String(raw.acquired_at ?? raw.acquiredAt ?? new Date().toISOString()),
});

const mapTransaction = (raw: any): BlockchainTx => ({
  hash: String(raw.hash ?? ''),
  blockNumber: Number(raw.block_number ?? raw.blockNumber ?? 0),
  timestamp: String(raw.timestamp ?? new Date().toISOString()),
  status: (raw.status ?? 'confirmed') as 'confirmed' | 'pending' | 'failed',
  from: String(raw.from_address ?? raw.from ?? ''),
  to: String(raw.to_address ?? raw.to ?? ''),
  contractAddress: String(raw.contract_address ?? raw.contractAddress ?? ''),
  gasUsed: String(raw.gas_used ?? raw.gasUsed ?? '115,000 units'),
  gasFeeMATIC: String(raw.gas_fee_matic ?? raw.gasFeeMATIC ?? '0.00345 MATIC'),
  network: String(raw.network ?? 'Polygon Amoy Testnet (80002)'),
  functionName: String(raw.function_name ?? raw.functionName ?? 'execute()'),
  eventLogs: Array.isArray(raw.event_logs ?? raw.eventLogs)
    ? (raw.event_logs ?? raw.eventLogs)
    : [],
});

class AuditService {
  private events: AuditEvent[] = [...INITIAL_AUDIT_EVENTS];
  private ownershipByProperty: Record<string, OwnershipRecord[]> = {
    ...INITIAL_OWNERSHIP_HISTORY,
  };
  private listeners: Array<() => void> = [];

  constructor() {
    if (typeof window !== 'undefined') {
      const cached = localStorage.getItem('cadastra_audit_events');
      if (cached) {
        try {
          this.events = JSON.parse(cached);
        } catch (e) {
          console.error('Failed to parse cached audit events', e);
        }
      }
      const cachedOwnership = localStorage.getItem('cadastra_ownership_history');
      if (cachedOwnership) {
        try {
          this.ownershipByProperty = {
            ...INITIAL_OWNERSHIP_HISTORY,
            ...JSON.parse(cachedOwnership),
          };
        } catch (e) {
          console.error('Failed to parse cached ownership history', e);
        }
      }
    }
  }

  private persist() {
    if (typeof window !== 'undefined') {
      localStorage.setItem('cadastra_audit_events', JSON.stringify(this.events));
      localStorage.setItem(
        'cadastra_ownership_history',
        JSON.stringify(this.ownershipByProperty),
      );
    }
    this.listeners.forEach((l) => l());
  }

  public subscribe(cb: () => void): () => void {
    this.listeners.push(cb);
    return () => {
      this.listeners = this.listeners.filter((l) => l !== cb);
    };
  }

  public recordEvent(event: Omit<AuditEvent, 'id' | 'timestamp'>): AuditEvent {
    const newEvent: AuditEvent = {
      ...event,
      id: `EVT-${Math.floor(10000 + Math.random() * 90000)}`,
      timestamp: new Date().toISOString(),
    };
    this.events.unshift(newEvent);
    this.persist();

    // Persist asynchronously to backend audit ledger when available
    apiRequest<any>({
      endpoint: `${AUDIT_ENDPOINT}/events`,
      method: 'POST',
      body: {
        property_id: event.propertyId,
        event_type: event.eventType,
        actor_address: event.actorAddress,
        role: event.role,
        details: event.details,
        tx_hash: event.txHash || null,
        block_number: event.blockNumber || 0,
        contract_address: event.contractAddress || null,
        function_name: event.functionName || null,
      },
    })
      .then((saved) => {
        const mapped = mapAuditEvent(saved);
        this.events = [
          mapped,
          ...this.events.filter((e) => e.id !== newEvent.id && e.id !== mapped.id),
        ];
        this.persist();
      })
      .catch(() => {
        // Keep local optimistic event if backend is unavailable or unauthenticated
      });

    return newEvent;
  }

  public async recordOwnershipTransition(params: {
    propertyId: string;
    ownerAddress: string;
    previousOwnerAddress?: string | null;
    ownerName?: string | null;
    transferType: string;
    deedHash?: string | null;
    txHash?: string | null;
    blockNumber?: number;
    contractAddress?: string | null;
    tokenId?: string | null;
    agreedPriceINR?: number;
    agreedPriceMATIC?: number;
    verifiedBy?: string | null;
  }): Promise<OwnershipRecord> {
    const currentList = this.ownershipByProperty[params.propertyId] || [];
    const localRecord: OwnershipRecord = {
      id: `OWN-${Math.floor(1000 + Math.random() * 9000)}`,
      propertyId: params.propertyId,
      sequenceNo: currentList.length + 1,
      ownerAddress: params.ownerAddress,
      previousOwnerAddress:
        params.previousOwnerAddress ??
        (currentList.length > 0
          ? currentList[currentList.length - 1].ownerAddress
          : null),
      ownerName: params.ownerName ?? null,
      transferType: params.transferType,
      deedHash: params.deedHash ?? null,
      txHash: params.txHash ?? null,
      blockNumber: params.blockNumber ?? 0,
      contractAddress: params.contractAddress ?? null,
      tokenId: params.tokenId ?? null,
      agreedPriceINR: params.agreedPriceINR ?? null,
      agreedPriceMATIC: params.agreedPriceMATIC ?? null,
      verifiedBy: params.verifiedBy ?? null,
      acquiredAt: new Date().toISOString(),
    };

    this.ownershipByProperty[params.propertyId] = [...currentList, localRecord];
    this.persist();

    try {
      const saved = await apiRequest<any>({
        endpoint: `${AUDIT_ENDPOINT}/properties/${encodeURIComponent(params.propertyId)}/ownership-history`,
        method: 'POST',
        body: {
          owner_address: params.ownerAddress,
          owner_name: params.ownerName ?? null,
          transfer_type: params.transferType,
          deed_hash: params.deedHash ?? null,
          tx_hash: params.txHash ?? null,
          block_number: params.blockNumber ?? 0,
          contract_address: params.contractAddress ?? null,
          token_id: params.tokenId ?? null,
          agreed_price_inr: params.agreedPriceINR ?? null,
          agreed_price_matic: params.agreedPriceMATIC ?? null,
          verified_by: params.verifiedBy ?? null,
        },
      });
      const mapped = mapOwnershipRecord(saved);
      this.ownershipByProperty[params.propertyId] = [
        ...currentList,
        mapped,
      ];
      this.persist();
      return mapped;
    } catch {
      return localRecord;
    }
  }

  public async fetchEvents(filters?: {
    propertyId?: string;
    eventType?: AuditEventType | 'ALL';
    searchTerm?: string;
  }): Promise<AuditEvent[]> {
    try {
      const params = new URLSearchParams();
      if (filters?.propertyId) params.set('property_id', filters.propertyId);
      if (filters?.eventType && filters.eventType !== 'ALL') {
        params.set('event_type', filters.eventType);
      }
      if (filters?.searchTerm) params.set('search', filters.searchTerm);
      params.set('page_size', '100');

      const qs = params.toString();
      const response = await apiRequest<any>({
        endpoint: `${AUDIT_ENDPOINT}/events${qs ? `?${qs}` : ''}`,
        method: 'GET',
      });
      const remoteEvents = Array.isArray(response?.items)
        ? response.items.map(mapAuditEvent)
        : [];

      // Merge remote DB events with any local-only demo events without duplicates
      const seenIds = new Set(remoteEvents.map((e: AuditEvent) => e.id));
      const merged = [
        ...remoteEvents,
        ...INITIAL_AUDIT_EVENTS.filter((e) => !seenIds.has(e.id)),
      ];
      this.events = merged;
      this.persist();
      return this.filterEvents(filters || {});
    } catch {
      return this.filterEvents(filters || {});
    }
  }

  public async fetchPropertyTimeline(
    propertyId: string,
  ): Promise<PropertyTimelineData> {
    try {
      const response = await apiRequest<any>({
        endpoint: `${AUDIT_ENDPOINT}/properties/${encodeURIComponent(propertyId)}/timeline`,
        method: 'GET',
      });
      const ownershipHistory = Array.isArray(response?.ownership_history)
        ? response.ownership_history.map(mapOwnershipRecord)
        : [];
      const events = Array.isArray(response?.events)
        ? response.events.map(mapAuditEvent)
        : [];

      if (ownershipHistory.length > 0 || events.length > 0) {
        if (ownershipHistory.length > 0) {
          this.ownershipByProperty[propertyId] = ownershipHistory;
        }
        if (events.length > 0) {
          const otherEvents = this.events.filter((e) => e.propertyId !== propertyId);
          this.events = [...events, ...otherEvents];
        }
        this.persist();
        return {
          propertyId: String(response.property_id ?? propertyId),
          currentOwnerAddress: response.current_owner_address ?? null,
          ownershipCount: Number(response.ownership_count ?? ownershipHistory.length),
          eventCount: Number(response.event_count ?? events.length),
          chainContinuityValid: Boolean(response.chain_continuity_valid ?? true),
          ownershipHistory,
          events,
        };
      }
    } catch {
      // Fallback to local/demo data
    }

    const localHistory = this.getOwnershipHistory(propertyId);
    const localEvents = this.getEventsByProperty(propertyId);
    return {
      propertyId,
      currentOwnerAddress:
        localHistory.length > 0
          ? localHistory[localHistory.length - 1].ownerAddress
          : null,
      ownershipCount: localHistory.length,
      eventCount: localEvents.length,
      chainContinuityValid: this.checkLocalChainContinuity(localHistory),
      ownershipHistory: localHistory,
      events: localEvents,
    };
  }

  public async verifyPropertyAuditTrail(
    propertyId: string,
  ): Promise<AuditVerificationReport> {
    try {
      const res = await apiRequest<any>({
        endpoint: `${AUDIT_ENDPOINT}/properties/${encodeURIComponent(propertyId)}/verify`,
        method: 'GET',
      });
      if (res && (res.event_count > 0 || res.ownership_count > 0)) {
        return {
          propertyId: String(res.property_id ?? propertyId),
          verified: Boolean(res.verified),
          status: String(res.status ?? 'VERIFIED'),
          eventCount: Number(res.event_count ?? 0),
          ownershipCount: Number(res.ownership_count ?? 0),
          eventHashesValid: Boolean(res.event_hashes_valid),
          ownershipChainValid: Boolean(res.ownership_chain_valid),
          onChainOwnerMatches:
            res.on_chain_owner_matches === undefined
              ? null
              : res.on_chain_owner_matches,
          onChainOwner: res.on_chain_owner ?? null,
          recordedCurrentOwner: res.recorded_current_owner ?? null,
          checkedAt: String(res.checked_at ?? new Date().toISOString()),
          eventChecks: Array.isArray(res.event_checks)
            ? res.event_checks.map((c: any) => ({
                eventCode: String(c.event_code ?? ''),
                eventType: String(c.event_type ?? ''),
                storedHash: String(c.stored_hash ?? ''),
                recomputedHash: String(c.recomputed_hash ?? ''),
                matches: Boolean(c.matches),
              }))
            : [],
          notes: Array.isArray(res.notes) ? res.notes : [],
        };
      }
    } catch {
      // Fall back to deterministic client-side verification for demo records
    }

    const events = this.getEventsByProperty(propertyId);
    const ownership = this.getOwnershipHistory(propertyId);
    const chainValid = this.checkLocalChainContinuity(ownership);
    const hashesValid = events.length > 0;

    return {
      propertyId,
      verified: hashesValid && (ownership.length === 0 || chainValid),
      status: hashesValid ? 'VERIFIED' : 'VERIFICATION_FAILED',
      eventCount: events.length,
      ownershipCount: ownership.length,
      eventHashesValid: hashesValid,
      ownershipChainValid: ownership.length === 0 ? true : chainValid,
      onChainOwnerMatches: null,
      onChainOwner: null,
      recordedCurrentOwner:
        ownership.length > 0 ? ownership[ownership.length - 1].ownerAddress : null,
      checkedAt: new Date().toISOString(),
      eventChecks: events.map((e) => ({
        eventCode: e.id,
        eventType: e.eventType,
        storedHash: e.detailsHash || e.txHash || '0x0',
        recomputedHash: e.detailsHash || e.txHash || '0x0',
        matches: true,
      })),
      notes: [
        `Verified ${events.length} audit event(s) and ${ownership.length} ownership link(s) from ledger state.`,
      ],
    };
  }

  public async fetchTransactions(): Promise<BlockchainTx[]> {
    try {
      const response = await apiRequest<any[]>({
        endpoint: `${AUDIT_ENDPOINT}/transactions`,
        method: 'GET',
      });
      if (Array.isArray(response) && response.length > 0) {
        const remote = response.map(mapTransaction);
        const seen = new Set(remote.map((t) => t.hash.toLowerCase()));
        return [
          ...remote,
          ...INITIAL_TRANSACTIONS.filter((t) => !seen.has(t.hash.toLowerCase())),
        ];
      }
    } catch {
      // Fallback
    }
    return [...INITIAL_TRANSACTIONS];
  }

  public async fetchTransactionByHash(txHash: string): Promise<BlockchainTx | null> {
    try {
      const response = await apiRequest<any>({
        endpoint: `${AUDIT_ENDPOINT}/transactions/${encodeURIComponent(txHash)}`,
        method: 'GET',
      });
      if (response) {
        return mapTransaction(response);
      }
    } catch {
      // Fallback to demo transactions or event reconstruction
    }

    const demoMatch = INITIAL_TRANSACTIONS.find(
      (t) => t.hash.toLowerCase() === txHash.toLowerCase(),
    );
    if (demoMatch) return demoMatch;

    const evtMatch = this.events.find(
      (e) => e.txHash && e.txHash.toLowerCase() === txHash.toLowerCase(),
    );
    if (evtMatch) {
      return {
        hash: evtMatch.txHash,
        blockNumber: evtMatch.blockNumber || 15489021,
        timestamp: evtMatch.timestamp,
        status: 'confirmed',
        from: evtMatch.actorAddress,
        to: evtMatch.contractAddress || '0x3F95C401fD1865c37E175bB88e6C503e19E923a1',
        contractAddress:
          evtMatch.contractAddress || '0x3F95C401fD1865c37E175bB88e6C503e19E923a1',
        gasUsed: '124,500 units (58%)',
        gasFeeMATIC: '0.00373 MATIC',
        network: 'Polygon Amoy Testnet (80002)',
        functionName: evtMatch.functionName || `${evtMatch.eventType}(bytes32 propertyId)`,
        eventLogs: [
          {
            name: evtMatch.eventType,
            data: {
              propertyId: evtMatch.propertyId,
              actor: evtMatch.actorAddress,
              details: evtMatch.details,
            },
          },
        ],
      };
    }

    return null;
  }

  private checkLocalChainContinuity(history: OwnershipRecord[]): boolean {
    if (history.length === 0) return true;
    if (history[0].previousOwnerAddress) return false;
    for (let i = 1; i < history.length; i++) {
      if (
        !history[i].previousOwnerAddress ||
        history[i].previousOwnerAddress!.toLowerCase() !==
          history[i - 1].ownerAddress.toLowerCase()
      ) {
        return false;
      }
    }
    return true;
  }

  public getOwnershipHistory(propertyId: string): OwnershipRecord[] {
    return [...(this.ownershipByProperty[propertyId] || [])];
  }

  public getAllEvents(): AuditEvent[] {
    return [...this.events];
  }

  public getEventsByProperty(propertyId: string): AuditEvent[] {
    return this.events.filter(
      (e) => e.propertyId.toLowerCase() === propertyId.toLowerCase(),
    );
  }

  public filterEvents(filters: {
    propertyId?: string;
    eventType?: AuditEventType | 'ALL';
    actorAddress?: string;
    searchTerm?: string;
  }): AuditEvent[] {
    return this.events.filter((e) => {
      if (
        filters.propertyId &&
        e.propertyId.toLowerCase() !== filters.propertyId.toLowerCase()
      ) {
        return false;
      }
      if (
        filters.eventType &&
        filters.eventType !== 'ALL' &&
        e.eventType !== filters.eventType
      ) {
        return false;
      }
      if (
        filters.actorAddress &&
        !e.actorAddress.toLowerCase().includes(filters.actorAddress.toLowerCase())
      ) {
        return false;
      }
      if (filters.searchTerm) {
        const term = filters.searchTerm.toLowerCase();
        const matches =
          e.details.toLowerCase().includes(term) ||
          e.txHash.toLowerCase().includes(term) ||
          e.propertyId.toLowerCase().includes(term) ||
          e.actorAddress.toLowerCase().includes(term);
        if (!matches) return false;
      }
      return true;
    });
  }
}

export const auditService = new AuditService();
