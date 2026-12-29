import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../lib/api';
import { useCompanyModules } from '../../hooks/useCompanyModules';

interface CatalogCategory {
    id: number;
    name: string;
    description?: string | null;
    is_active: boolean;
}

interface CatalogProduct {
    id: number;
    name: string;
    description?: string | null;
    price: number | string;
    tax_rate: number | string;
    category_id?: number | null;
    category_name?: string | null;
    is_active: boolean;
}

interface CatalogModifier {
    id: number;
    name: string;
    description?: string | null;
    extra_price: number | string;
    is_active: boolean;
}

export const CatalogPage = () => {
    const { hasModule } = useCompanyModules();
    const hasKitchen = hasModule('restaurant_kitchen');
    const hasInventory = hasModule('inventory_bom');

    const [tab, setTab] = useState<'products' | 'categories' | 'modifiers'>('products');
    const [products, setProducts] = useState<CatalogProduct[]>([]);
    const [categories, setCategories] = useState<CatalogCategory[]>([]);
    const [modifiers, setModifiers] = useState<CatalogModifier[]>([]);
    const [loading, setLoading] = useState(true);
    const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

    // Product form
    const [editingProductId, setEditingProductId] = useState<number | null>(null);
    const [prodName, setProdName] = useState('');
    const [prodDesc, setProdDesc] = useState('');
    const [prodPrice, setProdPrice] = useState('');
    const [prodTax, setProdTax] = useState('0');
    const [prodCatId, setProdCatId] = useState<string>('');
    const [savingProd, setSavingProd] = useState(false);

    // Category form
    const [catName, setCatName] = useState('');
    const [catDesc, setCatDesc] = useState('');
    const [savingCat, setSavingCat] = useState(false);

    // Modifier / Topping form
    const [modName, setModName] = useState('');
    const [modDesc, setModDesc] = useState('');
    const [modPrice, setModPrice] = useState('');
    const [savingMod, setSavingMod] = useState(false);

    const formatCurrency = (val: number | string | undefined) => {
        const num = Number(val ?? 0);
        return new Intl.NumberFormat('es-CO', {
            style: 'currency',
            currency: 'COP',
            maximumFractionDigits: 0,
        }).format(Number.isFinite(num) ? num : 0);
    };

    const loadAll = useCallback(async () => {
        setLoading(true);
        const [pRes, cRes, mRes] = await Promise.allSettled([
            api.get<CatalogProduct[]>('/products/', { params: { active_only: false } }),
            api.get<CatalogCategory[]>('/categories/'),
            api.get<CatalogModifier[]>('/modifiers/'),
        ]);
        if (pRes.status === 'fulfilled') setProducts(pRes.value.data);
        if (cRes.status === 'fulfilled') setCategories(cRes.value.data);
        if (mRes.status === 'fulfilled') setModifiers(mRes.value.data);
        setLoading(false);
    }, []);

    useEffect(() => {
        loadAll();
    }, [loadAll]);

    const resetProductForm = () => {
        setEditingProductId(null);
        setProdName('');
        setProdDesc('');
        setProdPrice('');
        setProdTax('0');
        setProdCatId('');
    };

    const handleSaveProduct = async (e: React.FormEvent) => {
        e.preventDefault();
        const priceNum = Number(prodPrice);
        if (!prodName.trim() || !priceNum || priceNum <= 0) return;

        setSavingProd(true);
        setFeedback(null);
        try {
            const payload = {
                name: prodName.trim(),
                description: prodDesc.trim() || undefined,
                price: priceNum,
                tax_rate: Number(prodTax) || 0,
                category_id: prodCatId ? Number(prodCatId) : undefined,
                is_active: true,
            };
            if (editingProductId) {
                await api.put(`/products/${editingProductId}`, payload);
                setFeedback({ type: 'ok', text: `Producto "${payload.name}" actualizado.` });
            } else {
                await api.post('/products/', payload);
                setFeedback({ type: 'ok', text: `Producto "${payload.name}" agregado al menú.` });
            }
            resetProductForm();
            await loadAll();
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudo guardar el producto.',
            });
        } finally {
            setSavingProd(false);
        }
    };

    const handleToggleProductActive = async (prod: CatalogProduct) => {
        setFeedback(null);
        try {
            if (prod.is_active) {
                await api.delete(`/products/${prod.id}`);
            } else {
                await api.put(`/products/${prod.id}`, { is_active: true });
            }
            await loadAll();
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudo cambiar el estado del producto.',
            });
        }
    };

    const handleSaveCategory = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!catName.trim()) return;
        setSavingCat(true);
        setFeedback(null);
        try {
            await api.post('/categories/', {
                name: catName.trim(),
                description: catDesc.trim() || undefined,
                is_active: true,
            });
            setCatName('');
            setCatDesc('');
            setFeedback({ type: 'ok', text: 'Categoría creada correctamente.' });
            await loadAll();
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudo crear la categoría.',
            });
        } finally {
            setSavingCat(false);
        }
    };

    const handleSaveModifier = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!modName.trim()) return;
        setSavingMod(true);
        setFeedback(null);
        try {
            await api.post('/modifiers/', {
                name: modName.trim(),
                description: modDesc.trim() || undefined,
                extra_price: Math.max(0, Number(modPrice) || 0),
                is_active: true,
            });
            setModName('');
            setModDesc('');
            setModPrice('');
            setFeedback({ type: 'ok', text: 'Adición / Topping creado.' });
            await loadAll();
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudo crear la adición.',
            });
        } finally {
            setSavingMod(false);
        }
    };

    const handleToggleModifier = async (mod: CatalogModifier) => {
        try {
            await api.put(`/modifiers/${mod.id}`, { is_active: !mod.is_active });
            await loadAll();
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudo actualizar la adición.',
            });
        }
    };

    return (
        <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                    <div className="flex items-center gap-2">
                        <h1 className="text-2xl font-bold text-white">Catálogo & Menú Ágil</h1>
                        {!hasInventory && (
                            <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 font-medium">
                                Modo Sin Inventario (Venta Directa)
                            </span>
                        )}
                    </div>
                    <p className="text-sm text-text-muted mt-0.5">
                        Administra productos, categorías y adiciones/toppings listos para vender en el POS.
                    </p>
                </div>

                {hasKitchen && (
                    <Link
                        to="/admin/setup"
                        className="px-3.5 py-2 rounded-lg bg-card-dark border border-border-dark text-xs text-gray-200 hover:border-accent-orange flex items-center gap-2"
                    >
                        <span className="material-symbols-outlined text-[18px] text-accent-orange">science</span>
                        Configurar Recetas e Insumos FIFO
                    </Link>
                )}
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

            {/* Tabs */}
            <div className="flex gap-2 border-b border-border-dark pb-3">
                {[
                    { id: 'products', label: `Productos (${products.length})`, icon: 'fastfood' },
                    { id: 'categories', label: `Categorías (${categories.length})`, icon: 'category' },
                    { id: 'modifiers', label: `Adiciones / Toppings (${modifiers.length})`, icon: 'add_circle' },
                ].map((t) => (
                    <button
                        key={t.id}
                        onClick={() => setTab(t.id as any)}
                        className={`px-4 py-2 rounded-lg text-xs font-semibold flex items-center gap-2 border transition-colors ${
                            tab === t.id
                                ? 'bg-accent-orange/15 text-accent-orange border-accent-orange/40'
                                : 'bg-card-dark text-text-muted border-border-dark hover:text-white'
                        }`}
                    >
                        <span className="material-symbols-outlined text-[18px]">{t.icon}</span>
                        {t.label}
                    </button>
                ))}
            </div>

            {loading ? (
                <div className="flex items-center justify-center h-64">
                    <div className="animate-spin rounded-full h-9 w-9 border-b-2 border-accent-orange" />
                </div>
            ) : (
                <>
                    {tab === 'products' && (
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                            <form
                                onSubmit={handleSaveProduct}
                                className="bg-card-dark border border-border-dark rounded-2xl p-5 space-y-4 h-fit"
                            >
                                <div className="flex items-center justify-between">
                                    <h2 className="text-base font-bold text-white">
                                        {editingProductId ? 'Editar Producto' : 'Nuevo Producto'}
                                    </h2>
                                    {editingProductId && (
                                        <button
                                            type="button"
                                            onClick={resetProductForm}
                                            className="text-xs text-text-muted hover:text-white"
                                        >
                                            Cancelar
                                        </button>
                                    )}
                                </div>

                                <div>
                                    <label className="block text-xs text-text-muted mb-1">Nombre *</label>
                                    <input
                                        type="text"
                                        required
                                        value={prodName}
                                        onChange={(e) => setProdName(e.target.value)}
                                        placeholder="Ej. Cholado Supremo con Helado"
                                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-accent-orange"
                                    />
                                </div>

                                <div className="grid grid-cols-2 gap-3">
                                    <div>
                                        <label className="block text-xs text-text-muted mb-1">Precio COP *</label>
                                        <input
                                            type="number"
                                            required
                                            min="100"
                                            step="50"
                                            value={prodPrice}
                                            onChange={(e) => setProdPrice(e.target.value)}
                                            placeholder="16500"
                                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white focus:outline-none focus:border-accent-orange"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-xs text-text-muted mb-1">Impuesto</label>
                                        <select
                                            value={prodTax}
                                            onChange={(e) => setProdTax(e.target.value)}
                                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                        >
                                            <option value="0">0% (Exento / Incluido)</option>
                                            <option value="0.08">8% (Impoconsumo)</option>
                                            <option value="0.19">19% (IVA)</option>
                                        </select>
                                    </div>
                                </div>

                                <div>
                                    <label className="block text-xs text-text-muted mb-1">Categoría</label>
                                    <select
                                        value={prodCatId}
                                        onChange={(e) => setProdCatId(e.target.value)}
                                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                    >
                                        <option value="">Sin categoría</option>
                                        {categories.map((c) => (
                                            <option key={c.id} value={c.id}>
                                                {c.name}
                                            </option>
                                        ))}
                                    </select>
                                </div>

                                <div>
                                    <label className="block text-xs text-text-muted mb-1">Descripción</label>
                                    <textarea
                                        rows={2}
                                        value={prodDesc}
                                        onChange={(e) => setProdDesc(e.target.value)}
                                        placeholder="Fruta picada, hielo raspado, melado, lechera y helado..."
                                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-accent-orange"
                                    />
                                </div>

                                <button
                                    type="submit"
                                    disabled={savingProd}
                                    className="w-full py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                                >
                                    {savingProd
                                        ? 'Guardando...'
                                        : editingProductId
                                        ? 'Guardar Cambios'
                                        : 'Agregar al Menú'}
                                </button>
                            </form>

                            <div className="lg:col-span-2 bg-card-dark border border-border-dark rounded-2xl overflow-hidden">
                                <div className="overflow-x-auto">
                                    <table className="w-full text-sm text-left">
                                        <thead className="bg-bg-deep/50 text-text-muted text-xs uppercase">
                                            <tr>
                                                <th className="px-4 py-3">Producto</th>
                                                <th className="px-4 py-3">Categoría</th>
                                                <th className="px-4 py-3 text-right">Precio</th>
                                                <th className="px-4 py-3 text-center">Estado</th>
                                                <th className="px-4 py-3 text-right">Acciones</th>
                                            </tr>
                                        </thead>
                                        <tbody className="divide-y divide-border-dark/60">
                                            {products.map((p) => (
                                                <tr key={p.id} className="hover:bg-white/5">
                                                    <td className="px-4 py-3">
                                                        <p className="font-semibold text-white">{p.name}</p>
                                                        {p.description && (
                                                            <p className="text-xs text-text-muted line-clamp-1">
                                                                {p.description}
                                                            </p>
                                                        )}
                                                    </td>
                                                    <td className="px-4 py-3 text-xs text-gray-300">
                                                        {p.category_name || '—'}
                                                    </td>
                                                    <td className="px-4 py-3 text-right font-mono font-semibold text-accent-orange">
                                                        {formatCurrency(p.price)}
                                                    </td>
                                                    <td className="px-4 py-3 text-center">
                                                        <span
                                                            className={`text-[11px] px-2 py-0.5 rounded-full border ${
                                                                p.is_active
                                                                    ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
                                                                    : 'bg-gray-500/10 text-gray-400 border-gray-500/30'
                                                            }`}
                                                        >
                                                            {p.is_active ? 'Activo' : 'Inactivo'}
                                                        </span>
                                                    </td>
                                                    <td className="px-4 py-3 text-right space-x-2">
                                                        <button
                                                            onClick={() => {
                                                                setEditingProductId(p.id);
                                                                setProdName(p.name);
                                                                setProdDesc(p.description || '');
                                                                setProdPrice(String(Number(p.price)));
                                                                setProdTax(String(Number(p.tax_rate || 0)));
                                                                setProdCatId(p.category_id ? String(p.category_id) : '');
                                                            }}
                                                            className="text-xs text-blue-400 hover:underline"
                                                        >
                                                            Editar
                                                        </button>
                                                        <button
                                                            onClick={() => handleToggleProductActive(p)}
                                                            className="text-xs text-text-muted hover:text-white"
                                                        >
                                                            {p.is_active ? 'Desactivar' : 'Activar'}
                                                        </button>
                                                    </td>
                                                </tr>
                                            ))}
                                            {products.length === 0 && (
                                                <tr>
                                                    <td colSpan={5} className="px-4 py-10 text-center text-text-muted">
                                                        Aún no tienes productos. Crea el primero en el formulario.
                                                    </td>
                                                </tr>
                                            )}
                                        </tbody>
                                    </table>
                                </div>
                            </div>
                        </div>
                    )}

                    {tab === 'categories' && (
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                            <form
                                onSubmit={handleSaveCategory}
                                className="bg-card-dark border border-border-dark rounded-2xl p-5 space-y-4 h-fit"
                            >
                                <h2 className="text-base font-bold text-white">Nueva Categoría</h2>
                                <div>
                                    <label className="block text-xs text-text-muted mb-1">Nombre *</label>
                                    <input
                                        type="text"
                                        required
                                        value={catName}
                                        onChange={(e) => setCatName(e.target.value)}
                                        placeholder="Ej. Cholados Especiales"
                                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                    />
                                </div>
                                <div>
                                    <label className="block text-xs text-text-muted mb-1">Descripción</label>
                                    <input
                                        type="text"
                                        value={catDesc}
                                        onChange={(e) => setCatDesc(e.target.value)}
                                        placeholder="Opcional"
                                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                    />
                                </div>
                                <button
                                    type="submit"
                                    disabled={savingCat}
                                    className="w-full py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                                >
                                    {savingCat ? 'Creando...' : 'Crear Categoría'}
                                </button>
                            </form>

                            <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-3 content-start">
                                {categories.map((c) => (
                                    <div
                                        key={c.id}
                                        className="bg-card-dark border border-border-dark rounded-xl p-4 flex items-start justify-between"
                                    >
                                        <div>
                                            <p className="font-semibold text-white">{c.name}</p>
                                            <p className="text-xs text-text-muted mt-1">{c.description || 'Categoría activa'}</p>
                                        </div>
                                        <span className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                                            Activa
                                        </span>
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}

                    {tab === 'modifiers' && (
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                            <form
                                onSubmit={handleSaveModifier}
                                className="bg-card-dark border border-border-dark rounded-2xl p-5 space-y-4 h-fit"
                            >
                                <h2 className="text-base font-bold text-white">Nueva Adición / Topping</h2>
                                <p className="text-xs text-text-muted">
                                    Extras que el cajero puede agregar a cualquier producto (ej. Bola de Helado, Queso Extra).
                                </p>
                                <div>
                                    <label className="block text-xs text-text-muted mb-1">Nombre *</label>
                                    <input
                                        type="text"
                                        required
                                        value={modName}
                                        onChange={(e) => setModName(e.target.value)}
                                        placeholder="Ej. Bola de Helado Extra"
                                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                    />
                                </div>
                                <div>
                                    <label className="block text-xs text-text-muted mb-1">Precio adicional COP</label>
                                    <input
                                        type="number"
                                        min="0"
                                        step="50"
                                        value={modPrice}
                                        onChange={(e) => setModPrice(e.target.value)}
                                        placeholder="3500"
                                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                                    />
                                </div>
                                <div>
                                    <label className="block text-xs text-text-muted mb-1">Descripción</label>
                                    <input
                                        type="text"
                                        value={modDesc}
                                        onChange={(e) => setModDesc(e.target.value)}
                                        placeholder="Opcional"
                                        className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                                    />
                                </div>
                                <button
                                    type="submit"
                                    disabled={savingMod}
                                    className="w-full py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                                >
                                    {savingMod ? 'Guardando...' : 'Agregar Topping'}
                                </button>
                            </form>

                            <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-3 content-start">
                                {modifiers.map((m) => (
                                    <div
                                        key={m.id}
                                        className="bg-card-dark border border-border-dark rounded-xl p-4 flex items-center justify-between"
                                    >
                                        <div>
                                            <p className="font-semibold text-white">{m.name}</p>
                                            <p className="text-xs font-mono text-accent-orange mt-1">
                                                +{formatCurrency(m.extra_price)}
                                            </p>
                                        </div>
                                        <button
                                            onClick={() => handleToggleModifier(m)}
                                            className={`text-xs px-2.5 py-1 rounded-lg border ${
                                                m.is_active
                                                    ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
                                                    : 'bg-gray-500/10 text-gray-400 border-gray-500/30'
                                            }`}
                                        >
                                            {m.is_active ? 'Activo' : 'Inactivo'}
                                        </button>
                                    </div>
                                ))}
                                {modifiers.length === 0 && (
                                    <p className="col-span-full text-center text-text-muted text-sm py-8">
                                        Sin adiciones registradas.
                                    </p>
                                )}
                            </div>
                        </div>
                    )}
                </>
            )}
        </div>
    );
};
