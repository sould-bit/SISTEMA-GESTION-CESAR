import { useCallback, useEffect, useState } from 'react';
import {
    CrmAnalytics,
    CrmCustomer,
    crmService,
    CustomerSegment,
    Promotion,
} from './crm.service';

const SEGMENT_BADGE: Record<CustomerSegment, string> = {
    vip: 'bg-accent-orange/15 text-accent-orange border-accent-orange/40',
    recurrent: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    new: 'bg-blue-500/15 text-blue-400 border-blue-500/30',
    at_risk: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
    inactive: 'bg-gray-500/15 text-gray-400 border-gray-500/30',
};

const TARGET_SEGMENT_LABELS: Record<string, string> = {
    all: 'Todos los clientes',
    vip: 'Exclusivo VIP',
    recurrent: 'Recurrentes y VIP',
    at_risk: 'Reactivación (En Riesgo)',
    new: 'Bienvenida (Nuevos)',
};

export const CrmPage = () => {
    const [tab, setTab] = useState<'customers' | 'promotions'>('customers');
    const [analytics, setAnalytics] = useState<CrmAnalytics | null>(null);
    const [customers, setCustomers] = useState<CrmCustomer[]>([]);
    const [promotions, setPromotions] = useState<Promotion[]>([]);
    const [loading, setLoading] = useState(true);

    const [segmentFilter, setSegmentFilter] = useState<string>('all');
    const [search, setSearch] = useState('');
    const [selectedCustomer, setSelectedCustomer] = useState<CrmCustomer | null>(null);
    const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

    // Quick create customer
    const [showNewCustomer, setShowNewCustomer] = useState(false);
    const [newPhone, setNewPhone] = useState('');
    const [newName, setNewName] = useState('');
    const [newEmail, setNewEmail] = useState('');
    const [newNotes, setNewNotes] = useState('');
    const [savingCust, setSavingCust] = useState(false);

    // Create promotion form
    const [promoCode, setPromoCode] = useState('');
    const [promoName, setPromoName] = useState('');
    const [promoType, setPromoType] = useState<'percentage' | 'fixed'>('percentage');
    const [promoValue, setPromoValue] = useState('15');
    const [promoMinAmount, setPromoMinAmount] = useState('0');
    const [promoSegment, setPromoSegment] = useState<'all' | 'vip' | 'recurrent' | 'at_risk' | 'new'>('all');
    const [promoMinOrders, setPromoMinOrders] = useState('0');
    const [savingPromo, setSavingPromo] = useState(false);

    const formatCurrency = (val: number | string | undefined) => {
        const num = Number(val ?? 0);
        return new Intl.NumberFormat('es-CO', {
            style: 'currency',
            currency: 'COP',
            maximumFractionDigits: 0,
        }).format(Number.isFinite(num) ? num : 0);
    };

    const loadData = useCallback(async () => {
        setLoading(true);
        const [aRes, cRes, pRes] = await Promise.allSettled([
            crmService.getAnalytics(),
            crmService.listCustomers({
                segment: segmentFilter !== 'all' ? segmentFilter : undefined,
                search: search.trim() || undefined,
            }),
            crmService.listPromotions(false),
        ]);
        if (aRes.status === 'fulfilled') setAnalytics(aRes.value);
        if (cRes.status === 'fulfilled') setCustomers(cRes.value);
        if (pRes.status === 'fulfilled') setPromotions(pRes.value);
        setLoading(false);
    }, [segmentFilter, search]);

    useEffect(() => {
        loadData();
    }, [loadData]);

    const openCustomerDetail = async (id: number) => {
        try {
            const detail = await crmService.getCustomerDetail(id);
            setSelectedCustomer(detail);
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudo cargar el detalle del cliente',
            });
        }
    };

    const handleCreateCustomer = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!newPhone.trim() || !newName.trim()) return;
        setSavingCust(true);
        setFeedback(null);
        try {
            await crmService.createCustomer({
                phone: newPhone.trim(),
                full_name: newName.trim(),
                email: newEmail.trim() || undefined,
                notes: newNotes.trim() || undefined,
            });
            setNewPhone('');
            setNewName('');
            setNewEmail('');
            setNewNotes('');
            setShowNewCustomer(false);
            setFeedback({ type: 'ok', text: 'Cliente registrado en el CRM.' });
            await loadData();
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'Error al registrar cliente',
            });
        } finally {
            setSavingCust(false);
        }
    };

    const handleCreatePromotion = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!promoCode.trim() || !promoName.trim() || Number(promoValue) <= 0) return;
        setSavingPromo(true);
        setFeedback(null);
        try {
            await crmService.createPromotion({
                code: promoCode.trim().toUpperCase(),
                name: promoName.trim(),
                discount_type: promoType,
                discount_value: Number(promoValue),
                min_order_amount: Number(promoMinAmount) || 0,
                target_segment: promoSegment,
                min_loyalty_orders: Number(promoMinOrders) || 0,
            });
            setPromoCode('');
            setPromoName('');
            setPromoValue('15');
            setPromoMinAmount('0');
            setPromoMinOrders('0');
            setFeedback({ type: 'ok', text: 'Promoción creada y lista para aplicar en POS.' });
            await loadData();
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudo crear la promoción (verifica permisos de gerente/admin)',
            });
        } finally {
            setSavingPromo(false);
        }
    };

    const handleTogglePromotion = async (promo: Promotion) => {
        try {
            await crmService.updatePromotion(promo.id, { is_active: !promo.is_active });
            await loadData();
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudo actualizar la promoción',
            });
        }
    };

    const buildWhatsAppLink = (cust: CrmCustomer, promo?: Promotion) => {
        const cleanPhone = cust.phone.replace(/\D/g, '');
        const fullPhone = cleanPhone.startsWith('57') ? cleanPhone : `57${cleanPhone}`;
        const msg = promo
            ? `¡Hola ${cust.full_name}! Tenemos un beneficio especial para ti: usa el código *${promo.code}* (${promo.name}) en tu próximo pedido.`
            : `¡Hola ${cust.full_name}! Gracias por preferirnos. Tienes *${cust.loyalty_points} puntos* acumulados para tu próxima visita.`;
        return `https://wa.me/${fullPhone}?text=${encodeURIComponent(msg)}`;
    };

    return (
        <div className="space-y-6">
            {/* Header */}
            <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                    <h1 className="text-2xl font-bold text-white">CRM, Fidelización & Promociones</h1>
                    <p className="text-sm text-text-muted">
                        Segmentación automática por recurrencia, análisis de clientes y campañas basadas en datos
                    </p>
                </div>
                <div className="flex gap-2">
                    <button
                        onClick={() => setShowNewCustomer((v) => !v)}
                        className="px-4 py-2 rounded-xl bg-accent-orange text-white text-xs font-bold hover:opacity-90 flex items-center gap-1.5"
                    >
                        <span className="material-symbols-outlined text-[18px]">person_add</span>
                        Registrar Cliente
                    </button>
                </div>
            </div>

            {feedback && (
                <div
                    className={`p-3.5 rounded-xl text-sm border ${
                        feedback.type === 'ok'
                            ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
                            : 'bg-red-500/10 border-red-500/30 text-red-400'
                    }`}
                >
                    {feedback.text}
                </div>
            )}

            {/* Quick new customer drawer */}
            {showNewCustomer && (
                <form
                    onSubmit={handleCreateCustomer}
                    className="bg-card-dark border border-accent-orange/40 rounded-2xl p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end"
                >
                    <div>
                        <label className="block text-xs text-text-muted mb-1">Celular *</label>
                        <input
                            type="tel"
                            required
                            value={newPhone}
                            onChange={(e) => setNewPhone(e.target.value)}
                            placeholder="3001234567"
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                        />
                    </div>
                    <div>
                        <label className="block text-xs text-text-muted mb-1">Nombre completo *</label>
                        <input
                            type="text"
                            required
                            value={newName}
                            onChange={(e) => setNewName(e.target.value)}
                            placeholder="Valentina Gómez"
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                        />
                    </div>
                    <div>
                        <label className="block text-xs text-text-muted mb-1">Correo (opcional)</label>
                        <input
                            type="email"
                            value={newEmail}
                            onChange={(e) => setNewEmail(e.target.value)}
                            placeholder="cliente@correo.com"
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                        />
                    </div>
                    <div>
                        <label className="block text-xs text-text-muted mb-1">Preferencias / Notas</label>
                        <input
                            type="text"
                            value={newNotes}
                            onChange={(e) => setNewNotes(e.target.value)}
                            placeholder="Ej. Cholado con extra helado"
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                        />
                    </div>
                    <div className="flex gap-2">
                        <button
                            type="submit"
                            disabled={savingCust}
                            className="flex-1 py-2 rounded-lg bg-accent-orange text-white text-xs font-bold"
                        >
                            {savingCust ? 'Guardando...' : 'Guardar'}
                        </button>
                        <button
                            type="button"
                            onClick={() => setShowNewCustomer(false)}
                            className="px-3 py-2 rounded-lg bg-bg-deep border border-border-dark text-xs text-text-muted"
                        >
                            Cerrar
                        </button>
                    </div>
                </form>
            )}

            {/* KPI Cards */}
            {analytics && (
                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
                    <div className="bg-card-dark border border-border-dark rounded-xl p-4">
                        <p className="text-xs text-text-muted">Tasa de Recurrencia</p>
                        <p className="text-2xl font-bold font-mono text-emerald-400 mt-1">
                            {analytics.retention_rate_pct}%
                        </p>
                        <p className="text-xs text-text-muted mt-1">
                            {analytics.repeat_customers} de {analytics.customers_with_orders} compradores han vuelto
                        </p>
                    </div>
                    <div className="bg-card-dark border border-border-dark rounded-xl p-4">
                        <p className="text-xs text-text-muted">Ventas a Clientes Identificados</p>
                        <p className="text-2xl font-bold font-mono text-white mt-1">
                            {formatCurrency(analytics.identified_revenue)}
                        </p>
                        <p className="text-xs text-text-muted mt-1">
                            {analytics.identified_orders_count} órdenes • Ticket prom.{' '}
                            <span className="font-mono text-gray-200">
                                {formatCurrency(analytics.avg_ticket_identified)}
                            </span>
                        </p>
                    </div>
                    <div className="bg-card-dark border border-border-dark rounded-xl p-4">
                        <p className="text-xs text-text-muted">Clientes VIP & En Riesgo</p>
                        <div className="flex items-baseline gap-3 mt-1">
                            <span className="text-2xl font-bold font-mono text-accent-orange">
                                {analytics.segments.vip || 0} VIP
                            </span>
                            <span className="text-sm font-mono text-amber-400">
                                {analytics.segments.at_risk || 0} en riesgo
                            </span>
                        </div>
                        <p className="text-xs text-text-muted mt-1">
                            {analytics.total_customers} clientes registrados en total
                        </p>
                    </div>
                    <div className="bg-card-dark border border-border-dark rounded-xl p-4">
                        <p className="text-xs text-text-muted">Promociones Activas</p>
                        <p className="text-2xl font-bold font-mono text-white mt-1">
                            {analytics.active_promotions_count}
                        </p>
                        <p className="text-xs text-text-muted mt-1">
                            Descuentos otorgados:{' '}
                            <span className="font-mono text-emerald-400">
                                {formatCurrency(analytics.total_discounts_granted)}
                            </span>
                        </p>
                    </div>
                </div>
            )}

            {/* Actionable Insights */}
            {analytics && analytics.recommendations.length > 0 && (
                <div className="bg-card-dark border border-accent-orange/30 rounded-2xl p-4 space-y-2">
                    <div className="flex items-center gap-2 text-accent-orange text-xs font-bold uppercase tracking-wider">
                        <span className="material-symbols-outlined text-[18px]">auto_awesome</span>
                        Decisiones sugeridas por tus datos
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        {analytics.recommendations.map((rec, idx) => (
                            <div
                                key={idx}
                                className="bg-bg-deep/70 border border-border-dark rounded-xl p-3 space-y-1"
                            >
                                <p className="text-xs font-bold text-white">{rec.title}</p>
                                <p className="text-xs text-text-muted">{rec.action}</p>
                            </div>
                        ))}
                    </div>
                </div>
            )}

            {/* Tabs */}
            <div className="flex gap-2 border-b border-border-dark pb-3">
                <button
                    onClick={() => setTab('customers')}
                    className={`px-4 py-2 rounded-lg text-xs font-semibold flex items-center gap-2 border ${
                        tab === 'customers'
                            ? 'bg-accent-orange/15 text-accent-orange border-accent-orange/40'
                            : 'bg-card-dark text-text-muted border-border-dark hover:text-white'
                    }`}
                >
                    <span className="material-symbols-outlined text-[18px]">groups</span>
                    Base de Clientes ({customers.length})
                </button>
                <button
                    onClick={() => setTab('promotions')}
                    className={`px-4 py-2 rounded-lg text-xs font-semibold flex items-center gap-2 border ${
                        tab === 'promotions'
                            ? 'bg-accent-orange/15 text-accent-orange border-accent-orange/40'
                            : 'bg-card-dark text-text-muted border-border-dark hover:text-white'
                    }`}
                >
                    <span className="material-symbols-outlined text-[18px]">local_offer</span>
                    Promociones & Cupones ({promotions.length})
                </button>
            </div>

            {tab === 'customers' ? (
                <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
                    <div className="xl:col-span-2 space-y-4">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                            <div className="flex flex-wrap gap-1.5">
                                {[
                                    { id: 'all', label: 'Todos' },
                                    { id: 'vip', label: 'VIP' },
                                    { id: 'recurrent', label: 'Recurrentes' },
                                    { id: 'new', label: 'Nuevos' },
                                    { id: 'at_risk', label: 'En Riesgo' },
                                    { id: 'inactive', label: 'Inactivos' },
                                ].map((seg) => (
                                    <button
                                        key={seg.id}
                                        onClick={() => setSegmentFilter(seg.id)}
                                        className={`px-3 py-1.5 rounded-full text-xs font-semibold border ${
                                            segmentFilter === seg.id
                                                ? 'bg-accent-orange text-white border-accent-orange'
                                                : 'bg-card-dark text-text-muted border-border-dark hover:text-white'
                                        }`}
                                    >
                                        {seg.label}
                                    </button>
                                ))}
                            </div>

                            <input
                                type="text"
                                value={search}
                                onChange={(e) => setSearch(e.target.value)}
                                placeholder="Buscar por nombre o celular..."
                                className="bg-card-dark border border-border-dark rounded-lg px-3 py-1.5 text-xs text-white w-60 focus:outline-none focus:border-accent-orange"
                            />
                        </div>

                        <div className="bg-card-dark border border-border-dark rounded-2xl overflow-hidden">
                            {loading ? (
                                <div className="flex justify-center py-14">
                                    <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-accent-orange" />
                                </div>
                            ) : (
                                <div className="overflow-x-auto">
                                    <table className="w-full text-sm text-left">
                                        <thead className="bg-bg-deep/50 text-text-muted text-xs uppercase">
                                            <tr>
                                                <th className="px-4 py-3">Cliente</th>
                                                <th className="px-4 py-3">Segmento</th>
                                                <th className="px-4 py-3 text-center">Visitas</th>
                                                <th className="px-4 py-3 text-right">Total Gastado</th>
                                                <th className="px-4 py-3">Favorito</th>
                                                <th className="px-4 py-3 text-right">Puntos</th>
                                            </tr>
                                        </thead>
                                        <tbody className="divide-y divide-border-dark/60">
                                            {customers.map((c) => (
                                                <tr
                                                    key={c.id}
                                                    onClick={() => openCustomerDetail(c.id)}
                                                    className={`cursor-pointer hover:bg-white/5 transition-colors ${
                                                        selectedCustomer?.id === c.id ? 'bg-accent-orange/10' : ''
                                                    }`}
                                                >
                                                    <td className="px-4 py-3">
                                                        <p className="font-semibold text-white">{c.full_name}</p>
                                                        <p className="text-xs font-mono text-text-muted">{c.phone}</p>
                                                    </td>
                                                    <td className="px-4 py-3">
                                                        <span
                                                            className={`text-[11px] px-2.5 py-0.5 rounded-full border font-semibold ${
                                                                SEGMENT_BADGE[c.segment] || SEGMENT_BADGE.inactive
                                                            }`}
                                                        >
                                                            {c.segment_label}
                                                        </span>
                                                    </td>
                                                    <td className="px-4 py-3 text-center font-mono text-white">
                                                        {c.orders_count}
                                                    </td>
                                                    <td className="px-4 py-3 text-right font-mono font-semibold text-white">
                                                        {formatCurrency(c.total_spent)}
                                                    </td>
                                                    <td className="px-4 py-3 text-xs text-gray-300 truncate max-w-[150px]">
                                                        {c.favorite_product || '—'}
                                                    </td>
                                                    <td className="px-4 py-3 text-right font-mono text-accent-orange font-bold">
                                                        {c.loyalty_points} pts
                                                    </td>
                                                </tr>
                                            ))}
                                            {customers.length === 0 && (
                                                <tr>
                                                    <td colSpan={6} className="px-4 py-12 text-center text-text-muted">
                                                        No se encontraron clientes en este segmento.
                                                    </td>
                                                </tr>
                                            )}
                                        </tbody>
                                    </table>
                                </div>
                            )}
                        </div>
                    </div>

                    {/* Customer 360 Side Card */}
                    <div className="bg-card-dark border border-border-dark rounded-2xl p-5 h-fit space-y-4">
                        {selectedCustomer ? (
                            <>
                                <div className="flex items-start justify-between gap-2">
                                    <div>
                                        <span
                                            className={`text-[10px] px-2 py-0.5 rounded-full border font-bold ${
                                                SEGMENT_BADGE[selectedCustomer.segment]
                                            }`}
                                        >
                                            {selectedCustomer.segment_label}
                                        </span>
                                        <h3 className="text-lg font-bold text-white mt-1.5">
                                            {selectedCustomer.full_name}
                                        </h3>
                                        <p className="text-xs font-mono text-text-muted">{selectedCustomer.phone}</p>
                                    </div>
                                    <div className="text-right">
                                        <p className="text-xs text-text-muted">Puntos</p>
                                        <p className="text-lg font-bold font-mono text-accent-orange">
                                            {selectedCustomer.loyalty_points}
                                        </p>
                                    </div>
                                </div>

                                <div className="grid grid-cols-2 gap-2 text-xs">
                                    <div className="bg-bg-deep rounded-xl p-3 border border-border-dark">
                                        <p className="text-text-muted">Total histórico</p>
                                        <p className="text-sm font-bold font-mono text-white mt-0.5">
                                            {formatCurrency(selectedCustomer.total_spent)}
                                        </p>
                                    </div>
                                    <div className="bg-bg-deep rounded-xl p-3 border border-border-dark">
                                        <p className="text-text-muted">Ticket promedio</p>
                                        <p className="text-sm font-bold font-mono text-white mt-0.5">
                                            {formatCurrency(selectedCustomer.average_ticket)}
                                        </p>
                                    </div>
                                </div>

                                {selectedCustomer.favorite_product && (
                                    <div className="bg-bg-deep/70 rounded-xl p-3 border border-border-dark text-xs">
                                        <span className="text-text-muted">Producto favorito: </span>
                                        <span className="text-white font-semibold">
                                            {selectedCustomer.favorite_product}
                                        </span>
                                    </div>
                                )}

                                {selectedCustomer.notes && (
                                    <p className="text-xs text-gray-300 bg-bg-deep/50 p-3 rounded-xl border border-border-dark">
                                        {selectedCustomer.notes}
                                    </p>
                                )}

                                {/* Direct WhatsApp Campaign Action */}
                                <div className="space-y-2 pt-1">
                                    <p className="text-xs font-semibold text-gray-300">
                                        Acción rápida de fidelización (WhatsApp)
                                    </p>
                                    <a
                                        href={buildWhatsAppLink(
                                            selectedCustomer,
                                            promotions.find((p) => p.is_active)
                                        )}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="w-full py-2.5 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold flex items-center justify-center gap-2"
                                    >
                                        <span className="material-symbols-outlined text-[18px]">send</span>
                                        Enviar Cupón / Puntos por WhatsApp
                                    </a>
                                </div>

                                {/* Order history */}
                                <div className="space-y-2 pt-2 border-t border-border-dark">
                                    <p className="text-xs font-semibold text-text-muted uppercase">
                                        Historial Reciente ({selectedCustomer.recent_orders?.length || 0})
                                    </p>
                                    <div className="space-y-1.5 max-h-56 overflow-y-auto">
                                        {(selectedCustomer.recent_orders || []).map((o) => (
                                            <div
                                                key={o.id}
                                                className="flex items-center justify-between text-xs bg-bg-deep px-3 py-2 rounded-lg border border-border-dark"
                                            >
                                                <div>
                                                    <span className="font-mono font-semibold text-white">
                                                        {o.order_number}
                                                    </span>
                                                    {o.discount_code && (
                                                        <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-400 font-mono">
                                                            {o.discount_code}
                                                        </span>
                                                    )}
                                                </div>
                                                <span className="font-mono text-gray-200">
                                                    {formatCurrency(o.total)}
                                                </span>
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            </>
                        ) : (
                            <div className="text-center py-12 text-xs text-text-muted space-y-2">
                                <span className="material-symbols-outlined text-3xl text-border-dark">
                                    contact_page
                                </span>
                                <p>Selecciona un cliente de la tabla para ver su Perfil 360, favorito e historial.</p>
                            </div>
                        )}
                    </div>
                </div>
            ) : (
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                    {/* Create Promotion Form */}
                    <form
                        onSubmit={handleCreatePromotion}
                        className="bg-card-dark border border-border-dark rounded-2xl p-5 space-y-4 h-fit"
                    >
                        <h2 className="text-base font-bold text-white">Crear Promoción / Cupón</h2>
                        <div className="grid grid-cols-2 gap-3">
                            <div>
                                <label className="block text-xs text-text-muted mb-1">Código *</label>
                                <input
                                    type="text"
                                    required
                                    value={promoCode}
                                    onChange={(e) => setPromoCode(e.target.value.toUpperCase())}
                                    placeholder="CHOLADO15"
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white uppercase"
                                />
                            </div>
                            <div>
                                <label className="block text-xs text-text-muted mb-1">Tipo</label>
                                <select
                                    value={promoType}
                                    onChange={(e) => setPromoType(e.target.value as any)}
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                >
                                    <option value="percentage">Porcentaje (%)</option>
                                    <option value="fixed">Valor fijo ($ COP)</option>
                                </select>
                            </div>
                        </div>

                        <div>
                            <label className="block text-xs text-text-muted mb-1">Nombre campaña *</label>
                            <input
                                type="text"
                                required
                                value={promoName}
                                onChange={(e) => setPromoName(e.target.value)}
                                placeholder="Ej. 15% OFF Clientes Recurrentes"
                                className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                            />
                        </div>

                        <div className="grid grid-cols-2 gap-3">
                            <div>
                                <label className="block text-xs text-text-muted mb-1">
                                    {promoType === 'percentage' ? 'Descuento (%) *' : 'Descuento ($ COP) *'}
                                </label>
                                <input
                                    type="number"
                                    required
                                    min="1"
                                    max={promoType === 'percentage' ? '100' : '1000000'}
                                    value={promoValue}
                                    onChange={(e) => setPromoValue(e.target.value)}
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                                />
                            </div>
                            <div>
                                <label className="block text-xs text-text-muted mb-1">Compra mínima ($)</label>
                                <input
                                    type="number"
                                    min="0"
                                    step="500"
                                    value={promoMinAmount}
                                    onChange={(e) => setPromoMinAmount(e.target.value)}
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                                />
                            </div>
                        </div>

                        <div className="grid grid-cols-2 gap-3">
                            <div>
                                <label className="block text-xs text-text-muted mb-1">Segmento objetivo</label>
                                <select
                                    value={promoSegment}
                                    onChange={(e) => setPromoSegment(e.target.value as any)}
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-xs text-white"
                                >
                                    {Object.entries(TARGET_SEGMENT_LABELS).map(([k, lbl]) => (
                                        <option key={k} value={k}>
                                            {lbl}
                                        </option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="block text-xs text-text-muted mb-1">Mín. compras previas</label>
                                <input
                                    type="number"
                                    min="0"
                                    value={promoMinOrders}
                                    onChange={(e) => setPromoMinOrders(e.target.value)}
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                                />
                            </div>
                        </div>

                        <button
                            type="submit"
                            disabled={savingPromo}
                            className="w-full py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                        >
                            {savingPromo ? 'Creando...' : 'Activar Promoción'}
                        </button>
                    </form>

                    {/* Promotions Grid */}
                    <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-4 content-start">
                        {promotions.map((p) => (
                            <div
                                key={p.id}
                                className="bg-card-dark border border-border-dark rounded-2xl p-4 flex flex-col justify-between gap-3"
                            >
                                <div className="flex items-start justify-between gap-2">
                                    <div>
                                        <span className="font-mono text-xs font-bold px-2.5 py-1 rounded-lg bg-accent-orange/15 text-accent-orange border border-accent-orange/30">
                                            {p.code}
                                        </span>
                                        <h3 className="text-sm font-bold text-white mt-2">{p.name}</h3>
                                    </div>
                                    <span className="text-lg font-bold font-mono text-emerald-400">
                                        {p.discount_type === 'percentage'
                                            ? `-${Number(p.discount_value)}%`
                                            : `-${formatCurrency(p.discount_value)}`}
                                    </span>
                                </div>

                                <div className="text-xs text-text-muted space-y-1">
                                    <p>Segmento: {TARGET_SEGMENT_LABELS[p.target_segment] || p.target_segment}</p>
                                    {Number(p.min_order_amount) > 0 && (
                                        <p>Compra mínima: {formatCurrency(p.min_order_amount)}</p>
                                    )}
                                    <p className="font-mono text-gray-300">Usado {p.times_used} vez/veces</p>
                                </div>

                                <div className="flex items-center justify-between pt-2 border-t border-border-dark">
                                    <span
                                        className={`text-[11px] font-semibold ${
                                            p.is_active ? 'text-emerald-400' : 'text-gray-400'
                                        }`}
                                    >
                                        {p.is_active ? 'Activa en POS' : 'Pausada'}
                                    </span>
                                    <button
                                        onClick={() => handleTogglePromotion(p)}
                                        className="text-xs px-3 py-1 rounded-lg bg-bg-deep border border-border-dark text-gray-200 hover:border-accent-orange"
                                    >
                                        {p.is_active ? 'Pausar' : 'Activar'}
                                    </button>
                                </div>
                            </div>
                        ))}
                        {promotions.length === 0 && (
                            <p className="col-span-full text-center text-text-muted text-sm py-12">
                                No hay promociones creadas todavía.
                            </p>
                        )}
                    </div>
                </div>
            )}
        </div>
    );
};
