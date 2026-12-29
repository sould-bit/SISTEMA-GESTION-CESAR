import { useCallback, useEffect, useMemo, useState } from 'react';
import {
    ordersService,
    Order,
    OrderStatus,
    PaymentMethod,
} from '../orders/orders.service';
import { useCompanyModules } from '../../hooks/useCompanyModules';
import { useRealtimeOrders } from '../../hooks/useRealtimeOrders';
import { WompiCheckoutSession, wompiService } from '../orders/wompi.service';

const NEXT_STATUS_MAP: Partial<Record<OrderStatus, OrderStatus>> = {
    pending: 'confirmed',
    confirmed: 'preparing',
    preparing: 'ready',
    ready: 'delivered',
};

const KANBAN_COLUMNS: { key: OrderStatus; dot: string }[] = [
    { key: 'pending', dot: 'bg-status-alert' },
    { key: 'confirmed', dot: 'bg-blue-400' },
    { key: 'preparing', dot: 'bg-status-warning' },
    { key: 'ready', dot: 'bg-status-success' },
];

const PAYMENT_METHODS: { value: PaymentMethod; label: string }[] = [
    { value: 'cash', label: 'Efectivo' },
    { value: 'card', label: 'Tarjeta' },
    { value: 'transfer', label: 'Transferencia' },
    { value: 'nequi', label: 'Nequi' },
    { value: 'daviplata', label: 'Daviplata' },
    { value: 'other', label: 'Otro' },
];

