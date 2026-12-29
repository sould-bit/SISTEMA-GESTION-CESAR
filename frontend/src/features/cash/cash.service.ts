import { api } from '../../lib/api';

export interface CashClosure {
    id: number;
    user_id: number;
    branch_id: number;
    status: 'open' | 'closed';
    opened_at: string;
    closed_at?: string | null;
    initial_cash: number | string;
    expected_cash: number | string;
    expected_card: number | string;
    expected_transfer: number | string;
    expected_total: number | string;
    real_cash: number | string;
    real_card: number | string;
    real_transfer: number | string;
    real_total: number | string;
    difference: number | string;
    notes?: string | null;
}

export interface CashOpenPayload {
    initial_cash: number;
}

export interface CashClosePayload {
    real_cash: number;
    real_card: number;
    real_transfer: number;
    notes?: string;
}

export const cashService = {
    async openRegister(payload: CashOpenPayload): Promise<CashClosure> {
        const res = await api.post<CashClosure>('/cash/open', payload);
        return res.data;
    },

    async getCurrentClosure(): Promise<CashClosure | null> {
        try {
            const res = await api.get<CashClosure>('/cash/current');
            return res.data;
        } catch (err: any) {
            if (err.response?.status === 404) {
                return null;
            }
            throw err;
        }
    },

    async closeRegister(closureId: number, payload: CashClosePayload): Promise<CashClosure> {
        const res = await api.post<CashClosure>(`/cash/${closureId}/close`, payload);
        return res.data;
    },
};
