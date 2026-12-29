import { useEffect, useState } from 'react';
import { API_URL } from '../../config/env';
import { updateCompanyModules } from '../../config/moduleRegistry';
import { useCompanyModules } from '../../hooks/useCompanyModules';
import { wompiService, WompiPublicConfig } from '../orders/wompi.service';

const QUICK_PROFILES = [
    {
        id: 'food_express',
        title: 'Comida Rápida / POS + CRM (Sin Inventario)',
        subtitle: 'Ideal para choladerías, heladerías, fruterías, cafeterías y food trucks',
        icon: 'icecream',
        modules: ['core', 'pos', 'cash', 'crm_loyalty', 'payments_wompi'],
    },
    {
        id: 'restaurant',
        title: 'Restaurante Completo (Inventario + Recetas + Domicilios)',
        subtitle: 'Control de insumos por lotes FIFO, recetas, comandas de cocina y repartidores',
        icon: 'restaurant',
        modules: [
            'core',
            'pos',
            'cash',
            'crm_loyalty',
            'payments_wompi',
            'inventory_bom',
            'restaurant_kitchen',
            'restaurant_delivery',
            'restaurant_menu_engineering',
        ],
    },
    {
        id: 'carwash',
        title: 'Lavadero de Carros & Detailing',
        subtitle: 'Órdenes por vehículo, bahías de lavado, insumos químicos, CRM y Wompi',
        icon: 'local_car_wash',
        modules: [
            'core',
            'pos',
            'cash',
            'crm_loyalty',
            'payments_wompi',
            'inventory_bom',
            'carwash_vehicles',
            'carwash_bays',
            'carwash_commissions',
        ],
    },
];

