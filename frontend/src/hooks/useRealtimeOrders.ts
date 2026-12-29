import { useEffect, useRef, useState } from 'react';
import { io, Socket } from 'socket.io-client';
import { API_URL } from '../config/env';
import { useAppSelector } from '../stores/store';

interface RealtimeHandlers {
    onOrderCreated?: (order: any) => void;
    onOrderStatusChanged?: (payload: { order_id: number; status: string }) => void;
    onKitchenNewOrder?: (order: any) => void;
}

export const useRealtimeOrders = (handlers: RealtimeHandlers = {}) => {
    const token = useAppSelector((state) => state.auth.token);
    const [isConnected, setIsConnected] = useState(false);
    const handlersRef = useRef<RealtimeHandlers>(handlers);
    handlersRef.current = handlers;

    useEffect(() => {
        if (!token) {
            setIsConnected(false);
            return;
        }

        const socket: Socket = io(API_URL, {
            auth: { token },
            transports: ['websocket', 'polling'],
            reconnectionAttempts: 5,
            reconnectionDelay: 2000,
        });

        socket.on('connect', () => setIsConnected(true));
        socket.on('disconnect', () => setIsConnected(false));
        socket.on('connect_error', () => setIsConnected(false));

        socket.on('order:created', (order) => {
            handlersRef.current.onOrderCreated?.(order);
        });
        socket.on('order:status', (payload) => {
            handlersRef.current.onOrderStatusChanged?.(payload);
        });
        socket.on('kitchen:new_order', (order) => {
            handlersRef.current.onKitchenNewOrder?.(order);
        });

        return () => {
            socket.removeAllListeners();
            socket.disconnect();
            setIsConnected(false);
        };
    }, [token]);

    return { isConnected };
};
