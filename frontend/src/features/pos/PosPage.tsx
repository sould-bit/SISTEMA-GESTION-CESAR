import { useEffect, useMemo, useState } from 'react';
import { api } from '../../lib/api';
import { useAppSelector } from '../../stores/store';
import {
    ordersService,
    Order,
    PaymentMethod,
} from '../orders/orders.service';
import { BranchService, Branch } from '../branches/branch.service';

interface PosProduct {
    id: number;
    name: string;
    price: number | string;
    tax_rate?: number | string;
    category_id?: number | null;
    image_url?: string | null;
    is_active: boolean;
}

interface PosCategory {
    id: number;
    name: string;
}

interface PosModifier {
    id: number;
    name: string;
    extra_price: number | string;
    is_active: boolean;
}

interface CartLine {
    key: string;
    product: PosProduct;
    quantity: number;
    modifiers: number[];
    notes: string;
}

const PAYMENT_METHODS: { value: PaymentMethod; label: string }[] = [
    { value: 'cash', label: 'Efectivo' },
    { value: 'card', label: 'Tarjeta' },
    { value: 'transfer', label: 'Transferencia' },
    { value: 'nequi', label: 'Nequi' },
    { value: 'daviplata', label: 'Daviplata' },
];

export const PosPage = () => {
    const user = useAppSelector((s) => s.auth.user);
    const [products, setProducts] = useState<PosProduct[]>([]);
    const [categories, setCategories] = useState<PosCategory[]>([]);
    const [modifiers, setModifiers] = useState<PosModifier[]>([]);
    const [branches, setBranches] = useState<Branch[]>([]);
    const [loading, setLoading] = useState(true);

    const [selectedCategoryId, setSelectedCategoryId] = useState<number | 'all'>('all');
    const [search, setSearch] = useState('');

    // Order config
    const [branchId, setBranchId] = useState<number>(user?.branch_id || 0);
    const [deliveryType, setDeliveryType] = useState<'dine_in' | 'takeaway' | 'delivery'>('dine_in');
    const [deliveryAddress, setDeliveryAddress] = useState('');
    const [deliveryNotes, setDeliveryNotes] = useState('');
    const [deliveryFee, setDeliveryFee] = useState('0');
    const [customerNotes, setCustomerNotes] = useState('');

    const [payNow, setPayNow] = useState(true);
    const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>('cash');

    const [cart, setCart] = useState<CartLine[]>([]);
    const [submitting, setSubmitting] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [createdOrder, setCreatedOrder] = useState<Order | null>(null);

    const formatCurrency = (val: number | string | undefined) => {
        const num = Number(val ?? 0);
        return new Intl.NumberFormat('es-CO', {
            style: 'currency',
            currency: 'COP',
            maximumFractionDigits: 0,
        }).format(Number.isFinite(num) ? num : 0);
    };

    useEffect(() => {
        const load = async () => {
            setLoading(true);
            try {
                const [prodRes, catRes, modRes, brRes] = await Promise.allSettled([
                    api.get<PosProduct[]>('/products/'),
                    api.get<PosCategory[]>('/categories/'),
                    api.get<PosModifier[]>('/modifiers/'),
                    BranchService.list(false),
                ]);

                if (prodRes.status === 'fulfilled') setProducts(prodRes.value.data.filter((p) => p.is_active));
                if (catRes.status === 'fulfilled') setCategories(catRes.value.data);
                if (modRes.status === 'fulfilled') setModifiers(modRes.value.data.filter((m) => m.is_active));
                if (brRes.status === 'fulfilled') {
                    const list = brRes.value.items || [];
                    setBranches(list);
                    if (!user?.branch_id && list.length > 0) {
                        const main = list.find((b) => b.is_main) || list[0];
                        setBranchId(main.id);
                    }
                }
            } finally {
                setLoading(false);
            }
        };
        load();
    }, [user?.branch_id]);

    const filteredProducts = useMemo(() => {
        return products.filter((p) => {
            const matchCat = selectedCategoryId === 'all' || p.category_id === selectedCategoryId;
            const matchSearch = !search.trim() || p.name.toLowerCase().includes(search.toLowerCase());
            return matchCat && matchSearch;
        });
    }, [products, selectedCategoryId, search]);

    const modMap = useMemo(() => {
        const m = new Map<number, PosModifier>();
        modifiers.forEach((mod) => m.set(mod.id, mod));
        return m;
    }, [modifiers]);

    const addToCart = (product: PosProduct) => {
        setCart((prev) => [
            ...prev,
            {
                key: `${product.id}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
                product,
                quantity: 1,
                modifiers: [],
                notes: '',
            },
        ]);
    };

    const updateLine = (key: string, patch: Partial<CartLine>) => {
        setCart((prev) => prev.map((l) => (l.key === key ? { ...l, ...patch } : l)));
    };

    const toggleModifier = (key: string, modId: number) => {
        setCart((prev) =>
            prev.map((l) => {
                if (l.key !== key) return l;
                const exists = l.modifiers.includes(modId);
                return {
                    ...l,
                    modifiers: exists ? l.modifiers.filter((id) => id !== modId) : [...l.modifiers, modId],
                };
            })
        );
    };

    const removeLine = (key: string) => {
        setCart((prev) => prev.filter((l) => l.key !== key));
    };

    const totals = useMemo(() => {
        let subtotal = 0;
        let tax = 0;
        for (const line of cart) {
            const base = Number(line.product.price) * line.quantity;
            const modsExtra = line.modifiers.reduce(
                (acc, id) => acc + Number(modMap.get(id)?.extra_price ?? 0),
                0
            ) * line.quantity;
            const lineSub = base + modsExtra;
            const rate = Number(line.product.tax_rate ?? 0);
            subtotal += lineSub;
            tax += lineSub * rate;
        }
        const fee = deliveryType === 'delivery' ? Math.max(0, Number(deliveryFee) || 0) : 0;
        return { subtotal, tax, fee, total: subtotal + tax + fee };
    }, [cart, modMap, deliveryType, deliveryFee]);

    const handleSubmit = async () => {
        if (cart.length === 0) return;
        const effectiveBranchId = branchId || user?.branch_id;
        if (!effectiveBranchId) {
            setError('Selecciona una sucursal válida para crear el pedido.');
            return;
        }
        if (deliveryType === 'delivery' && !deliveryAddress.trim()) {
            setError('Ingresa la dirección de entrega para pedidos a domicilio.');
            return;
        }

        setSubmitting(true);
        setError(null);
        try {
            const order = await ordersService.createOrder({
                branch_id: effectiveBranchId,
                delivery_type: deliveryType,
                delivery_address: deliveryType === 'delivery' ? deliveryAddress.trim() : undefined,
                delivery_notes: deliveryType === 'delivery' ? deliveryNotes.trim() || undefined : undefined,
                delivery_fee: deliveryType === 'delivery' ? totals.fee : 0,
                customer_notes: customerNotes.trim() || undefined,
                items: cart.map((l) => ({
                    product_id: l.product.id,
                    quantity: l.quantity,
                    modifiers: l.modifiers,
                    notes: l.notes.trim() || undefined,
                })),
                payments: payNow && totals.total > 0 ? [{ amount: totals.total, method: paymentMethod }] : undefined,
            });
            setCreatedOrder(order);
            setCart([]);
            setCustomerNotes('');
            setDeliveryAddress('');
            setDeliveryNotes('');
            setDeliveryFee('0');
        } catch (err: any) {
            setError(err.response?.data?.detail || 'Error al crear el pedido');
        } finally {
            setSubmitting(false);
        }
    };

    if (loading) {
        return (
            <div className="flex items-center justify-center h-96">
                <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-accent-orange" />
            </div>
        );
    }

    return (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 h-[calc(100vh-140px)]">
            {/* Catalog Column */}
            <div className="lg:col-span-2 flex flex-col gap-4 overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                        <h1 className="text-2xl font-bold text-white">Punto de Venta (POS)</h1>
                        <p className="text-xs text-text-muted">Selecciona ítems y extras para generar la orden</p>
                    </div>
                    <input
                        type="text"
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                        placeholder="Buscar producto o servicio..."
                        className="bg-card-dark border border-border-dark rounded-lg px-3 py-2 text-sm text-white placeholder-text-muted w-64 focus:outline-none focus:border-accent-orange"
                    />
                </div>

                {/* Categories */}
                <div className="flex gap-2 overflow-x-auto pb-1">
                    <button
                        onClick={() => setSelectedCategoryId('all')}
                        className={`px-3 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap border ${
                            selectedCategoryId === 'all'
                                ? 'bg-accent-orange text-white border-accent-orange'
                                : 'bg-card-dark text-text-muted border-border-dark hover:text-white'
                        }`}
                    >
                        Todos
                    </button>
                    {categories.map((cat) => (
                        <button
                            key={cat.id}
                            onClick={() => setSelectedCategoryId(cat.id)}
                            className={`px-3 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap border ${
                                selectedCategoryId === cat.id
                                    ? 'bg-accent-orange text-white border-accent-orange'
                                    : 'bg-card-dark text-text-muted border-border-dark hover:text-white'
                            }`}
                        >
                            {cat.name}
                        </button>
                    ))}
                </div>

                {/* Product Grid */}
                <div className="flex-1 overflow-y-auto grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-4 gap-3 pr-1 content-start">
                    {filteredProducts.map((product) => (
                        <button
                            key={product.id}
                            onClick={() => addToCart(product)}
                            className="bg-card-dark border border-border-dark hover:border-accent-orange/60 rounded-xl p-4 text-left flex flex-col justify-between transition-all min-h-[110px]"
                        >
                            <span className="text-sm font-semibold text-white line-clamp-2">{product.name}</span>
                            <span className="text-accent-orange font-mono font-bold text-sm mt-3">
                                {formatCurrency(product.price)}
                            </span>
                        </button>
                    ))}
                    {filteredProducts.length === 0 && (
                        <p className="col-span-full text-center text-text-muted text-sm py-12">
                            No hay productos que coincidan con el filtro.
                        </p>
                    )}
                </div>
            </div>

            {/* Cart / Ticket Column */}
            <div className="bg-card-dark border border-border-dark rounded-2xl p-5 flex flex-col overflow-hidden">
                <div className="flex items-center justify-between mb-3">
                    <h2 className="text-lg font-bold text-white">Orden Actual</h2>
                    <span className="text-xs font-mono text-text-muted">{cart.length} línea(s)</span>
                </div>

                {createdOrder && (
                    <div className="mb-3 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs space-y-2">
                        <p className="text-emerald-400 font-bold">
                            Orden {createdOrder.order_number} creada ({formatCurrency(createdOrder.total)})
                        </p>
                        <div className="flex gap-2">
                            <button
                                onClick={() => ordersService.downloadTicketPdf(createdOrder.id, 'receipt')}
                                className="px-2 py-1 rounded bg-bg-deep text-white border border-border-dark"
                            >
                                Ticket PDF
                            </button>
                            <button
                                onClick={() => ordersService.downloadTicketPdf(createdOrder.id, 'kitchen')}
                                className="px-2 py-1 rounded bg-bg-deep text-white border border-border-dark"
                            >
                                Comanda PDF
                            </button>
                            <button
                                onClick={() => setCreatedOrder(null)}
                                className="ml-auto text-text-muted hover:text-white"
                            >
                                Cerrar
                            </button>
                        </div>
                    </div>
                )}

                {error && (
                    <div className="mb-3 p-2.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs">
                        {error}
                    </div>
                )}

                {/* Branch & Delivery Type */}
                <div className="grid grid-cols-2 gap-2 mb-3">
                    {!user?.branch_id && branches.length > 0 && (
                        <select
                            value={branchId}
                            onChange={(e) => setBranchId(Number(e.target.value))}
                            className="col-span-2 bg-bg-deep border border-border-dark rounded-lg px-2.5 py-1.5 text-xs text-white"
                        >
                            {branches.map((b) => (
                                <option key={b.id} value={b.id}>{b.name}</option>
                            ))}
                        </select>
                    )}
                    <select
                        value={deliveryType}
                        onChange={(e) => setDeliveryType(e.target.value as any)}
                        className="col-span-2 bg-bg-deep border border-border-dark rounded-lg px-2.5 py-1.5 text-xs text-white"
                    >
                        <option value="dine_in">En sitio / Mesa</option>
                        <option value="takeaway">Para llevar</option>
                        <option value="delivery">Domicilio</option>
                    </select>
                    {deliveryType === 'delivery' && (
                        <>
                            <input
                                type="text"
                                value={deliveryAddress}
                                onChange={(e) => setDeliveryAddress(e.target.value)}
                                placeholder="Dirección entrega"
                                className="col-span-2 bg-bg-deep border border-border-dark rounded-lg px-2.5 py-1.5 text-xs text-white"
                            />
                            <input
                                type="text"
                                value={deliveryNotes}
                                onChange={(e) => setDeliveryNotes(e.target.value)}
                                placeholder="Notas entrega"
                                className="bg-bg-deep border border-border-dark rounded-lg px-2.5 py-1.5 text-xs text-white"
                            />
                            <input
                                type="number"
                                min="0"
                                value={deliveryFee}
                                onChange={(e) => setDeliveryFee(e.target.value)}
                                placeholder="Domicilio $"
                                className="bg-bg-deep border border-border-dark rounded-lg px-2.5 py-1.5 text-xs text-white"
                            />
                        </>
                    )}
                </div>

                {/* Cart Lines */}
                <div className="flex-1 overflow-y-auto space-y-2.5 pr-1">
                    {cart.map((line) => (
                        <div key={line.key} className="bg-bg-deep border border-border-dark rounded-xl p-3 space-y-2">
                            <div className="flex justify-between items-start gap-2">
                                <span className="text-xs font-semibold text-white">{line.product.name}</span>
                                <button onClick={() => removeLine(line.key)} className="text-text-muted hover:text-red-400">
                                    <span className="material-symbols-outlined text-[16px]">delete</span>
                                </button>
                            </div>
                            <div className="flex items-center justify-between">
                                <div className="flex items-center gap-2">
                                    <button
                                        onClick={() => updateLine(line.key, { quantity: Math.max(1, line.quantity - 1) })}
                                        className="size-6 rounded bg-card-dark border border-border-dark text-white text-xs"
                                    >
                                        -
                                    </button>
                                    <span className="text-xs font-mono text-white w-5 text-center">{line.quantity}</span>
                                    <button
                                        onClick={() => updateLine(line.key, { quantity: line.quantity + 1 })}
                                        className="size-6 rounded bg-card-dark border border-border-dark text-white text-xs"
                                    >
                                        +
                                    </button>
                                </div>
                                <span className="text-xs font-mono text-white font-semibold">
                                    {formatCurrency(
                                        (Number(line.product.price) +
                                            line.modifiers.reduce((a, id) => a + Number(modMap.get(id)?.extra_price ?? 0), 0)) *
                                            line.quantity
                                    )}
                                </span>
                            </div>

                            {modifiers.length > 0 && (
                                <div className="flex flex-wrap gap-1">
                                    {modifiers.map((mod) => {
                                        const active = line.modifiers.includes(mod.id);
                                        return (
                                            <button
                                                key={mod.id}
                                                type="button"
                                                onClick={() => toggleModifier(line.key, mod.id)}
                                                className={`text-[10px] px-2 py-0.5 rounded border ${
                                                    active
                                                        ? 'bg-accent-orange/20 border-accent-orange text-accent-orange'
                                                        : 'bg-card-dark border-border-dark text-text-muted'
                                                }`}
                                            >
                                                {mod.name} (+{formatCurrency(mod.extra_price)})
                                            </button>
                                        );
                                    })}
                                </div>
                            )}

                            <input
                                type="text"
                                value={line.notes}
                                onChange={(e) => updateLine(line.key, { notes: e.target.value })}
                                placeholder="Nota de línea (ej: sin cebolla)"
                                className="w-full bg-card-dark border border-border-dark rounded px-2 py-1 text-[11px] text-white"
                            />
                        </div>
                    ))}
                    {cart.length === 0 && (
                        <p className="text-xs text-text-muted text-center py-10">Agrega ítems del catálogo.</p>
                    )}
                </div>

                {/* Footer & Payment */}
                <div className="pt-3 mt-3 border-t border-border-dark space-y-2.5">
                    <input
                        type="text"
                        value={customerNotes}
                        onChange={(e) => setCustomerNotes(e.target.value)}
                        placeholder="Notas generales del pedido"
                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-2.5 py-1.5 text-xs text-white"
                    />

                    <div className="flex items-center justify-between text-xs">
                        <label className="flex items-center gap-2 text-gray-300 cursor-pointer">
                            <input
                                type="checkbox"
                                checked={payNow}
                                onChange={(e) => setPayNow(e.target.checked)}
                                className="rounded"
                            />
                            Registrar pago inmediato
                        </label>
                        {payNow && (
                            <select
                                value={paymentMethod}
                                onChange={(e) => setPaymentMethod(e.target.value as PaymentMethod)}
                                className="bg-bg-deep border border-border-dark rounded px-2 py-1 text-xs text-white"
                            >
                                {PAYMENT_METHODS.map((m) => (
                                    <option key={m.value} value={m.value}>{m.label}</option>
                                ))}
                            </select>
                        )}
                    </div>

                    <div className="text-xs space-y-1">
                        <div className="flex justify-between text-text-muted"><span>Subtotal</span><span className="font-mono">{formatCurrency(totals.subtotal)}</span></div>
                        <div className="flex justify-between text-text-muted"><span>Impuestos</span><span className="font-mono">{formatCurrency(totals.tax)}</span></div>
                        {totals.fee > 0 && (
                            <div className="flex justify-between text-text-muted"><span>Domicilio</span><span className="font-mono">{formatCurrency(totals.fee)}</span></div>
                        )}
                        <div className="flex justify-between text-white font-bold text-base pt-1">
                            <span>Total</span>
                            <span className="font-mono">{formatCurrency(totals.total)}</span>
                        </div>
                    </div>

                    <button
                        disabled={cart.length === 0 || submitting}
                        onClick={handleSubmit}
                        className="w-full py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                    >
                        {submitting ? 'Creando orden...' : 'Crear Orden'}
                    </button>
                </div>
            </div>
        </div>
    );
};
