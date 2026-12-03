/**
 * Typed client for the TokenEstate backend (FastAPI /api/v1).
 * Every read and write in the app goes through here: no mock data, no localStorage state.
 */
import { apiRequest } from '../api';

const V1 = '/api/v1';
const q = (params: Record<string, unknown>) => {
  const s = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') s.set(k, String(v));
  });
  const str = s.toString();
  return str ? `?${str}` : '';
};

// ---------------------------------------------------------------- types

export type DocType = 'DEED' | 'SEVEN_TWELVE' | 'TAX_RECEIPT' | 'SURVEY_MAP' | 'ENCUMBRANCE' | 'MUTATION' | 'OTHER';
export const DOC_TYPE_LABELS: Record<DocType, string> = {
  DEED: 'Sale Deed',
  SEVEN_TWELVE: '7/12 Extract',
  TAX_RECEIPT: 'Property Tax Receipt',
  SURVEY_MAP: 'Survey Map',
  ENCUMBRANCE: 'Encumbrance Certificate',
  MUTATION: 'Mutation Entry',
  OTHER: 'Other',
};

export interface ApiDocument {
  id: string;
  property_id: string;
  doc_type: DocType;
  file_name: string;
  file_size: number;
  keccak256_hash: string;
  content_keccak256_hash: string | null;
  sha256_hash: string | null;
  ipfs_cid: string | null;
  ipfs_url: string | null;
  is_mock_cid: boolean;
  risk_score: number | null;
  fraud_report: Record<string, any> | null;
  status: 'PENDING_REVIEW' | 'FRAUD_DETECTED' | 'VERIFIED' | 'REJECTED' | 'REVOKED';
  review_notes: string | null;
  anchored_tx_hash: string | null;
  report_cid: string | null;
  attestation_uid: string | null;
  created_at: string;
}

export interface Encumbrance {
  status: 'CLEAR' | 'ENCUMBERED' | 'DISPUTED';
  active_liens: number;
  open_caveats: number;
}

export interface ApiProperty {
  id: string;
  property_id: string;
  title: string;
  survey_number: string;
  city: string;
  district: string;
  state: string;
  owner_wallet: string;
  owner_user_id: string;
  registration_status: string;
  blockchain_status: string;
  blockchain_property_id: string;
  metadata_hash: string;
  transaction_hash: string | null;
  token_id: string | null;
  token_contract: string | null;
  mint_tx_hash: string | null;
  is_listed: boolean;
  listing_price_wei: string | null;
  listing_price_inr: string | null;
  attestation_uid: string | null;
  boundary_geojson: GeoJSONPolygon | null;
  boundary_hash: string | null;
  computed_area_sqm: string | null;
  ulpin: string | null;
  geo_flags: Array<{ type: string; detail: string }> | null;
  documents: ApiDocument[];
  encumbrance: Encumbrance | null;
  [key: string]: any;
}

export interface GeoJSONPolygon {
  type: 'Polygon';
  coordinates: number[][][];
}

export interface PreflightCheck {
  key: string;
  label: string;
  ok: boolean;
  detail?: string;
}
export interface Preflight {
  ready: boolean;
  checks: PreflightCheck[];
  [key: string]: any;
}