export const ModulesSettingsPage = () => {
    const { config, refresh } = useCompanyModules();
    const [selectedVertical, setSelectedVertical] = useState<string>('restaurant');
    const [selectedModules, setSelectedModules] = useState<string[]>([]);
    const [savingModules, setSavingModules] = useState(false);

    // Wompi state
    const [wompiCfg, setWompiCfg] = useState<WompiPublicConfig | null>(null);
    const [wompiEnabled, setWompiEnabled] = useState(true);
    const [wompiEnv, setWompiEnv] = useState<'sandbox' | 'production'>('sandbox');
    const [wompiPubKey, setWompiPubKey] = useState('');
    const [wompiIntegritySecret, setWompiIntegritySecret] = useState('');
    const [wompiEventsSecret, setWompiEventsSecret] = useState('');
    const [wompiRedirectUrl, setWompiRedirectUrl] = useState('');
    const [savingWompi, setSavingWompi] = useState(false);

    const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

    useEffect(() => {
        if (config) {
            setSelectedVertical(config.business_type);
            setSelectedModules(config.enabled_modules);
        }
    }, [config]);

    useEffect(() => {
        wompiService
            .getConfig()
            .then((c) => {
                setWompiCfg(c);
                setWompiEnabled(c.wompi_enabled);
                setWompiEnv(c.wompi_environment);
                setWompiPubKey(c.wompi_public_key || '');
                setWompiRedirectUrl(c.wompi_redirect_url || '');
            })
            .catch(() => {});
    }, []);

    const applyProfile = (profile: (typeof QUICK_PROFILES)[number]) => {
        setSelectedVertical(profile.id);
        setSelectedModules(profile.modules);
    };

    const toggleModule = (modId: string) => {
        if (modId === 'core') return;
        setSelectedModules((prev) =>
            prev.includes(modId) ? prev.filter((m) => m !== modId) : [...prev, modId]
        );
    };

    const handleSaveModules = async () => {
        setSavingModules(true);
        setFeedback(null);
        try {
            const updated = await updateCompanyModules({
                business_type: selectedVertical,
                enabled_modules: selectedModules,
            });
            setSelectedModules(updated.enabled_modules);
            await refresh();
            setFeedback({
                type: 'ok',
                text: 'Módulos actualizados. El menú lateral y las reglas de operación ya reflejan el nuevo modo.',
            });
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'No se pudieron actualizar los módulos.',
            });
        } finally {
            setSavingModules(false);
        }
    };

    const handleSaveWompi = async (e: React.FormEvent) => {
        e.preventDefault();
        setSavingWompi(true);
        setFeedback(null);
        try {
            const updated = await wompiService.updateConfig({
                wompi_enabled: wompiEnabled,
                wompi_environment: wompiEnv,
                wompi_public_key: wompiPubKey,
                wompi_integrity_secret: wompiIntegritySecret || undefined,
                wompi_events_secret: wompiEventsSecret || undefined,
                wompi_redirect_url: wompiRedirectUrl,
            });
            setWompiCfg(updated);
            setWompiIntegritySecret('');
            setWompiEventsSecret('');
            setFeedback({ type: 'ok', text: 'Configuración de pagos Wompi guardada correctamente.' });
        } catch (err: any) {
            setFeedback({
                type: 'err',
                text: err.response?.data?.detail || 'Error al guardar configuración Wompi.',
            });
        } finally {
            setSavingWompi(false);
        }
    };

    const webhookFullUrl = `${API_URL.replace(/\/$/, '')}/payments/wompi/webhook`;

    return (
        <div className="max-w-5xl mx-auto space-y-8">
            <div>
                <h1 className="text-2xl font-bold text-white">Módulos Operativos & Pagos en Línea</h1>
                <p className="text-sm text-text-muted">
                    Activa o desactiva inventario, recetas, domicilios, CRM y pasarela Wompi según las necesidades del local.
                </p>
            </div>

            {feedback && (
                <div
                    className={`p-4 rounded-xl text-sm border ${
                        feedback.type === 'ok'
                            ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
                            : 'bg-red-500/10 border-red-500/30 text-red-400'
                    }`}
                >
                    {feedback.text}
                </div>
            )}

            {/* Quick Operational Profiles */}
            <section className="bg-card-dark border border-border-dark rounded-2xl p-6 space-y-5">
                <div>
                    <h2 className="text-lg font-bold text-white">1. Perfil Operativo del Negocio</h2>
                    <p className="text-xs text-text-muted mt-0.5">
                        Elige una plantilla rápida o personaliza abajo qué módulos deseas encender. Si desactivas Inventario, el POS venderá directamente sin exigir recetas ni stock.
                    </p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                    {QUICK_PROFILES.map((p) => {
                        const isSelected = selectedVertical === p.id;
                        return (
                            <button
                                key={p.id}
                                type="button"
                                onClick={() => applyProfile(p)}
                                className={`text-left p-4 rounded-xl border transition-all flex flex-col justify-between gap-3 ${
                                    isSelected
                                        ? 'bg-accent-orange/10 border-accent-orange'
                                        : 'bg-bg-deep border-border-dark hover:border-gray-500'
                                }`}
                            >
                                <div className="space-y-2">
                                    <span className="material-symbols-outlined text-accent-orange text-2xl">
                                        {p.icon}
                                    </span>
                                    <h3 className="text-sm font-bold text-white">{p.title}</h3>
                                    <p className="text-xs text-text-muted">{p.subtitle}</p>
                                </div>
                                <span className="text-[11px] font-mono text-accent-orange">
                                    {p.modules.length} módulos incluidos
                                </span>
                            </button>
                        );
                    })}
                </div>

                {/* Granular module checkboxes */}
                <div className="pt-2 space-y-3">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">
                        Personalización fina de módulos
                    </h3>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        {(config?.available_modules || []).map((mod) => {
                            const checked = selectedModules.includes(mod.id);
                            const locked = mod.id === 'core';
                            return (
                                <label
                                    key={mod.id}
                                    className={`flex items-start gap-3 p-3.5 rounded-xl border cursor-pointer ${
                                        checked
                                            ? 'bg-bg-deep border-accent-orange/40'
                                            : 'bg-bg-deep/40 border-border-dark opacity-75'
                                    }`}
                                >
                                    <input
                                        type="checkbox"
                                        checked={checked}
                                        disabled={locked}
                                        onChange={() => toggleModule(mod.id)}
                                        className="mt-1 rounded"
                                    />
                                    <div>
                                        <p className="text-sm font-semibold text-white">{mod.name}</p>
                                        <p className="text-xs text-text-muted mt-0.5">{mod.description}</p>
                                    </div>
                                </label>
                            );
                        })}
                    </div>
                </div>

                <div className="flex justify-end">
                    <button
                        type="button"
                        disabled={savingModules}
                        onClick={handleSaveModules}
                        className="px-5 py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                    >
                        {savingModules ? 'Aplicando configuración...' : 'Guardar Modo y Módulos'}
                    </button>
                </div>
            </section>

            {/* Wompi Online Payment Configuration */}
            <form
                onSubmit={handleSaveWompi}
                className="bg-card-dark border border-border-dark rounded-2xl p-6 space-y-5"
            >
                <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                        <h2 className="text-lg font-bold text-white">2. Pagos en Línea con Wompi Colombia</h2>
                        <p className="text-xs text-text-muted mt-0.5">
                            Permite cobrar con PSE, Nequi, Bancolombia, Tarjetas y Links de pago verificados por firma SHA-256.
                        </p>
                    </div>
                    {wompiCfg?.is_demo_sandbox && (
                        <span className="text-xs px-3 py-1 rounded-full bg-amber-500/15 text-amber-400 border border-amber-500/30 font-medium">
                            Modo Sandbox Demo Activo
                        </span>
                    )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <label className="flex items-center gap-3 p-3 rounded-xl bg-bg-deep border border-border-dark">
                        <input
                            type="checkbox"
                            checked={wompiEnabled}
                            onChange={(e) => setWompiEnabled(e.target.checked)}
                            className="rounded"
                        />
                        <span className="text-sm font-medium text-white">Habilitar cobros Wompi en POS y Pedidos</span>
                    </label>

                    <div>
                        <label className="block text-xs text-text-muted mb-1">Entorno Wompi</label>
                        <select
                            value={wompiEnv}
                            onChange={(e) => setWompiEnv(e.target.value as 'sandbox' | 'production')}
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm text-white"
                        >
                            <option value="sandbox">Sandbox / Pruebas (pub_test_...)</option>
                            <option value="production">Producción Real (pub_prod_...)</option>
                        </select>
                    </div>

                    <div>
                        <label className="block text-xs text-text-muted mb-1">Llave Pública (Public Key)</label>
                        <input
                            type="text"
                            value={wompiPubKey}
                            onChange={(e) => setWompiPubKey(e.target.value)}
                            placeholder="pub_test_... o pub_prod_..."
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                        />
                    </div>

                    <div>
                        <label className="block text-xs text-text-muted mb-1">URL de redirección post-pago</label>
                        <input
                            type="text"
                            value={wompiRedirectUrl}
                            onChange={(e) => setWompiRedirectUrl(e.target.value)}
                            placeholder="https://tudominio.com/admin/orders"
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                        />
                    </div>

                    <div>
                        <label className="block text-xs text-text-muted mb-1">
                            Secreto de Integridad{' '}
                            {wompiCfg?.integrity_secret_masked && (
                                <span className="text-emerald-400 font-mono">
                                    (actual: {wompiCfg.integrity_secret_masked})
                                </span>
                            )}
                        </label>
                        <input
                            type="password"
                            value={wompiIntegritySecret}
                            onChange={(e) => setWompiIntegritySecret(e.target.value)}
                            placeholder="Dejar vacío para conservar el actual"
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                        />
                    </div>

                    <div>
                        <label className="block text-xs text-text-muted mb-1">
                            Secreto de Eventos / Webhooks{' '}
                            {wompiCfg?.events_secret_masked && (
                                <span className="text-emerald-400 font-mono">
                                    (actual: {wompiCfg.events_secret_masked})
                                </span>
                            )}
                        </label>
                        <input
                            type="password"
                            value={wompiEventsSecret}
                            onChange={(e) => setWompiEventsSecret(e.target.value)}
                            placeholder="Dejar vacío para conservar el actual"
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-sm font-mono text-white"
                        />
                    </div>
                </div>

                <div className="bg-bg-deep border border-border-dark rounded-xl p-3.5 text-xs space-y-1">
                    <p className="text-text-muted">
                        Configura esta URL de Eventos (Webhook) en tu panel de comercio Wompi:
                    </p>
                    <p className="font-mono text-accent-orange break-all">{webhookFullUrl}</p>
                </div>

                <div className="flex justify-end">
                    <button
                        type="submit"
                        disabled={savingWompi}
                        className="px-5 py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                    >
                        {savingWompi ? 'Guardando...' : 'Guardar Credenciales Wompi'}
                    </button>
                </div>
            </form>
        </div>
    );
};