export const OrdersPage = () => {
    const { statusLabels, hasModule } = useCompanyModules();
    const hasKitchen = hasModule('restaurant_kitchen');
    const hasWompi = hasModule('payments_wompi');
    const [viewMode, setViewMode] = useState<'board' | 'list'>('board');
    const [orders, setOrders] = useState<Order[]>([]);
    const [total, setTotal] = useState(0);
    const [page, setPage] = useState(1);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const [search, setSearch] = useState('');
    const [deliveryFilter, setDeliveryFilter] = useState<string>('all');
    const [statusFilter, setStatusFilter] = useState<string>('all');

    const [selectedOrder, setSelectedOrder] = useState<Order | null>(null);
    const [busyOrderId, setBusyOrderId] = useState<number | null>(null);

    // Quick payment form inside modal
    const [payAmount, setPayAmount] = useState('');
    const [payMethod, setPayMethod] = useState<PaymentMethod>('cash');
    const [payBusy, setPayBusy] = useState(false);
    const [wompiLink, setWompiLink] = useState<WompiCheckoutSession | null>(null);
    const [wompiBusy, setWompiBusy] = useState(false);

    const formatCurrency = (val: number | string | undefined) => {
        const num = Number(val ?? 0);
        return new Intl.NumberFormat('es-CO', {
            style: 'currency',
            currency: 'COP',
            maximumFractionDigits: 0,
        }).format(Number.isFinite(num) ? num : 0);
    };

    const loadOrders = useCallback(async () => {
        setLoading(true);
        setError(null);
        try {
            const res = await ordersService.listOrders({
                page,
                page_size: viewMode === 'board' ? 100 : 25,
                search: search.trim() || undefined,
                delivery_type: deliveryFilter !== 'all' ? deliveryFilter : undefined,
                status: statusFilter !== 'all' ? (statusFilter as OrderStatus) : undefined,
            });
            setOrders(res.items);
            setTotal(res.total);
            if (selectedOrder) {
                const updated = res.items.find((o) => o.id === selectedOrder.id);
                if (updated) setSelectedOrder(updated);
            }
        } catch (err: any) {
            setError(err.response?.data?.detail || 'Error al cargar pedidos');
        } finally {
            setLoading(false);
        }
    }, [page, viewMode, search, deliveryFilter, statusFilter, selectedOrder?.id]);

    useEffect(() => {
        loadOrders();
    }, [loadOrders]);

    const { isConnected } = useRealtimeOrders({
        onOrderCreated: () => loadOrders(),
        onOrderStatusChanged: () => loadOrders(),
    });

    const handleAdvanceStatus = async (order: Order, nextStatus: OrderStatus) => {
        setBusyOrderId(order.id);
        try {
            const updated = await ordersService.updateOrderStatus(order.id, nextStatus);
            setOrders((prev) => prev.map((o) => (o.id === order.id ? updated : o)));
            if (selectedOrder?.id === order.id) setSelectedOrder(updated);
        } catch (err: any) {
            alert(err.response?.data?.detail || 'No se pudo actualizar el estado del pedido');
        } finally {
            setBusyOrderId(null);
        }
    };

    const handleCancelOrder = async (order: Order) => {
        if (!confirm(`¿Cancelar el pedido ${order.order_number}?`)) return;
        await handleAdvanceStatus(order, 'cancelled');
    };

    const handleDownloadPdf = async (orderId: number, type: 'receipt' | 'kitchen') => {
        try {
            await ordersService.downloadTicketPdf(orderId, type);
        } catch (err: any) {
            alert(err.response?.data?.detail || 'No se pudo descargar el PDF');
        }
    };

    const handleAddPayment = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!selectedOrder) return;
        const amount = Number(payAmount);
        if (!amount || amount <= 0) return;

        setPayBusy(true);
        try {
            await ordersService.createPayment(selectedOrder.id, { amount, method: payMethod });
            setPayAmount('');
            const refreshed = await ordersService.getOrder(selectedOrder.id);
            setSelectedOrder(refreshed);
            setOrders((prev) => prev.map((o) => (o.id === refreshed.id ? refreshed : o)));
        } catch (err: any) {
            alert(err.response?.data?.detail || 'Error al registrar pago');
        } finally {
            setPayBusy(false);
        }
    };

    const handleRefund = async (paymentId: number) => {
        const reason = prompt('Motivo del reembolso (opcional):') ?? undefined;
        try {
            await ordersService.refundPayment(paymentId, reason);
            if (selectedOrder) {
                const refreshed = await ordersService.getOrder(selectedOrder.id);
                setSelectedOrder(refreshed);
                setOrders((prev) => prev.map((o) => (o.id === refreshed.id ? refreshed : o)));
            }
        } catch (err: any) {
            alert(err.response?.data?.detail || 'Error al reembolsar pago');
        }
    };

    const groupedByStatus = useMemo(() => {
        const map: Record<string, Order[]> = {
            pending: [],
            confirmed: [],
            preparing: [],
            ready: [],
        };
        for (const o of orders) {
            if (map[o.status]) map[o.status].push(o);
        }
        return map;
    }, [orders]);

    const totalPages = Math.max(1, Math.ceil(total / 25));

    const openDetail = (order: Order) => {
        const paid = order.payments
            .filter((p) => p.status === 'completed')
            .reduce((acc, p) => acc + Number(p.amount), 0);
        const remaining = Math.max(0, Number(order.total) - paid);
        setPayAmount(remaining > 0 ? String(remaining) : '');
        setSelectedOrder(order);
    };

    return (
        <div className="space-y-6 h-[calc(100vh-140px)] flex flex-col">
            {/* Header */}
            <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                    <div className="flex items-center gap-3">
                        <h1 className="text-2xl font-bold text-white">Pedidos y Operaciones</h1>
                        <span
                            className={`text-[11px] font-mono px-2 py-0.5 rounded-full border flex items-center gap-1.5 ${
                                isConnected
                                    ? 'bg-status-success/10 text-status-success border-status-success/30'
                                    : 'bg-white/5 text-text-muted border-border-dark'
                            }`}
                        >
                            <span className={`size-1.5 rounded-full ${isConnected ? 'bg-status-success animate-pulse' : 'bg-gray-500'}`} />
                            {isConnected ? 'En vivo' : 'Offline'}
                        </span>
                    </div>
                    <p className="text-text-muted text-sm">{total} pedido(s) encontrados</p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                    <input
                        type="text"
                        value={search}
                        onChange={(e) => {
                            setPage(1);
                            setSearch(e.target.value);
                        }}
                        placeholder="Buscar # orden..."
                        className="bg-card-dark border border-border-dark rounded-lg px-3 py-1.5 text-sm text-white placeholder-text-muted focus:outline-none focus:border-accent-orange w-40"
                    />
                    <select
                        value={deliveryFilter}
                        onChange={(e) => {
                            setPage(1);
                            setDeliveryFilter(e.target.value);
                        }}
                        className="bg-card-dark border border-border-dark rounded-lg px-3 py-1.5 text-sm text-white focus:outline-none"
                    >
                        <option value="all">Todos los tipos</option>
                        <option value="dine_in">En sitio / Mesa</option>
                        <option value="takeaway">Para llevar</option>
                        <option value="delivery">Domicilio</option>
                    </select>
                    {viewMode === 'list' && (
                        <select
                            value={statusFilter}
                            onChange={(e) => {
                                setPage(1);
                                setStatusFilter(e.target.value);
                            }}
                            className="bg-card-dark border border-border-dark rounded-lg px-3 py-1.5 text-sm text-white focus:outline-none"
                        >
                            <option value="all">Todos los estados</option>
                            {Object.entries(statusLabels).map(([k, label]) => (
                                <option key={k} value={k}>{label}</option>
                            ))}
                        </select>
                    )}
                    <button
                        onClick={loadOrders}
                        className="p-2 rounded-lg bg-card-dark border border-border-dark text-text-muted hover:text-white"
                        title="Refrescar"
                    >
                        <span className="material-symbols-outlined text-[18px]">refresh</span>
                    </button>
                    <div className="flex bg-card-dark rounded-lg p-1 border border-border-dark">
                        <button
                            onClick={() => setViewMode('board')}
                            className={`p-1.5 rounded flex items-center ${viewMode === 'board' ? 'bg-bg-deep text-white' : 'text-text-muted hover:text-white'}`}
                        >
                            <span className="material-symbols-outlined text-[20px]">view_kanban</span>
                        </button>
                        <button
                            onClick={() => setViewMode('list')}
                            className={`p-1.5 rounded flex items-center ${viewMode === 'list' ? 'bg-bg-deep text-white' : 'text-text-muted hover:text-white'}`}
                        >
                            <span className="material-symbols-outlined text-[20px]">view_list</span>
                        </button>
                    </div>
                </div>
            </div>

            {error && (
                <div className="bg-red-500/10 border border-red-500/30 text-red-400 px-4 py-3 rounded-lg text-sm">
                    {error}
                </div>
            )}

            {loading ? (
                <div className="flex-1 flex items-center justify-center">
                    <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-accent-orange" />
                </div>
            ) : viewMode === 'board' ? (
                <div className="flex-1 overflow-x-auto">
                    <div className="flex gap-4 min-w-[1000px] h-full">
                        {KANBAN_COLUMNS.map((col) => {
                            const colOrders = groupedByStatus[col.key] || [];
                            return (
                                <div key={col.key} className="flex-1 flex flex-col gap-3 min-w-[240px]">
                                    <div className="flex items-center justify-between p-3 bg-card-dark/60 rounded-lg border border-border-dark">
                                        <div className="flex items-center gap-2">
                                            <span className={`w-2 h-2 rounded-full ${col.dot}`} />
                                            <span className="font-bold text-xs text-white uppercase tracking-wider">
                                                {statusLabels[col.key] || col.key}
                                            </span>
                                        </div>
                                        <span className="bg-bg-deep text-white text-xs font-bold px-2 py-0.5 rounded-full">
                                            {colOrders.length}
                                        </span>
                                    </div>
                                    <div className="flex-1 overflow-y-auto space-y-3 pr-1">
                                        {colOrders.map((order) => {
                                            const nextStatus = NEXT_STATUS_MAP[order.status];
                                            return (
                                                <div
                                                    key={order.id}
                                                    className="bg-card-dark p-4 rounded-xl border border-border-dark hover:border-accent-orange/40 transition-colors space-y-3"
                                                >
                                                    <div className="flex justify-between items-start">
                                                        <div>
                                                            <h4 className="font-bold text-white font-mono text-sm">{order.order_number}</h4>
                                                            <p className="text-text-muted text-[11px] uppercase">{order.delivery_type}</p>
                                                        </div>
                                                        <span className="text-[11px] text-text-muted font-mono">
                                                            {new Date(order.created_at).toLocaleTimeString('es-CO', { hour: '2-digit', minute: '2-digit' })}
                                                        </span>
                                                    </div>

                                                    <div className="space-y-1">
                                                        {order.items.map((item) => (
                                                            <p key={item.id} className="text-xs text-gray-300">
                                                                <span className="text-accent-orange font-bold">{Number(item.quantity)}x</span> {item.product_name}
                                                                {item.notes ? <span className="text-text-muted italic"> ({item.notes})</span> : null}
                                                            </p>
                                                        ))}
                                                    </div>

                                                    <div className="flex items-center justify-between pt-2 border-t border-border-dark/60">
                                                        <span className="font-bold text-white font-mono text-sm">
                                                            {formatCurrency(order.total)}
                                                        </span>
                                                        <div className="flex items-center gap-1.5">
                                                            <button
                                                                onClick={() => openDetail(order)}
                                                                className="text-[11px] px-2 py-1 rounded bg-bg-deep text-text-muted hover:text-white border border-border-dark"
                                                            >
                                                                Detalle
                                                            </button>
                                                            {nextStatus && (
                                                                <button
                                                                    disabled={busyOrderId === order.id}
                                                                    onClick={() => handleAdvanceStatus(order, nextStatus)}
                                                                    className="text-[11px] px-2 py-1 rounded bg-accent-orange text-white font-semibold hover:opacity-90 disabled:opacity-50"
                                                                >
                                                                    → {statusLabels[nextStatus] || nextStatus}
                                                                </button>
                                                            )}
                                                        </div>
                                                    </div>
                                                </div>
                                            );
                                        })}
                                        {colOrders.length === 0 && (
                                            <p className="text-xs text-text-muted text-center py-6">Sin órdenes</p>
                                        )}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                </div>
            ) : (
                <div className="flex-1 bg-card-dark rounded-xl border border-border-dark overflow-hidden flex flex-col">
                    <div className="flex-1 overflow-auto">
                        <table className="w-full text-left border-collapse">
                            <thead className="bg-[#182334] text-xs uppercase text-text-muted font-semibold sticky top-0">
                                <tr>
                                    <th className="px-4 py-3 border-b border-border-dark">Número</th>
                                    <th className="px-4 py-3 border-b border-border-dark">Fecha</th>
                                    <th className="px-4 py-3 border-b border-border-dark">Tipo</th>
                                    <th className="px-4 py-3 border-b border-border-dark">Estado</th>
                                    <th className="px-4 py-3 border-b border-border-dark text-right">Total</th>
                                    <th className="px-4 py-3 border-b border-border-dark text-right">Acciones</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-border-dark text-sm">
                                {orders.map((order) => {
                                    const nextStatus = NEXT_STATUS_MAP[order.status];
                                    return (
                                        <tr key={order.id} className="hover:bg-white/[0.02]">
                                            <td className="px-4 py-3 text-white font-mono font-semibold">{order.order_number}</td>
                                            <td className="px-4 py-3 text-text-muted text-xs">
                                                {new Date(order.created_at).toLocaleString('es-CO')}
                                            </td>
                                            <td className="px-4 py-3 text-gray-300 text-xs uppercase">{order.delivery_type}</td>
                                            <td className="px-4 py-3 text-xs text-white">{statusLabels[order.status] || order.status}</td>
                                            <td className="px-4 py-3 text-right font-mono text-white">{formatCurrency(order.total)}</td>
                                            <td className="px-4 py-3 text-right space-x-2">
                                                <button
                                                    onClick={() => openDetail(order)}
                                                    className="text-xs text-accent-orange hover:underline"
                                                >
                                                    Detalle
                                                </button>
                                                {nextStatus && (
                                                    <button
                                                        disabled={busyOrderId === order.id}
                                                        onClick={() => handleAdvanceStatus(order, nextStatus)}
                                                        className="text-xs px-2 py-1 rounded bg-accent-orange/20 text-accent-orange hover:bg-accent-orange hover:text-white"
                                                    >
                                                        {statusLabels[nextStatus] || nextStatus}
                                                    </button>
                                                )}
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                    <div className="px-4 py-3 border-t border-border-dark flex items-center justify-between text-xs text-text-muted">
                        <span>Página {page} de {totalPages}</span>
                        <div className="space-x-2">
                            <button
                                disabled={page <= 1}
                                onClick={() => setPage((p) => Math.max(1, p - 1))}
                                className="px-3 py-1 rounded bg-bg-deep border border-border-dark disabled:opacity-40"
                            >
                                Anterior
                            </button>
                            <button
                                disabled={page >= totalPages}
                                onClick={() => setPage((p) => p + 1)}
                                className="px-3 py-1 rounded bg-bg-deep border border-border-dark disabled:opacity-40"
                            >
                                Siguiente
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {/* Order Detail Modal */}
            {selectedOrder && (
                <div className="fixed inset-0 bg-black/70 z-50 flex items-center justify-center p-4">
                    <div className="bg-card-dark border border-border-dark rounded-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6 space-y-5">
                        <div className="flex justify-between items-start">
                            <div>
                                <h2 className="text-xl font-bold text-white font-mono">{selectedOrder.order_number}</h2>
                                <p className="text-xs text-text-muted">
                                    Estado: <span className="text-white font-semibold">{statusLabels[selectedOrder.status] || selectedOrder.status}</span> • {selectedOrder.delivery_type}
                                </p>
                            </div>
                            <button onClick={() => setSelectedOrder(null)} className="text-text-muted hover:text-white">
                                <span className="material-symbols-outlined">close</span>
                            </button>
                        </div>

                        <div className="flex flex-wrap gap-2">
                            <button
                                onClick={() => handleDownloadPdf(selectedOrder.id, 'receipt')}
                                className="text-xs px-3 py-1.5 rounded-lg bg-bg-deep border border-border-dark text-white hover:border-accent-orange"
                            >
                                Descargar Ticket PDF
                            </button>
                            {hasKitchen && (
                                <button
                                    onClick={() => handleDownloadPdf(selectedOrder.id, 'kitchen')}
                                    className="text-xs px-3 py-1.5 rounded-lg bg-bg-deep border border-border-dark text-white hover:border-accent-orange"
                                >
                                    Descargar Comanda PDF
                                </button>
                            )}
                            {hasWompi && selectedOrder.status !== 'cancelled' && (
                                <button
                                    disabled={wompiBusy}
                                    onClick={async () => {
                                        setWompiBusy(true);
                                        try {
                                            const session = await wompiService.createCheckout(selectedOrder.id);
                                            setWompiLink(session);
                                        } catch (err: any) {
                                            alert(err.response?.data?.detail || 'No se pudo generar el link Wompi');
                                        } finally {
                                            setWompiBusy(false);
                                        }
                                    }}
                                    className="text-xs px-3 py-1.5 rounded-lg bg-accent-orange/15 border border-accent-orange/40 text-accent-orange font-semibold hover:bg-accent-orange/25"
                                >
                                    {wompiBusy ? 'Generando...' : 'Cobrar con Link Wompi'}
                                </button>
                            )}
                            {selectedOrder.status !== 'cancelled' && selectedOrder.status !== 'delivered' && (
                                <button
                                    onClick={() => handleCancelOrder(selectedOrder)}
                                    className="text-xs px-3 py-1.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 hover:bg-red-500/20"
                                >
                                    Cancelar Pedido
                                </button>
                            )}
                        </div>

                        {wompiLink && wompiLink.order_id === selectedOrder.id && (
                            <div className="bg-bg-deep border border-accent-orange/40 rounded-xl p-3 text-xs space-y-2">
                                <div className="flex items-center justify-between">
                                    <span className="font-bold text-accent-orange">
                                        Link Wompi ({wompiLink.reference}) — {formatCurrency(wompiLink.amount)}
                                    </span>
                                    <button
                                        onClick={() => setWompiLink(null)}
                                        className="text-text-muted hover:text-white"
                                    >
                                        Cerrar
                                    </button>
                                </div>
                                <div className="flex flex-wrap gap-2">
                                    <a
                                        href={wompiLink.checkout_url}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="px-3 py-1.5 rounded-lg bg-accent-orange text-white font-semibold"
                                    >
                                        Abrir Web Checkout
                                    </a>
                                    <button
                                        onClick={() => navigator.clipboard?.writeText(wompiLink.checkout_url)}
                                        className="px-3 py-1.5 rounded-lg bg-card-dark border border-border-dark text-white"
                                    >
                                        Copiar URL
                                    </button>
                                    {wompiLink.environment === 'sandbox' && (
                                        <button
                                            onClick={async () => {
                                                await wompiService.simulateSandbox(wompiLink.reference, 'APPROVED');
                                                const refreshed = await ordersService.getOrder(selectedOrder.id);
                                                setSelectedOrder(refreshed);
                                                setOrders((prev) =>
                                                    prev.map((o) => (o.id === refreshed.id ? refreshed : o))
                                                );
                                                setWompiLink(null);
                                            }}
                                            className="px-3 py-1.5 rounded-lg bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-semibold"
                                        >
                                            Simular Aprobado (Sandbox)
                                        </button>
                                    )}
                                </div>
                            </div>
                        )}

                        {/* Items */}
                        <div className="bg-bg-deep rounded-xl p-4 border border-border-dark space-y-2">
                            <h3 className="text-xs uppercase font-bold text-text-muted mb-2">Ítems</h3>
                            {selectedOrder.items.map((item) => (
                                <div key={item.id} className="flex justify-between text-sm">
                                    <div>
                                        <span className="text-white">{Number(item.quantity)}x {item.product_name}</span>
                                        {item.notes && <p className="text-xs text-text-muted">{item.notes}</p>}
                                    </div>
                                    <span className="font-mono text-white">{formatCurrency(item.subtotal)}</span>
                                </div>
                            ))}
                            <div className="pt-2 border-t border-border-dark text-xs space-y-1">
                                <div className="flex justify-between text-text-muted"><span>Subtotal</span><span>{formatCurrency(selectedOrder.subtotal)}</span></div>
                                {Number(selectedOrder.discount_total ?? 0) > 0 && (
                                    <div className="flex justify-between text-emerald-400">
                                        <span>Descuento {selectedOrder.discount_code ? `(${selectedOrder.discount_code})` : ''}</span>
                                        <span>-{formatCurrency(selectedOrder.discount_total)}</span>
                                    </div>
                                )}
                                <div className="flex justify-between text-text-muted"><span>Impuestos</span><span>{formatCurrency(selectedOrder.tax_total)}</span></div>
                                {Number(selectedOrder.delivery_fee) > 0 && (
                                    <div className="flex justify-between text-text-muted"><span>Domicilio</span><span>{formatCurrency(selectedOrder.delivery_fee)}</span></div>
                                )}
                                <div className="flex justify-between text-white font-bold text-sm pt-1"><span>Total</span><span className="font-mono">{formatCurrency(selectedOrder.total)}</span></div>
                            </div>
                        </div>

                        {/* Payments */}
                        <div className="space-y-3">
                            <h3 className="text-xs uppercase font-bold text-text-muted">Pagos Registrados</h3>
                            {selectedOrder.payments.length === 0 ? (
                                <p className="text-xs text-text-muted">Sin pagos registrados.</p>
                            ) : (
                                <div className="space-y-2">
                                    {selectedOrder.payments.map((p) => (
                                        <div key={p.id} className="flex items-center justify-between p-3 rounded-lg bg-bg-deep border border-border-dark text-xs">
                                            <div>
                                                <span className="text-white font-semibold uppercase">{p.method}</span>
                                                <span className={`ml-2 px-1.5 py-0.5 rounded ${p.status === 'refunded' ? 'bg-red-500/20 text-red-400' : 'bg-emerald-500/20 text-emerald-400'}`}>
                                                    {p.status}
                                                </span>
                                            </div>
                                            <div className="flex items-center gap-3">
                                                <span className="font-mono text-white font-bold">{formatCurrency(p.amount)}</span>
                                                {p.status === 'completed' && (
                                                    <button
                                                        onClick={() => handleRefund(p.id)}
                                                        className="text-red-400 hover:underline"
                                                    >
                                                        Reembolsar
                                                    </button>
                                                )}
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            )}

                            {selectedOrder.status !== 'cancelled' && (
                                <form onSubmit={handleAddPayment} className="flex flex-wrap gap-2 pt-2">
                                    <input
                                        type="number"
                                        step="0.01"
                                        min="1"
                                        value={payAmount}
                                        onChange={(e) => setPayAmount(e.target.value)}
                                        placeholder="Monto a pagar"
                                        className="flex-1 min-w-[140px] bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                        required
                                    />
                                    <select
                                        value={payMethod}
                                        onChange={(e) => setPayMethod(e.target.value as PaymentMethod)}
                                        className="bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                    >
                                        {PAYMENT_METHODS.map((m) => (
                                            <option key={m.value} value={m.value}>{m.label}</option>
                                        ))}
                                    </select>
                                    <button
                                        type="submit"
                                        disabled={payBusy}
                                        className="px-4 py-2 rounded-lg bg-accent-orange text-white text-sm font-semibold hover:opacity-90 disabled:opacity-50"
                                    >
                                        {payBusy ? 'Guardando...' : 'Registrar Pago'}
                                    </button>
                                </form>
                            )}
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
};
