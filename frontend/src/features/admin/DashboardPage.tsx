import { useEffect, useState, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../lib/api';
import { ordersService, Order } from '../orders/orders.service';
import { useCompanyModules } from '../../hooks/useCompanyModules';
import { CrmAnalytics, crmService } from '../crm/crm.service';

interface SalesSummary {
    gross_revenue: string | number;
    net_revenue: string | number;
    tax_total: string | number;
    order_count: number;
    canceled_orders_count: number;
    items_sold_count: string | number;
    average_ticket: string | number;
    conversion_rate: number;
    growth_rate: number | null;
}

interface TopProduct {
    product_id: number;
    product_name: string;
    quantity_sold: string | number;
    revenue: string | number;
}

interface PaymentMethodSale {
    method: string;
    revenue: string | number;
    count: number;
}

interface DashboardReport {
    summary: SalesSummary;
    top_products: TopProduct[];
    payments: PaymentMethodSale[];
}

interface IngredientAlert {
    id: string;
    name: string;
    stock: number;
    min_stock: number;
    base_unit: string;
}

const PERIOD_OPTIONS = [
    { label: 'Hoy', days: 1 },
    { label: '7 días', days: 7 },
    { label: '30 días', days: 30 },
];

const PAYMENT_LABELS: Record<string, string> = {
    cash: 'Efectivo',
    card: 'Tarjeta',
    transfer: 'Transferencia',
    nequi: 'Nequi',
    daviplata: 'Daviplata',
    wompi: 'Wompi en Línea',
    other: 'Otro',
};

const STATUS_BADGE: Record<string, string> = {
    pending: 'bg-status-alert/10 text-status-alert border-status-alert/30',
    confirmed: 'bg-blue-500/10 text-blue-400 border-blue-500/30',
    preparing: 'bg-status-warning/10 text-status-warning border-status-warning/30',
    ready: 'bg-status-success/10 text-status-success border-status-success/30',
    delivered: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30',
    cancelled: 'bg-gray-500/10 text-gray-400 border-gray-500/30',
};

export const DashboardPage = () => {
    const { statusLabels, hasModule } = useCompanyModules();
    const [periodDays, setPeriodDays] = useState(30);
    const [report, setReport] = useState<DashboardReport | null>(null);
    const [recentOrders, setRecentOrders] = useState<Order[]>([]);
    const [lowStockAlerts, setLowStockAlerts] = useState<IngredientAlert[]>([]);
    const [crmStats, setCrmStats] = useState<CrmAnalytics | null>(null);
    const [loading, setLoading] = useState(true);
    const [warnings, setWarnings] = useState<string[]>([]);

    const formatCurrency = (val: number | string | undefined) => {
        const num = Number(val ?? 0);
        return new Intl.NumberFormat('es-CO', {
            style: 'currency',
            currency: 'COP',
            maximumFractionDigits: 0,
        }).format(Number.isFinite(num) ? num : 0);
    };

    const loadDashboard = useCallback(async () => {
        setLoading(true);
        setWarnings([]);

        const end = new Date();
        const start = new Date();
        if (periodDays === 1) {
            start.setHours(0, 0, 0, 0);
        } else {
            start.setDate(end.getDate() - periodDays);
        }

        const nextWarnings: string[] = [];

        const hasInv = hasModule('inventory_bom');
        const hasCrm = hasModule('crm_loyalty');

        const [reportRes, ordersRes, ingRes, crmRes] = await Promise.allSettled([
            api.get<DashboardReport>('/reports/dashboard', {
                params: {
                    start_date: start.toISOString(),
                    end_date: end.toISOString(),
                },
            }),
            ordersService.listOrders({ page: 1, page_size: 8 }),
            hasInv
                ? api.get<any[]>('/ingredients/', { params: { active_only: true, limit: 100 } })
                : Promise.resolve({ data: [] }),
            hasCrm ? crmService.getAnalytics() : Promise.resolve(null),
        ]);

        if (reportRes.status === 'fulfilled') {
            setReport(reportRes.value.data);
        } else {
            setReport(null);
            nextWarnings.push('Sin acceso o error al cargar métricas de ventas.');
        }

        if (ordersRes.status === 'fulfilled') {
            setRecentOrders(ordersRes.value.items);
        } else {
            setRecentOrders([]);
            nextWarnings.push('Sin acceso o error al cargar pedidos recientes.');
        }

        if (ingRes.status === 'fulfilled') {
            const items = Array.isArray(ingRes.value.data) ? ingRes.value.data : [];
            const alerts: IngredientAlert[] = items
                .filter((i) => {
                    const stock = Number(i.stock ?? 0);
                    const minStock = Number(i.min_stock ?? 0);
                    return minStock > 0 && stock <= minStock;
                })
                .map((i) => ({
                    id: i.id,
                    name: i.name,
                    stock: Number(i.stock ?? 0),
                    min_stock: Number(i.min_stock ?? 0),
                    base_unit: i.base_unit || 'und',
                }))
                .slice(0, 5);
            setLowStockAlerts(alerts);
        } else {
            setLowStockAlerts([]);
        }

        if (crmRes.status === 'fulfilled') {
            setCrmStats(crmRes.value);
        } else {
            setCrmStats(null);
        }

        setWarnings(nextWarnings);
        setLoading(false);
    }, [periodDays, hasModule]);

    useEffect(() => {
        loadDashboard();
    }, [loadDashboard]);

    const summary = report?.summary;
    const maxTopRevenue = Math.max(
        1,
        ...(report?.top_products?.map((p) => Number(p.revenue ?? 0)) ?? [1])
    );
    const totalPaymentsRevenue = Math.max(
        1,
        (report?.payments ?? []).reduce((acc, p) => acc + Number(p.revenue ?? 0), 0)
    );

    return (
        <div className="space-y-6">
            {/* Header & Period Filter */}
            <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                    <h1 className="text-2xl font-bold text-white">Panel Principal</h1>
                    <p className="text-text-muted text-sm">Métricas reales de operación, ventas e inventario</p>
                </div>
                <div className="flex items-center gap-2">
                    <div className="flex bg-card-dark rounded-lg p-1 border border-border-dark">
                        {PERIOD_OPTIONS.map((opt) => (
                            <button
                                key={opt.days}
                                onClick={() => setPeriodDays(opt.days)}
                                className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                                    periodDays === opt.days
                                        ? 'bg-accent-orange text-white'
                                        : 'text-text-muted hover:text-white'
                                }`}
                            >
                                {opt.label}
                            </button>
                        ))}
                    </div>
                    <button
                        onClick={loadDashboard}
                        className="px-3 py-2 rounded-lg bg-card-dark border border-border-dark text-text-muted hover:text-white text-xs flex items-center gap-1"
                        title="Actualizar"
                    >
                        <span className="material-symbols-outlined text-[16px]">refresh</span>
                    </button>
                </div>
            </div>

            {warnings.length > 0 && (
                <div className="bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs rounded-lg px-4 py-3 space-y-1">
                    {warnings.map((w, idx) => (
                        <p key={idx}>{w}</p>
                    ))}
                </div>
            )}

            {loading ? (
                <div className="flex items-center justify-center py-20">
                    <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-accent-orange"></div>
                </div>
            ) : (
                <>
                    {/* KPI Grid */}
                    <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                        <div className="bg-card-dark rounded-xl p-5 border border-border-dark">
                            <div className="flex justify-between items-start mb-3">
                                <p className="text-text-muted text-sm font-medium">Ingresos Brutos</p>
                                <span className="material-symbols-outlined text-accent-orange bg-accent-orange/10 p-1.5 rounded-md text-[20px]">payments</span>
                            </div>
                            <p className="text-white text-2xl font-bold font-mono">
                                {formatCurrency(summary?.gross_revenue)}
                            </p>
                            <p className="text-text-muted text-xs mt-2">
                                Neto: {formatCurrency(summary?.net_revenue)}
                            </p>
                        </div>

                        <div className="bg-card-dark rounded-xl p-5 border border-border-dark">
                            <div className="flex justify-between items-start mb-3">
                                <p className="text-text-muted text-sm font-medium">Pedidos Exitosos</p>
                                <span className="material-symbols-outlined text-white bg-white/5 p-1.5 rounded-md text-[20px]">receipt</span>
                            </div>
                            <p className="text-white text-2xl font-bold font-mono">
                                {summary?.order_count ?? 0}
                            </p>
                            <p className="text-text-muted text-xs mt-2">
                                Cancelados: <span className="text-status-alert font-medium">{summary?.canceled_orders_count ?? 0}</span>
                            </p>
                        </div>

                        <div className="bg-card-dark rounded-xl p-5 border border-border-dark">
                            <div className="flex justify-between items-start mb-3">
                                <p className="text-text-muted text-sm font-medium">Ticket Promedio</p>
                                <span className="material-symbols-outlined text-white bg-white/5 p-1.5 rounded-md text-[20px]">analytics</span>
                            </div>
                            <p className="text-white text-2xl font-bold font-mono">
                                {formatCurrency(summary?.average_ticket)}
                            </p>
                            <p className="text-text-muted text-xs mt-2">
                                Ítems vendidos: {Number(summary?.items_sold_count ?? 0)}
                            </p>
                        </div>

                        <div className="bg-card-dark rounded-xl p-5 border border-border-dark">
                            <div className="flex justify-between items-start mb-3">
                                <p className="text-text-muted text-sm font-medium">Crecimiento / Conversión</p>
                                <span className="material-symbols-outlined text-status-success bg-status-success/10 p-1.5 rounded-md text-[20px]">trending_up</span>
                            </div>
                            <p className="text-white text-2xl font-bold font-mono">
                                {summary?.growth_rate !== null && summary?.growth_rate !== undefined
                                    ? `${summary.growth_rate >= 0 ? '+' : ''}${summary.growth_rate.toFixed(1)}%`
                                    : 'N/A'}
                            </p>
                            <p className="text-text-muted text-xs mt-2">
                                Conversión: {(summary?.conversion_rate ?? 0).toFixed(1)}%
                            </p>
                        </div>
                    </section>

                    {/* Analytics & Inventory Alerts */}
                    <section className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                        {/* Top Products */}
                        <div className="lg:col-span-2 bg-card-dark rounded-xl border border-border-dark p-6">
                            <h3 className="text-white text-lg font-bold mb-1">Ítems Más Vendidos</h3>
                            <p className="text-text-muted text-xs mb-5">Últimos {periodDays} día(s)</p>

                            {!report?.top_products || report.top_products.length === 0 ? (
                                <p className="text-sm text-text-muted py-10 text-center">
                                    Aún no hay ventas registradas en este periodo.
                                </p>
                            ) : (
                                <div className="space-y-4">
                                    {report.top_products.map((prod) => {
                                        const rev = Number(prod.revenue ?? 0);
                                        const pct = Math.max(4, Math.round((rev / maxTopRevenue) * 100));
                                        return (
                                            <div key={prod.product_id} className="space-y-1.5">
                                                <div className="flex justify-between text-sm">
                                                    <span className="text-white font-medium">{prod.product_name}</span>
                                                    <span className="text-text-muted font-mono">
                                                        {Number(prod.quantity_sold)} und • <span className="text-white">{formatCurrency(rev)}</span>
                                                    </span>
                                                </div>
                                                <div className="w-full h-2 bg-bg-deep rounded-full overflow-hidden">
                                                    <div
                                                        className="h-full bg-accent-orange rounded-full transition-all"
                                                        style={{ width: `${pct}%` }}
                                                    />
                                                </div>
                                            </div>
                                        );
                                    })}
                                </div>
                            )}
                        </div>

                        {/* Right Column: Payment Methods + Low Stock */}
                        <div className="flex flex-col gap-6">
                            <div className="bg-card-dark rounded-xl border border-border-dark p-5">
                                <h3 className="text-white font-bold text-base mb-4">Métodos de Pago</h3>
                                {!report?.payments || report.payments.length === 0 ? (
                                    <p className="text-xs text-text-muted py-4 text-center">Sin pagos registrados.</p>
                                ) : (
                                    <div className="space-y-3">
                                        {report.payments.map((pay) => {
                                            const rev = Number(pay.revenue ?? 0);
                                            const pct = Math.round((rev / totalPaymentsRevenue) * 100);
                                            return (
                                                <div key={pay.method} className="space-y-1">
                                                    <div className="flex justify-between text-xs">
                                                        <span className="text-gray-300 font-medium">
                                                            {PAYMENT_LABELS[pay.method] || pay.method} ({pay.count})
                                                        </span>
                                                        <span className="text-white font-mono">{formatCurrency(rev)} ({pct}%)</span>
                                                    </div>
                                                    <div className="w-full h-1.5 bg-bg-deep rounded-full overflow-hidden">
                                                        <div className="h-full bg-blue-500 rounded-full" style={{ width: `${pct}%` }} />
                                                    </div>
                                                </div>
                                            );
                                        })}
                                    </div>
                                )}
                            </div>

                            {hasModule('inventory_bom') ? (
                                <div className="bg-card-dark rounded-xl border border-border-dark p-5 flex-1">
                                    <div className="flex justify-between items-center mb-4">
                                        <h3 className="text-white font-bold text-base">Alertas de Stock</h3>
                                        <Link to="/admin/inventory" className="text-xs text-accent-orange hover:underline">
                                            Ver todo
                                        </Link>
                                    </div>
                                    {lowStockAlerts.length === 0 ? (
                                        <p className="text-xs text-status-success py-4 text-center">
                                            Sin alertas de stock bajo.
                                        </p>
                                    ) : (
                                        <div className="space-y-2.5">
                                            {lowStockAlerts.map((item) => (
                                                <div
                                                    key={item.id}
                                                    className="flex items-center justify-between p-2.5 rounded-lg bg-bg-deep border border-border-dark"
                                                >
                                                    <div>
                                                        <p className="text-white text-xs font-medium">{item.name}</p>
                                                        <p className="text-status-alert text-[11px] font-mono">
                                                            {item.stock} / min {item.min_stock} {item.base_unit}
                                                        </p>
                                                    </div>
                                                    <span className="material-symbols-outlined text-status-alert text-[18px]">warning</span>
                                                </div>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            ) : (
                                hasModule('crm_loyalty') &&
                                crmStats && (
                                    <div className="bg-card-dark rounded-xl border border-border-dark p-5 flex-1 space-y-3">
                                        <div className="flex justify-between items-center">
                                            <h3 className="text-white font-bold text-base">Fidelización CRM</h3>
                                            <Link to="/admin/crm" className="text-xs text-accent-orange hover:underline">
                                                Abrir CRM
                                            </Link>
                                        </div>
                                        <div className="grid grid-cols-2 gap-2 text-xs">
                                            <div className="bg-bg-deep rounded-lg p-3 border border-border-dark">
                                                <p className="text-text-muted">Recurrencia</p>
                                                <p className="text-lg font-bold font-mono text-emerald-400">
                                                    {crmStats.retention_rate_pct}%
                                                </p>
                                            </div>
                                            <div className="bg-bg-deep rounded-lg p-3 border border-border-dark">
                                                <p className="text-text-muted">Clientes VIP</p>
                                                <p className="text-lg font-bold font-mono text-accent-orange">
                                                    {crmStats.segments.vip || 0}
                                                </p>
                                            </div>
                                        </div>
                                        {crmStats.recommendations[0] && (
                                            <p className="text-xs text-gray-300 bg-bg-deep/70 p-2.5 rounded-lg border border-border-dark">
                                                {crmStats.recommendations[0].title}
                                            </p>
                                        )}
                                    </div>
                                )
                            )}
                        </div>
                    </section>

                    {/* Recent Orders Table */}
                    <section className="bg-card-dark rounded-xl border border-border-dark overflow-hidden">
                        <div className="px-6 py-4 border-b border-border-dark flex items-center justify-between">
                            <h3 className="text-white text-lg font-bold">Pedidos Recientes</h3>
                            <Link to="/admin/orders" className="text-xs text-accent-orange hover:underline font-medium">
                                Ir a Pedidos
                            </Link>
                        </div>
                        <div className="overflow-x-auto">
                            {recentOrders.length === 0 ? (
                                <p className="text-sm text-text-muted py-10 text-center">
                                    No hay pedidos registrados todavía.
                                </p>
                            ) : (
                                <table className="w-full text-left border-collapse">
                                    <thead className="bg-[#182334] text-xs uppercase text-text-muted font-semibold tracking-wider">
                                        <tr>
                                            <th className="px-6 py-3 border-b border-border-dark">Número</th>
                                            <th className="px-6 py-3 border-b border-border-dark">Ítems</th>
                                            <th className="px-6 py-3 border-b border-border-dark">Tipo</th>
                                            <th className="px-6 py-3 border-b border-border-dark">Estado</th>
                                            <th className="px-6 py-3 border-b border-border-dark text-right">Total</th>
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-border-dark text-sm">
                                        {recentOrders.map((order) => (
                                            <tr key={order.id} className="hover:bg-white/[0.02]">
                                                <td className="px-6 py-3 text-white font-mono">{order.order_number}</td>
                                                <td className="px-6 py-3 text-gray-300 text-xs">
                                                    {order.items.map((i) => `${Number(i.quantity)}x ${i.product_name}`).join(', ') || '—'}
                                                </td>
                                                <td className="px-6 py-3 text-text-muted text-xs uppercase">{order.delivery_type}</td>
                                                <td className="px-6 py-3">
                                                    <span className={`px-2 py-0.5 text-[11px] font-semibold rounded border ${STATUS_BADGE[order.status] || 'bg-white/5 text-white border-border-dark'}`}>
                                                        {statusLabels[order.status] || order.status}
                                                    </span>
                                                </td>
                                                <td className="px-6 py-3 text-right text-white font-mono font-semibold">
                                                    {formatCurrency(order.total)}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            )}
                        </div>
                    </section>
                </>
            )}
        </div>
    );
};
