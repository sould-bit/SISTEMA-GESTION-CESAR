import { api } from '../../lib/api';

export interface WompiPublicConfig {
    wompi_enabled: boolean;
    wompi_environment: 'sandbox' | 'production';
    wompi_public_key: string;
    has_integrity_secret: boolean;
    integrity_secret_masked?: string | null;
    has_events_secret: boolean;
    events_secret_masked?: string | null;
    wompi_redirect_url: string;
    is_demo_sandbox: boolean;
    webhook_path: string;
}

export interface WompiCheckoutSession {
    payment_id: number;
    order_id: number;
    order_number: string;
    reference: string;
    amount: number;
    amount_in_cents: number;
    currency: string;
    public_key: string;
    signature_integrity: string;
    checkout_url: string;
    environment: 'sandbox' | 'production';
    is_demo_sandbox: boolean;
}

export const wompiService = {
    async getConfig(): Promise<WompiPublicConfig> {
        const res = await api.get<WompiPublicConfig>('/payments/wompi/config');
        return res.data;
    },

    async updateConfig(payload: {
        wompi_enabled?: boolean;
        wompi_environment?: 'sandbox' | 'production';
        wompi_public_key?: string;
        wompi_integrity_secret?: string;
        wompi_events_secret?: string;
        wompi_redirect_url?: string;
    }): Promise<WompiPublicConfig> {
        const res = await api.put<WompiPublicConfig>('/payments/wompi/config', payload);
        return res.data;
    },

    async createCheckout(orderId: number, redirectUrl?: string): Promise<WompiCheckoutSession> {
        const res = await api.post<WompiCheckoutSession>('/payments/wompi/checkout', {
            order_id: orderId,
            redirect_url: redirectUrl,
        });
        return res.data;
    },

    async simulateSandbox(
        reference: string,
        status: 'APPROVED' | 'DECLINED' | 'ERROR' = 'APPROVED'
    ): Promise<{ status: string; reference: string; payment_status?: string; order_status?: string }> {
        const res = await api.post(`/payments/wompi/simulate/${encodeURIComponent(reference)}`, {
            status,
        });
        return res.data;
    },
};
