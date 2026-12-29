import { useCallback } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
    CompanyModulesConfig,
    DEFAULT_STATUS_LABELS,
    fetchCompanyModules,
} from '../config/moduleRegistry';
import { useAppSelector } from '../stores/store';

const FALLBACK_MODULES = [
    'core',
    'pos',
    'cash',
    'inventory_bom',
    'restaurant_kitchen',
    'restaurant_delivery',
    'restaurant_menu_engineering',
];

export const useCompanyModules = () => {
    const { isAuthenticated, token, user } = useAppSelector((state) => state.auth);
    const queryClient = useQueryClient();

    const { data, isLoading } = useQuery<CompanyModulesConfig>({
        queryKey: ['company-modules', user?.company_id],
        queryFn: fetchCompanyModules,
        enabled: isAuthenticated && !!token,
        staleTime: 5 * 60 * 1000,
        retry: 1,
    });

    const enabledModules = data?.enabled_modules ?? FALLBACK_MODULES;
    const businessType = data?.business_type ?? 'restaurant';
    const companyName = data?.company_name ?? '';
    const statusLabels = data?.workflow?.status_labels ?? DEFAULT_STATUS_LABELS;

    const hasModule = useCallback(
        (moduleId?: string) => {
            if (!moduleId) return true;
            return enabledModules.includes(moduleId);
        },
        [enabledModules]
    );

    const refresh = useCallback(() => {
        return queryClient.invalidateQueries({ queryKey: ['company-modules', user?.company_id] });
    }, [queryClient, user?.company_id]);

    return {
        config: data ?? null,
        isLoading,
        hasModule,
        enabledModules,
        companyName,
        businessType,
        statusLabels,
        refresh,
    };
};
