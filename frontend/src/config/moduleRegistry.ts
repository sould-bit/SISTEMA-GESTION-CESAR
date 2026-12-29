import { api } from '../lib/api';

export interface ModuleMetadata {
    id: string;
    name: string;
    description: string;
    category: 'core' | 'addon' | 'vertical';
    vertical?: string | null;
    dependencies: string[];
}

export interface VerticalPreset {
    id: string;
    name: string;
    default_modules: string[];
}

export interface WorkflowConfig {
    business_type: string;
    status_labels: Record<string, string>;
    transitions: Record<string, string[]>;
}

export interface CompanyModulesConfig {
    company_id: number;
    company_name: string;
    business_type: string;
    enabled_modules: string[];
    available_modules: ModuleMetadata[];
    available_verticals: VerticalPreset[];
    workflow: WorkflowConfig;
}

export interface SidebarNavItem {
    name: string;
    path: string;
    icon: string;
    requiredModule?: string;
    requiredPermission?: string;
    submenu?: {
        name: string;
        path: string;
        icon: string;
        requiredModule?: string;
        requiredPermission?: string;
    }[];
}

export const SIDEBAR_NAV_ITEMS: SidebarNavItem[] = [
    { name: 'Dashboard', path: '/admin/dashboard', icon: 'dashboard', requiredModule: 'core' },
    { name: 'POS', path: '/admin/pos', icon: 'point_of_sale', requiredModule: 'pos', requiredPermission: 'orders.create' },
    { name: 'Pedidos', path: '/admin/orders', icon: 'receipt_long', requiredModule: 'pos', requiredPermission: 'orders.read' },
    { name: 'Caja', path: '/admin/cash', icon: 'payments', requiredModule: 'cash', requiredPermission: 'cash.read' },
    { name: 'Catálogo & Menú', path: '/admin/catalog', icon: 'menu_book', requiredModule: 'pos', requiredPermission: 'products.read' },
    { name: 'CRM & Promos', path: '/admin/crm', icon: 'loyalty', requiredModule: 'crm_loyalty', requiredPermission: 'customers.read' },
    { name: 'Inventario', path: '/admin/inventory', icon: 'inventory_2', requiredModule: 'inventory_bom', requiredPermission: 'inventory.read' },
    {
        name: 'Cocina & Recetas',
        path: '/kitchen',
        icon: 'restaurant',
        requiredModule: 'restaurant_kitchen',
        submenu: [
            {
                name: 'Ingeniería de Menú',
                path: '/kitchen/menu-engineering',
                icon: 'analytics',
                requiredModule: 'restaurant_menu_engineering',
                requiredPermission: 'reports.sales',
            },
            {
                name: 'Recetas e Insumos',
                path: '/admin/setup',
                icon: 'tune',
                requiredModule: 'restaurant_kitchen',
                requiredPermission: 'settings.read',
            },
        ],
    },
    { name: 'Staff', path: '/admin/staff', icon: 'group', requiredModule: 'core', requiredPermission: 'users.read' },
    { name: 'Sucursales', path: '/admin/branches', icon: 'store', requiredModule: 'core', requiredPermission: 'branches.read' },
    { name: 'Módulos & Pagos', path: '/admin/modules', icon: 'extension', requiredModule: 'core', requiredPermission: 'settings.read' },
];

export const DEFAULT_STATUS_LABELS: Record<string, string> = {
    pending: 'Pendiente',
    confirmed: 'Confirmado',
    preparing: 'En Preparación',
    ready: 'Listo',
    delivered: 'Entregado',
    cancelled: 'Cancelado',
};

export const VERTICAL_DISPLAY_LABELS: Record<string, string> = {
    food_express: 'POS Ágil + CRM',
    restaurant: 'Restaurante',
    carwash: 'Lavadero',
    generic: 'Operación',
};

export async function fetchCompanyModules(): Promise<CompanyModulesConfig> {
    const res = await api.get<CompanyModulesConfig>('/config/modules');
    return res.data;
}

export async function updateCompanyModules(payload: {
    business_type?: string;
    enabled_modules?: string[];
}): Promise<CompanyModulesConfig> {
    const res = await api.put<CompanyModulesConfig>('/config/modules', payload);
    return res.data;
}
