import { api } from '../../lib/api';

export type OrderStatus =
    | 'pending'
    | 'confirmed'
    | 'preparing'
    | 'ready'
    | 'delivered'
    | 'cancelled';

export type PaymentMethod =
    | 'cash'
    | 'card'
    | 'transfer'
    | 'nequi'
    | 'daviplata'
    | 'wompi'
    | 'other';

export type PaymentStatus = 'pending' | 'completed' | 'refunded' | 'failed';

export interface OrderItem {
    id: number;
    product_id: number;
    product_name: string;
    quantity: number | string;
    unit_price: number | string;
    subtotal: number | string;
    notes?: string | null;
}

export interface OrderPayment {
    id: number;
    company_id: number;
    branch_id: number;
    order_id: number;
    amount: number | string;
    method: PaymentMethod;
    status: PaymentStatus;
    transaction_id?: string | null;
    created_at: string;
    updated_at?: string | null;
}

export interface Order {
    id: number;
    order_number: string;
    branch_id: number;
    company_id: number;
    status: OrderStatus;
    subtotal: number | string;
    discount_total?: number | string;
    tax_total: number | string;
    total: number | string;
    promotion_id?: number | null;
    discount_code?: string | null;
    customer_notes?: string | null;
    created_at: string;
    updated_at?: string | null;
    customer_id?: number | null;
    delivery_type: 'dine_in' | 'takeaway' | 'delivery' | string;
    delivery_address?: string | null;
    delivery_notes?: string | null;
    delivery_fee: number | string;
    items: OrderItem[];
    payments: OrderPayment[];
}

export interface OrderListResponse {
    items: Order[];
    total: number;
    page: number;
    page_size: number;
}

export interface OrderListParams {
    branch_id?: number;
    status?: OrderStatus;
    delivery_type?: string;
    date_from?: string;
    date_to?: string;
    search?: string;
    page?: number;
    page_size?: number;
}

export interface CreateOrderItemPayload {
    product_id: number;
    quantity: number;
    notes?: string;
    modifiers?: number[];
}

export interface PaymentCreatePayload {
    amount: number;
    method: PaymentMethod;
    transaction_id?: string;
}

export interface CreateOrderPayload {
    branch_id: number;
    items: CreateOrderItemPayload[];
    customer_notes?: string;
    payments?: PaymentCreatePayload[];
    customer_id?: number;
    promotion_code?: string;
    manual_discount?: number;
    delivery_type: 'dine_in' | 'takeaway' | 'delivery';
    delivery_address?: string;
    delivery_notes?: string;
    delivery_fee?: number;
}

export const ordersService = {
    async listOrders(params: OrderListParams = {}): Promise<OrderListResponse> {
        const res = await api.get<OrderListResponse>('/orders/', { params });
        return res.data;
    },

    async getOrder(orderId: number): Promise<Order> {
        const res = await api.get<Order>(`/orders/${orderId}`);
        return res.data;
    },

    async createOrder(payload: CreateOrderPayload): Promise<Order> {
        const res = await api.post<Order>('/orders/', payload);
        return res.data;
    },

    async updateOrderStatus(orderId: number, status: OrderStatus): Promise<Order> {
        const res = await api.patch<Order>(`/orders/${orderId}/status`, { status });
        return res.data;
    },

    async createPayment(orderId: number, payload: PaymentCreatePayload): Promise<OrderPayment> {
        const res = await api.post<OrderPayment>('/payments/', {
            order_id: orderId,
            ...payload,
        });
        return res.data;
    },

    async getOrderPayments(orderId: number): Promise<OrderPayment[]> {
        const res = await api.get<OrderPayment[]>(`/payments/order/${orderId}`);
        return res.data;
    },

    async refundPayment(paymentId: number, reason?: string): Promise<OrderPayment> {
        const res = await api.post<OrderPayment>(`/payments/${paymentId}/refund`, { reason });
        return res.data;
    },

    async downloadTicketPdf(orderId: number, type: 'receipt' | 'kitchen'): Promise<void> {
        const endpoint =
            type === 'receipt'
                ? `/tickets/order/${orderId}/receipt.pdf`
                : `/tickets/order/${orderId}/kitchen.pdf`;
        const res = await api.get(endpoint, { responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
        const link = document.createElement('a');
        link.href = url;
        link.download = `${type === 'receipt' ? 'ticket' : 'comanda'}_${orderId}.pdf`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
    },
};
