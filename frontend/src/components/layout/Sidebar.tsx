import { useState, useMemo } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { APP_NAME } from '../../config/env';
import { SIDEBAR_NAV_ITEMS, VERTICAL_DISPLAY_LABELS } from '../../config/moduleRegistry';
import { useCompanyModules } from '../../hooks/useCompanyModules';
import { useRealtimeOrders } from '../../hooks/useRealtimeOrders';

export const Sidebar = () => {
    const location = useLocation();
    const { hasModule, companyName, businessType } = useCompanyModules();
    const { isConnected } = useRealtimeOrders();
    const [expandedMenus, setExpandedMenus] = useState<string[]>(['/kitchen']);

    const visibleItems = useMemo(() => {
        return SIDEBAR_NAV_ITEMS
            .filter((item) => hasModule(item.requiredModule))
            .map((item) => ({
                ...item,
                submenu: item.submenu?.filter((sub) => hasModule(sub.requiredModule)),
            }));
    }, [hasModule]);

    const toggleSubmenu = (path: string) => {
        setExpandedMenus(prev =>
            prev.includes(path)
                ? prev.filter(p => p !== path)
                : [...prev, path]
        );
    };

    const isPathActive = (path: string) => {
        return location.pathname === path || location.pathname.startsWith(path + '/');
    };

    const verticalLabel = VERTICAL_DISPLAY_LABELS[businessType] || 'Operación';
    const brandIcon =
        businessType === 'carwash'
            ? 'local_car_wash'
            : businessType === 'food_express'
            ? 'icecream'
            : businessType === 'generic'
            ? 'storefront'
            : 'fastfood';

    return (
        <aside className="hidden lg:flex flex-col w-64 h-full border-r border-border-dark bg-[#0B1120] shrink-0 font-sans">
            <div className="flex flex-col h-full p-4">
                {/* Logo Area */}
                <div className="flex items-center gap-3 px-2 mb-8 mt-2">
                    <div className="bg-accent-orange/10 flex items-center justify-center rounded-lg size-10 text-accent-orange">
                        <span className="material-symbols-outlined">{brandIcon}</span>
                    </div>
                    <div className="flex flex-col min-w-0">
                        <h1 className="text-white text-base font-bold leading-none tracking-tight truncate">
                            {companyName || APP_NAME}
                        </h1>
                        <p className="text-text-muted text-xs font-normal mt-1">{verticalLabel}</p>
                    </div>
                </div>

                {/* Navigation */}
                <nav className="flex flex-col gap-1 flex-1 overflow-y-auto">
                    {visibleItems.map((item) => {
                        const isActive = isPathActive(item.path);
                        const isExpanded = expandedMenus.includes(item.path);
                        const hasSubmenu = item.submenu && item.submenu.length > 0;

                        return (
                            <div key={item.path}>
                                {hasSubmenu ? (
                                    <button
                                        onClick={() => toggleSubmenu(item.path)}
                                        className={`
                                            w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-lg transition-all
                                            ${isActive
                                                ? 'bg-accent-orange/10 text-accent-orange border border-accent-orange/20'
                                                : 'text-text-muted hover:text-white hover:bg-white/5'
                                            }
                                        `}
                                    >
                                        <div className="flex items-center gap-3">
                                            <span className={`material-symbols-outlined ${isActive ? 'fill-1' : ''}`}>
                                                {item.icon}
                                            </span>
                                            <span className="text-sm font-medium">{item.name}</span>
                                        </div>
                                        <span className={`material-symbols-outlined text-[18px] transition-transform ${isExpanded ? 'rotate-180' : ''}`}>
                                            expand_more
                                        </span>
                                    </button>
                                ) : (
                                    <Link
                                        to={item.path}
                                        className={`
                                            flex items-center gap-3 px-3 py-2.5 rounded-lg transition-all
                                            ${isActive
                                                ? 'bg-accent-orange/10 text-accent-orange border border-accent-orange/20 shadow-[0_0_10px_rgba(255,107,0,0.1)]'
                                                : 'text-text-muted hover:text-white hover:bg-white/5'
                                            }
                                        `}
                                    >
                                        <span className={`material-symbols-outlined ${isActive ? 'fill-1' : ''}`}>
                                            {item.icon}
                                        </span>
                                        <span className="text-sm font-medium">{item.name}</span>
                                    </Link>
                                )}

                                {/* Submenu */}
                                {hasSubmenu && isExpanded && (
                                    <div className="ml-4 mt-1 space-y-1 border-l border-border-dark pl-3">
                                        {item.submenu!.map((subItem) => {
                                            const isSubActive = location.pathname === subItem.path;
                                            return (
                                                <Link
                                                    key={subItem.path}
                                                    to={subItem.path}
                                                    className={`
                                                        flex items-center gap-2 px-3 py-2 rounded-lg transition-all text-sm
                                                        ${isSubActive
                                                            ? 'bg-accent-orange/10 text-accent-orange'
                                                            : 'text-text-muted hover:text-white hover:bg-white/5'
                                                        }
                                                    `}
                                                >
                                                    <span className="material-symbols-outlined text-[18px]">
                                                        {subItem.icon}
                                                    </span>
                                                    <span>{subItem.name}</span>
                                                </Link>
                                            );
                                        })}
                                    </div>
                                )}
                            </div>
                        );
                    })}
                </nav>

                {/* System Status (Live WebSocket state) */}
                <div className="mt-4 px-3 py-3 rounded-lg bg-card-dark/50 border border-border-dark">
                    <div className="flex items-center justify-between mb-2">
                        <span className="text-xs text-text-muted font-medium">Tiempo Real</span>
                        <span className={`flex size-2 rounded-full ${isConnected ? 'bg-status-success animate-pulse' : 'bg-gray-500'}`}></span>
                    </div>
                    <p className={`text-xs font-mono ${isConnected ? 'text-status-success' : 'text-text-muted'}`}>
                        {isConnected ? 'Sync: Live' : 'Sync: Offline'}
                    </p>
                    <p className="text-[10px] text-gray-500 font-mono mt-1">vertical: {businessType}</p>
                </div>
            </div>
        </aside>
    );
};
