import React, { useState } from 'react';
import { Users } from 'lucide-react';
import { usersApi, errorMessage, shortHash } from '../../services/api/tokenestate';
import { useAsync } from '../../hooks/useAsync';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { Card } from '../../components/ui/Card';
import { Badge } from '../../components/ui/Badge';
import { EmptyState } from '../../components/ui/EmptyState';

const ROLES = ['owner', 'buyer', 'lender', 'verifier', 'auditor', 'officer', 'registrar', 'admin'];

/** Admin/registrar user management: role changes are audited; only admins can grant admin. */
export const UsersPage: React.FC = () => {
  const { user: me } = useAuth();
  const toast = useToast();
  const { data, loading, error, setData } = useAsync(() => usersApi.list(), []);
  const [filter, setFilter] = useState('');
  const [busy, setBusy] = useState<number | null>(null);

  const rows = (data || []).filter((u) => !filter || `${u.username} ${u.email} ${u.role} ${u.wallet_address}`.toLowerCase().includes(filter.toLowerCase()));

  const change = async (id: number, role: string) => {
    setBusy(id);
    try {
      const updated = await usersApi.setRole(id, role);
      setData((prev) => (prev || []).map((u) => (u.id === id ? updated : u)));
      toast.success(`Role changed to ${role}`);
    } catch (e) {
      toast.error(errorMessage(e), 'Role change refused');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Users &amp; Roles</h1>
          <p className="text-xs text-slate-500 mt-1">Self-registration is limited to owners and buyers; institutional roles are granted here.</p>
        </div>
        <input className="h-9 px-3 rounded-lg border border-slate-200 text-sm" placeholder="Search users" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      {!loading && rows.length === 0 ? (
        <EmptyState icon={<Users className="w-6 h-6 text-slate-400" />} title="No users" description="No accounts match this search." />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-xs text-slate-500 text-left border-b border-slate-200">
              <tr>
                <th className="p-3">User</th>
                <th className="p-3">Wallet</th>
                <th className="p-3">Status</th>
                <th className="p-3">Role</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => (
                <tr key={u.id} className="border-b border-slate-100 last:border-0">
                  <td className="p-3">
                    <p className="font-medium text-slate-900">{u.full_name || u.username}</p>
                    <p className="text-xs text-slate-500">{u.email}</p>
                  </td>
                  <td className="p-3 font-mono text-xs">
                    {u.wallet_address ? shortHash(u.wallet_address, 4) : '—'} {u.wallet_verified && <Badge variant="emerald">verified</Badge>}
                  </td>
                  <td className="p-3">{u.is_active ? <Badge variant="emerald">active</Badge> : <Badge>inactive</Badge>}</td>
                  <td className="p-3">
                    <select
                      className="h-8 px-2 rounded border border-slate-200 text-sm"
                      value={u.role}
                      disabled={busy === u.id || (u.role === 'admin' && me?.role !== 'admin')}
                      onChange={(e) => change(u.id, e.target.value)}
                    >
                      {ROLES.filter((r) => r !== 'admin' || me?.role === 'admin' || u.role === 'admin').map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
};

export default UsersPage;
