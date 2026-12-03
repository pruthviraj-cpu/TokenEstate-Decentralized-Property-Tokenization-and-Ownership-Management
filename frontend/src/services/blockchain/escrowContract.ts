/**
 * User-signed EscrowManager calls (D3: buyers deposit and sellers accept from their own
 * wallet; the backend relayer only performs institutional actions such as approval).
 * Contract addresses come from the backend (/chain/info), falling back to VITE_* env.
 */
import { BrowserProvider, Contract } from 'ethers';
import escrowAbi from '../../abi/EscrowManager.json';
import { chainApi } from '../api/tokenestate';
import { APP_CONFIG } from '../../constants';
import { walletService } from './walletService';

let addressCache: Record<string, string> | null = null;

export async function contractAddresses(): Promise<Record<string, string>> {
  if (addressCache) return addressCache;
  try {
    const info = await chainApi.info();
    addressCache = { ...APP_CONFIG.contracts.byName, ...info.contracts };
  } catch {
    addressCache = { ...APP_CONFIG.contracts.byName };
  }
  return addressCache;
}

function rejectMessage(err: any, fallback: string): Error {
  if (err?.code === 4001 || err?.code === 'ACTION_REJECTED') return new Error('Transaction was rejected in MetaMask.');
  const reason = err?.revert?.name || err?.reason;
  return new Error(reason ? `Contract reverted: ${reason}` : err?.shortMessage || err?.message || fallback);
}

async function escrow(withSigner: boolean) {
  const eth = (window as any).ethereum;
  if (!eth) throw new Error('MetaMask is not installed.');
  const addresses = await contractAddresses();
  const addr = addresses.EscrowManager;
  if (!addr) throw new Error('EscrowManager address is not configured.');
  const provider = new BrowserProvider(eth);
  if (!withSigner) return new Contract(addr, escrowAbi as any, provider);
  await walletService.ensureTargetNetwork();
  return new Contract(addr, escrowAbi as any, await provider.getSigner());
}

async function send(fn: () => Promise<any>, fallback: string): Promise<string> {
  try {
    const tx = await fn();
    const receipt = await tx.wait();
    if (!receipt || receipt.status !== 1) throw new Error('Transaction reverted on-chain.');
    return receipt.hash as string;
  } catch (err) {
    throw rejectMessage(err, fallback);
  }
}

export const escrowContract = {
  /** price + fee (wei) that must be sent with offer() */
  async quote(priceWei: bigint): Promise<{ fee: bigint; total: bigint }> {
    const c = await escrow(false);
    const [fee, total] = await c.quote(priceWei);
    return { fee: BigInt(fee), total: BigInt(total) };
  },
  async offer(blockchainPropertyId: string, priceWei: bigint): Promise<string> {
    const c = await escrow(true);
    const { total } = await this.quote(priceWei);
    return send(() => c.offer(blockchainPropertyId, priceWei, { value: total }), 'Escrow deposit failed.');
  },
  async accept(dealId: number): Promise<string> {
    const c = await escrow(true);
    return send(() => c.accept(dealId), 'Accepting the offer failed.');
  },
  async cancel(dealId: number): Promise<string> {
    const c = await escrow(true);
    return send(() => c.cancel(dealId), 'Cancelling the deal failed.');
  },
  async complete(dealId: number): Promise<string> {
    const c = await escrow(true);
    return send(() => c.complete(dealId), 'Completing the deal failed.');
  },
  async withdraw(): Promise<string> {
    const c = await escrow(true);
    return send(() => c.withdraw(), 'Withdrawal failed.');
  },
};