export type TransferState = 'OFFERED' | 'ACCEPTED' | 'APPROVED' | 'COMPLETED' | 'CANCELLED' | 'EXPIRED';
export interface ApiTransfer {
  id: string;
  deal_id: number;
  property_id: string;
  property_title: string | null;
  property_code: string | null;
  token_id: string | null;
  buyer_wallet: string;
  seller_wallet: string;
  buyer_user_id: string | null;
  seller_user_id: string | null;
  price_wei: string;
  fee_wei: string;
  price_inr: string | null;
  state: TransferState;
  deadline: string;
  offer_tx: string | null;
  accept_tx: string | null;
  approve_tx: string | null;
  complete_tx: string | null;
  cancel_tx: string | null;
  officer_wallet: string | null;
  attestation_uid: string | null;
  notes: string | null;
  cancel_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuditRow {
  source: 'chain' | 'app';
  id: string;
  occurred_at: string | null;
  action: string;
  contract: string | null;
  property_id: string | null;
  actor: string | null;
  actor_user_id: string | null;
  role: string | null;
  tx_hash: string | null;
  block_number: number | null;
  details: Record<string, any>;
}

export interface ChainTx {
  tx_hash: string;
  status: string;
  block_number: number | null;
  block_time: string | null;
  from: string;
  to: string | null;
  value_wei: string;
  gas_used: number | null;
  effective_gas_price: string | null;
  chain_id: number;
  events: Array<{ contract: string; event: string; log_index: number; args: Record<string, any>; address: string | null }>;
  attestations: Array<{ uid: string; schema: string; url: string | null }>;
  explorer_url: string | null;
}

export interface ChainInfo {
  mode: string;
  chain_id: number;
  contracts: Record<string, string>;
  relayer: string;
  eas_enabled: boolean;
  explorer_url: string;
  latest_block: number | null;
  reachable: boolean;
  indexed_block: number | null;
  indexer_lag: number | null;
}

export interface FraudSignal {
  type: string;
  severity: 'HIGH' | 'MEDIUM' | 'LOW';
  detail: string;
  property_ids: string[];
  [key: string]: any;
}

export interface Lien {
  id: string;
  lien_id: number | null;
  property_id: string;
  lender_wallet: string;
  lender_name: string | null;
  loan_reference: string;
  amount_inr: string | null;
  document_cid: string | null;
  status: 'ACTIVE' | 'RELEASED';
  register_tx: string | null;
  release_tx: string | null;
  attestation_uid: string | null;
  created_at: string;
  released_at: string | null;
}

export interface Caveat {
  id: string;
  caveat_id: number | null;
  property_id: string;
  filer_wallet: string;
  reason: string;
  evidence_cid: string | null;
  status: 'OPEN' | 'UPHELD' | 'DISMISSED';
  file_tx: string | null;
  resolve_tx: string | null;
  resolution_notes: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface PublicProperty {
  id: string;
  property_id: string;
  title: string;
  property_type: string;
  city: string;
  district: string;
  state: string;
  survey_number: string;
  ulpin: string | null;
  area: string | null;
  registration_status: string;
  owner: string;
  on_chain: {
    reachable: boolean;
    status: string | null;
    owner: string | null;
    owner_matches: boolean | null;
    metadata_hash: string;
    metadata_verified: boolean | null;
    registration_tx: string | null;
    chain_id: number | null;
  };
  title_nft: { token_id: string; contract: string; mint_tx: string } | null;
  documents: Array<{ doc_type: DocType; keccak256_hash: string; ipfs_cid: string | null; anchored_tx: string | null; attestation_uid: string | null }>;
  encumbrance: Encumbrance;
  attestation: { uid: string; url: string | null } | null;
  boundary: GeoJSONPolygon | null;
  boundary_hash: string | null;
}

export interface ApiUser {
  id: number;
  username: string;
  email: string;
  full_name: string | null;
  role: string;
  wallet_address: string | null;
  wallet_verified: boolean;
  is_active: boolean;
}

// ---------------------------------------------------------------- properties, documents, tokenization

export const propertiesApi = {
  get: (id: string) => apiRequest<ApiProperty>({ endpoint: `${V1}/properties/${id}` }),
  marketplace: (page = 1) => apiRequest<{ items: ApiProperty[]; total: number }>({ endpoint: `${V1}/properties${q({ listed: true, page, page_size: 100 })}` }),
  documents: (id: string) => apiRequest<ApiDocument[]>({ endpoint: `${V1}/properties/${id}/documents` }),
  uploadDocument: (id: string, docType: DocType, file: File) => {
    const form = new FormData();
    form.append('doc_type', docType);
    form.append('file', file);
    return apiRequest<ApiDocument>({ endpoint: `${V1}/properties/${id}/documents`, method: 'POST', body: form });
  },
  reviewDocument: (id: string, docId: string, action: 'approve' | 'reject' | 'revoke', text?: string) =>
    apiRequest<ApiDocument>({
      endpoint: `${V1}/properties/${id}/documents/${docId}/${action}`,
      method: 'POST',
      body: action === 'approve' ? { notes: text } : { reason: text },
    }),
  preflight: (id: string) => apiRequest<Preflight>({ endpoint: `${V1}/properties/${id}/tokenize/preflight` }),
  tokenize: (id: string) => apiRequest<{ token_id: string; tx_hash: string; contract_address: string; token_uri?: string }>({ endpoint: `${V1}/properties/${id}/tokenize`, method: 'POST', body: {} }),
  list: (id: string, priceWei: string, priceInr?: string) =>
    apiRequest<ApiProperty>({ endpoint: `${V1}/properties/${id}/listing`, method: 'POST', body: { price_wei: priceWei, price_inr: priceInr || undefined } }),
  unlist: (id: string) => apiRequest<ApiProperty>({ endpoint: `${V1}/properties/${id}/listing`, method: 'DELETE' }),
  encumbrance: (id: string) => apiRequest<{ status: string; on_chain_encumbered: boolean | null; liens: Lien[]; caveats: Caveat[] }>({ endpoint: `${V1}/properties/${id}/encumbrance` }),
};

// ---------------------------------------------------------------- escrow transfers

export const transfersApi = {
  list: (params: { role?: 'buyer' | 'seller'; state?: string; property_id?: string } = {}) =>
    apiRequest<ApiTransfer[]>({ endpoint: `${V1}/transfers${q(params)}` }),
  get: (id: string) => apiRequest<ApiTransfer>({ endpoint: `${V1}/transfers/${id}` }),
  create: (propertyId: string, txHash: string) => apiRequest<ApiTransfer>({ endpoint: `${V1}/transfers`, method: 'POST', body: { property_id: propertyId, tx_hash: txHash } }),
  accept: (id: string, txHash: string) => apiRequest<ApiTransfer>({ endpoint: `${V1}/transfers/${id}/accept`, method: 'POST', body: { tx_hash: txHash } }),
  approve: (id: string, notes?: string) => apiRequest<ApiTransfer>({ endpoint: `${V1}/transfers/${id}/approve`, method: 'POST', body: { notes } }),
  complete: (id: string, txHash?: string) => apiRequest<ApiTransfer>({ endpoint: `${V1}/transfers/${id}/complete`, method: 'POST', body: txHash ? { tx_hash: txHash } : {} }),
  cancel: (id: string, reason?: string, txHash?: string) =>
    apiRequest<ApiTransfer>({ endpoint: `${V1}/transfers/${id}/cancel`, method: 'POST', body: { reason, tx_hash: txHash } }),
  expire: (id: string) => apiRequest<ApiTransfer>({ endpoint: `${V1}/transfers/${id}/expire`, method: 'POST' }),
  sync: (id: string) => apiRequest<ApiTransfer>({ endpoint: `${V1}/transfers/${id}/sync`, method: 'POST' }),
  withdrawable: () => apiRequest<{ wallet: string; amount_wei: string }>({ endpoint: `${V1}/transfers/withdrawable` }),
};

// ---------------------------------------------------------------- audit, chain, fraud, stats

export interface AuditQuery {
  source?: 'all' | 'chain' | 'app';
  property_id?: string;
  action?: string;
  actor?: string;
  tx_hash?: string;
  page?: number;
  page_size?: number;
}

export const auditApi = {
  events: (params: AuditQuery = {}) =>
    apiRequest<{ items: AuditRow[]; page: number; page_size: number; has_more: boolean }>({ endpoint: `${V1}/audit/events${q({ ...params })}` }),
  exportCsv: (params: AuditQuery = {}) => apiRequest<Blob>({ endpoint: `${V1}/audit/events/export.csv${q({ ...params })}`, responseType: 'blob' }),
};

export const chainApi = {
  info: () => apiRequest<ChainInfo>({ endpoint: `${V1}/chain/info` }),
  tx: (hash: string) => apiRequest<ChainTx>({ endpoint: `${V1}/chain/tx/${hash}` }),
};

export const fraudApi = {
  overview: () => apiRequest<{ total_signals: number; by_type: Record<string, number>; flagged_properties: number; signals: FraudSignal[] }>({ endpoint: `${V1}/fraud/overview` }),
  property: (id: string) => apiRequest<{ property_id: string; risk_score: number; signals: FraudSignal[] }>({ endpoint: `${V1}/fraud/properties/${id}` }),
};

export const statsApi = {
  get: () => apiRequest<any>({ endpoint: `${V1}/stats` }),
};

// ---------------------------------------------------------------- liens & caveats

export const liensApi = {
  list: (params: { property_id?: string; mine?: boolean } = {}) => apiRequest<Lien[]>({ endpoint: `${V1}/liens${q(params)}` }),
  register: (body: { property_id: string; loan_reference: string; lender_name?: string; amount_inr?: string; document_cid?: string }) =>
    apiRequest<Lien>({ endpoint: `${V1}/liens`, method: 'POST', body }),
  release: (id: string) => apiRequest<Lien>({ endpoint: `${V1}/liens/${id}/release`, method: 'POST' }),
  caveats: (params: { property_id?: string; status?: string } = {}) => apiRequest<Caveat[]>({ endpoint: `${V1}/caveats${q(params)}` }),
  fileCaveat: (body: { property_id: string; reason: string; evidence_cid?: string }) => apiRequest<Caveat>({ endpoint: `${V1}/caveats`, method: 'POST', body }),
  resolveCaveat: (id: string, upheld: boolean, notes?: string) =>
    apiRequest<Caveat>({ endpoint: `${V1}/caveats/${id}/resolve`, method: 'POST', body: { upheld, notes } }),
};

// ---------------------------------------------------------------- public verification & users

export const publicApi = {
  property: (ident: string) => apiRequest<PublicProperty>({ endpoint: `${V1}/public/properties/${encodeURIComponent(ident)}` }),
  parcels: (bbox: [number, number, number, number]) =>
    apiRequest<{ type: 'FeatureCollection'; features: Array<{ geometry: GeoJSONPolygon; properties: { id: string; property_id: string; title: string; status: string } }> }>({
      endpoint: `${V1}/public/parcels?bbox=${bbox.join(',')}`,
    }),
};

export const usersApi = {
  list: () => apiRequest<ApiUser[]>({ endpoint: `${V1}/users` }),
  setRole: (id: number, role: string) => apiRequest<ApiUser>({ endpoint: `${V1}/users/${id}/role`, method: 'PATCH', body: { role } }),
};

// ---------------------------------------------------------------- helpers

export const formatWei = (wei: string | number | bigint | null | undefined, decimals = 4): string => {
  if (wei === null || wei === undefined || wei === '') return '—';
  const v = BigInt(wei);
  const whole = v / 10n ** 18n;
  const frac = (v % 10n ** 18n).toString().padStart(18, '0').slice(0, decimals).replace(/0+$/, '');
  return frac ? `${whole}.${frac}` : whole.toString();
};

export const shortHash = (h?: string | null, n = 6) => (h ? `${h.slice(0, n + 2)}…${h.slice(-4)}` : '—');

export const errorMessage = (e: unknown): string => {
  if (e instanceof Error) {
    try {
      const parsed = JSON.parse(e.message);
      return parsed.message || e.message;
    } catch {
      return e.message;
    }
  }
  return String(e);
};
