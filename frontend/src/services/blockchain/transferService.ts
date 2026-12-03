/**
 * Escrow transfer workflow. Each step is a real transaction:
 *   buyer   offer()   from MetaMask (deposits price + fee)  -> POST /transfers {tx_hash}
 *   seller  accept()  from MetaMask                         -> POST /transfers/:id/accept
 *   officer approve   via the backend relayer               -> POST /transfers/:id/approve
 *   anyone  complete  via the backend relayer               -> POST /transfers/:id/complete
 *   parties cancel()  from MetaMask; officers via relayer   -> POST /transfers/:id/cancel
 *   seller/buyer withdraw() pull payments from MetaMask
 */
import { escrowContract } from './escrowContract';
import { transfersApi, type ApiTransfer } from '../api/tokenestate';

type Listener = () => void;
const listeners = new Set<Listener>();
const notify = () => listeners.forEach((l) => l());

export const TRANSFER_STEPS: Array<{ state: ApiTransfer['state']; label: string }> = [
  { state: 'OFFERED', label: 'Funds escrowed' },
  { state: 'ACCEPTED', label: 'Seller accepted' },
  { state: 'APPROVED', label: 'Registrar approved' },
  { state: 'COMPLETED', label: 'Title conveyed' },
];

class TransferService {
  subscribe(cb: Listener): () => void {
    listeners.add(cb);
    return () => listeners.delete(cb);
  }

  list(params: Parameters<typeof transfersApi.list>[0] = {}) {
    return transfersApi.list(params);
  }

  get(id: string) {
    return transfersApi.get(id);
  }

  async makeOffer(property: { id: string; blockchain_property_id: string }, priceWei: bigint): Promise<ApiTransfer> {
    const txHash = await escrowContract.offer(property.blockchain_property_id, priceWei);
    const t = await transfersApi.create(property.id, txHash);
    notify();
    return t;
  }

  async accept(t: ApiTransfer): Promise<ApiTransfer> {
    const txHash = await escrowContract.accept(t.deal_id);
    const out = await transfersApi.accept(t.id, txHash);
    notify();
    return out;
  }

  async approve(t: ApiTransfer, notes?: string): Promise<ApiTransfer> {
    const out = await transfersApi.approve(t.id, notes);
    notify();
    return out;
  }

  async complete(t: ApiTransfer): Promise<ApiTransfer> {
    const out = await transfersApi.complete(t.id);
    notify();
    return out;
  }

  async cancel(t: ApiTransfer, opts: { asOfficer: boolean; reason?: string }): Promise<ApiTransfer> {
    let txHash: string | undefined;
    if (!opts.asOfficer) txHash = await escrowContract.cancel(t.deal_id);
    const out = await transfersApi.cancel(t.id, opts.reason, txHash);
    notify();
    return out;
  }

  async expire(t: ApiTransfer): Promise<ApiTransfer> {
    const out = await transfersApi.expire(t.id);
    notify();
    return out;
  }

  async sync(t: ApiTransfer): Promise<ApiTransfer> {
    const out = await transfersApi.sync(t.id);
    notify();
    return out;
  }

  withdrawable() {
    return transfersApi.withdrawable();
  }

  async withdraw(): Promise<string> {
    const tx = await escrowContract.withdraw();
    notify();
    return tx;
  }
}

export const transferService = new TransferService();
