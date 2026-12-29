import { useCallback, useEffect, useState } from 'react';
import { cashService, CashClosure } from './cash.service';

export const CashPage = () => {
    const [closure, setClosure] = useState<CashClosure | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [lastClosed, setLastClosed] = useState<CashClosure | null>(null);

    // Open form
    const [initialCash, setInitialCash] = useState('0');
    const [opening, setOpening] = useState(false);

    // Close form
    const [realCash, setRealCash] = useState('');
    const [realCard, setRealCard] = useState('0');
    const [realTransfer, setRealTransfer] = useState('0');
    const [notes, setNotes] = useState('');
    const [closing, setClosing] = useState(false);

    const formatCurrency = (val: number | string | undefined) => {
        const num = Number(val ?? 0);
        return new Intl.NumberFormat('es-CO', {
            style: 'currency',
            currency: 'COP',
            maximumFractionDigits: 0,
        }).format(Number.isFinite(num) ? num : 0);
    };

    const loadCurrent = useCallback(async () => {
        setLoading(true);
        setError(null);
        try {
            const current = await cashService.getCurrentClosure();
            setClosure(current);
            if (current) {
                const expectedPhysical = Number(current.initial_cash) + Number(current.expected_cash);
                setRealCash((prev) => (prev === '' ? String(expectedPhysical) : prev));
                setRealCard(String(Number(current.expected_card)));
                setRealTransfer(String(Number(current.expected_transfer)));
            }
        } catch (err: any) {
            setError(err.response?.data?.detail || 'Error al consultar estado de caja');
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        loadCurrent();
    }, [loadCurrent]);

    const handleOpen = async (e: React.FormEvent) => {
        e.preventDefault();
        setOpening(true);
        setError(null);
        try {
            const created = await cashService.openRegister({ initial_cash: Number(initialCash) || 0 });
            setClosure(created);
            setLastClosed(null);
            setRealCash(String(Number(created.initial_cash)));
            setRealCard('0');
            setRealTransfer('0');
            setNotes('');
        } catch (err: any) {
            setError(err.response?.data?.detail || 'No se pudo abrir la caja');
        } finally {
            setOpening(false);
        }
    };

    const handleClose = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!closure) return;
        if (!confirm('¿Confirmar el cierre y arqueo de caja?')) return;

        setClosing(true);
        setError(null);
        try {
            const closed = await cashService.closeRegister(closure.id, {
                real_cash: Number(realCash) || 0,
                real_card: Number(realCard) || 0,
                real_transfer: Number(realTransfer) || 0,
                notes: notes.trim() || undefined,
            });
            setLastClosed(closed);
            setClosure(null);
            setRealCash('');
        } catch (err: any) {
            setError(err.response?.data?.detail || 'No se pudo cerrar la caja');
        } finally {
            setClosing(false);
        }
    };

    if (loading) {
        return (
            <div className="flex items-center justify-center h-96">
                <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-accent-orange" />
            </div>
        );
    }

    const expectedTotal = closure ? Number(closure.expected_total) : 0;
    const realTotal = (Number(realCash) || 0) + (Number(realCard) || 0) + (Number(realTransfer) || 0);
    const liveDiff = realTotal - expectedTotal;

    return (
        <div className="max-w-4xl mx-auto space-y-6">
            <div className="flex items-center justify-between">
                <div>
                    <h1 className="text-2xl font-bold text-white">Control de Caja</h1>
                    <p className="text-sm text-text-muted">Apertura, monitoreo en vivo y arqueo de turno</p>
                </div>
                {closure && (
                    <button
                        onClick={loadCurrent}
                        className="px-3 py-2 rounded-lg bg-card-dark border border-border-dark text-xs text-text-muted hover:text-white flex items-center gap-1"
                    >
                        <span className="material-symbols-outlined text-[16px]">refresh</span>
                        Actualizar totales
                    </button>
                )}
            </div>

            {error && (
                <div className="p-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm">
                    {error}
                </div>
            )}

            {lastClosed && (
                <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-sm space-y-1">
                    <p className="text-emerald-400 font-bold">Caja cerrada correctamente (#{lastClosed.id})</p>
                    <p className="text-gray-300 text-xs">
                        Esperado: <span className="font-mono">{formatCurrency(lastClosed.expected_total)}</span> •
                        Real: <span className="font-mono">{formatCurrency(lastClosed.real_total)}</span> •
                        Diferencia: <span className="font-mono font-bold">{formatCurrency(lastClosed.difference)}</span>
                    </p>
                </div>
            )}

            {!closure ? (
                <form
                    onSubmit={handleOpen}
                    className="bg-card-dark border border-border-dark rounded-2xl p-6 space-y-4 max-w-md"
                >
                    <h2 className="text-lg font-bold text-white">Abrir Turno de Caja</h2>
                    <p className="text-xs text-text-muted">
                        No tienes una caja abierta en este momento. Ingresa la base inicial en efectivo.
                    </p>
                    <div>
                        <label className="block text-xs text-text-muted mb-1">Base Inicial (COP)</label>
                        <input
                            type="number"
                            min="0"
                            step="100"
                            value={initialCash}
                            onChange={(e) => setInitialCash(e.target.value)}
                            className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-white font-mono"
                            required
                        />
                    </div>
                    <button
                        type="submit"
                        disabled={opening}
                        className="w-full py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                    >
                        {opening ? 'Abriendo...' : 'Abrir Caja'}
                    </button>
                </form>
            ) : (
                <>
                    <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                        <div className="bg-card-dark border border-border-dark rounded-xl p-4">
                            <p className="text-[11px] text-text-muted">Base Inicial</p>
                            <p className="text-lg font-bold font-mono text-white mt-1">{formatCurrency(closure.initial_cash)}</p>
                        </div>
                        <div className="bg-card-dark border border-border-dark rounded-xl p-4">
                            <p className="text-[11px] text-text-muted">Ventas Efectivo</p>
                            <p className="text-lg font-bold font-mono text-white mt-1">{formatCurrency(closure.expected_cash)}</p>
                        </div>
                        <div className="bg-card-dark border border-border-dark rounded-xl p-4">
                            <p className="text-[11px] text-text-muted">Ventas Tarjeta</p>
                            <p className="text-lg font-bold font-mono text-white mt-1">{formatCurrency(closure.expected_card)}</p>
                        </div>
                        <div className="bg-card-dark border border-border-dark rounded-xl p-4">
                            <p className="text-[11px] text-text-muted">Transferencias</p>
                            <p className="text-lg font-bold font-mono text-white mt-1">{formatCurrency(closure.expected_transfer)}</p>
                        </div>
                        <div className="bg-card-dark border border-accent-orange/40 rounded-xl p-4">
                            <p className="text-[11px] text-accent-orange font-semibold">Total Esperado</p>
                            <p className="text-lg font-bold font-mono text-white mt-1">{formatCurrency(closure.expected_total)}</p>
                        </div>
                    </div>

                    <form onSubmit={handleClose} className="bg-card-dark border border-border-dark rounded-2xl p-6 space-y-4">
                        <div className="flex items-center justify-between">
                            <h2 className="text-lg font-bold text-white">Arqueo y Cierre de Caja</h2>
                            <span className="text-xs text-text-muted font-mono">
                                Abierta: {new Date(closure.opened_at).toLocaleString('es-CO')}
                            </span>
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                            <div>
                                <label className="block text-xs text-text-muted mb-1">Efectivo Real (incluye base)</label>
                                <input
                                    type="number"
                                    min="0"
                                    step="0.01"
                                    value={realCash}
                                    onChange={(e) => setRealCash(e.target.value)}
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-white font-mono"
                                    required
                                />
                            </div>
                            <div>
                                <label className="block text-xs text-text-muted mb-1">Tarjeta Real (datafono)</label>
                                <input
                                    type="number"
                                    min="0"
                                    step="0.01"
                                    value={realCard}
                                    onChange={(e) => setRealCard(e.target.value)}
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-white font-mono"
                                    required
                                />
                            </div>
                            <div>
                                <label className="block text-xs text-text-muted mb-1">Transferencias / Apps</label>
                                <input
                                    type="number"
                                    min="0"
                                    step="0.01"
                                    value={realTransfer}
                                    onChange={(e) => setRealTransfer(e.target.value)}
                                    className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-white font-mono"
                                    required
                                />
                            </div>
                        </div>

                        <div>
                            <label className="block text-xs text-text-muted mb-1">Notas de cierre</label>
                            <textarea
                                value={notes}
                                onChange={(e) => setNotes(e.target.value)}
                                rows={2}
                                className="w-full bg-bg-deep border border-border-dark rounded-lg px-3 py-2 text-white text-sm"
                                placeholder="Observaciones del arqueo..."
                            />
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-4 p-4 rounded-xl bg-bg-deep border border-border-dark">
                            <div className="space-y-0.5 text-sm">
                                <p className="text-text-muted">Total Real: <span className="text-white font-mono font-bold">{formatCurrency(realTotal)}</span></p>
                                <p className="text-text-muted">
                                    Diferencia:{' '}
                                    <span className={`font-mono font-bold ${liveDiff === 0 ? 'text-status-success' : liveDiff < 0 ? 'text-status-alert' : 'text-amber-400'}`}>
                                        {formatCurrency(liveDiff)}
                                    </span>
                                </p>
                            </div>
                            <button
                                type="submit"
                                disabled={closing}
                                className="px-6 py-2.5 rounded-xl bg-accent-orange text-white font-bold text-sm hover:opacity-90 disabled:opacity-50"
                            >
                                {closing ? 'Cerrando...' : 'Cerrar Caja'}
                            </button>
                        </div>
                    </form>
                </>
            )}
        </div>
    );
};
