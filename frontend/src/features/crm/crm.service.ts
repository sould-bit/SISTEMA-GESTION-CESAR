import { api } from '../../lib/api';

export type CustomerSegment = 'vip' | 'recurrent' | 'new' | 'at_risk' | 'inactive';

export interface CrmCustomer {
    id: number;
    phone: string;
    full_name: string;
    email?: string | null;
    notes?: string | null;
    tags?: string | null;
    loyalty_points: number;
    created_at?: string;
    segment: CustomerSegment;
    segment_label: string;
    orders_count: number;
    total_spent: number;
    average_ticket: number;
    last_order_at?: string | null;
    days_since_last_order?: number | null;
    favorite_product?: string | null;
    addresses: {
        id: number;
        name: string;
        address: string;
        details?: string | null;
        is_default: boolean;
    }[];
    recent_orders?: {
        id: number;
        order_number: string;
        status: string;
        total: number;
        discount_total: number;
        discount_code?: string | null;
        created_at: string;
    }[];
}

export interface CrmRecommendation {
    type: string;
    title: string;
    action: string;
}

export interface CrmAnalytics {
    total_customers: number;
    customers_with_orders: number;
    repeat_customers: number;
    retention_rate_pct: number;
    identified_revenue: number;
    anonymous_revenue: number;
    identified_orders_count: number;
    anonymous_orders_count: number;
    avg_ticket_identified: number;
    avg_ticket_anonymous: number;
    total_discounts_granted: number;
    active_promotions_count: number;
    segments: Record<CustomerSegment, number>;
    top_customers: CrmCustomer[];
    recommendations: CrmRecommendation[];
}

export interface Promotion {
    id: number;
    company_id: number;
    code: string;
    name: string;
    description?: string | null;
    discount_type: 'percentage' | 'fixed';
    discount_value: number | string;
    min_order_amount: number | string;
    max_discount_amount?: number | string | null;
    target_segment: 'all' | 'vip' | 'recurrent' | 'at_risk' | 'new';
    min_loyalty_orders: number;
    usage_limit?: number | null;
    times_used: number;
    starts_at?: string | null;
    ends_at?: string | null;
    is_active: boolean;
    created_at: string;
}

export interface PromotionValidationResult {
    valid: boolean;
    promotion_id: number;
    code: string;
    name: string;
    discount_type: 'percentage' | 'fixed';
    discount_value: number;
    discount_amount: number;
    new_subtotal: number;
}

export const crmService = {
    async getAnalytics(): Promise<CrmAnalytics> {
        const res = await api.get<CrmAnalytics>('/crm/analytics');
        return res.data;
    },

    async listCustomers(params: { segment?: string; search?: string; limit?: number } = {}): Promise<CrmCustomer[]> {
        const res = await api.get<CrmCustomer[]>('/crm/customers', { params });
        return res.data;
    },

    async getCustomerDetail(customerId: number): Promise<CrmCustomer> {
        const res = await api.get<CrmCustomer>(`/crm/customers/${customerId}`);
        return res.data;
    },

    async createCustomer(payload: {
        phone: string;
        full_name: string;
        email?: string;
        notes?: string;
    }): Promise<{ id: number; phone: string; full_name: string }> {
        const res = await api.post('/customers/', payload);
        return res.data;
    },

    async updateCustomer(
        customerId: number,
        payload: { full_name?: string; email?: string; notes?: string; tags?: string }
    ): Promise<CrmCustomer> {
        const res = await api.patch<CrmCustomer>(`/crm/customers/${customerId}`, payload);
        return res.data;
    },

    async listPromotions(activeOnly = false): Promise<Promotion[]> {
        const res = await api.get<Promotion[]>('/crm/promotions', {
            params: { active_only: activeOnly },
        });
        return res.data;
    },

    async createPromotion(payload: {
        code: string;
        name: string;
        description?: string;
        discount_type: 'percentage' | 'fixed';
        discount_value: number;
        min_order_amount?: number;
        max_discount_amount?: number;
        target_segment?: 'all' | 'vip' | 'recurrent' | 'at_risk' | 'new';
        min_loyalty_orders?: number;
        usage_limit?: number;
    }): Promise<Promotion> {
        const res = await api.post<Promotion>('/crm/promotions', payload);
        return res.data;
    },

    async updatePromotion(
        promotionId: number,
        payload: Partial<{
            name: string;
            description: string;
            discount_value: number;
            min_order_amount: number;
            target_segment: 'all' | 'vip' | 'recurrent' | 'at_risk' | 'new';
            min_loyalty_orders: number;
            usage_limit: number;
            is_active: boolean;
        }>
    ): Promise<Promotion> {
        const res = await api.patch<Promotion>(`/crm/promotions/${promotionId}`, payload);
        return res.data;
    },

    async validatePromotion(payload: {
        code: string;
        subtotal: number;
        customer_id?: number;
    }): Promise<PromotionValidationResult> {
        const res = await api.post<PromotionValidationResult>('/crm/promotions/validate', payload);
        return res.data;
    },
};
