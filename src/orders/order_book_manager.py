"""
Order Book Manager
CLOB WebSocket + REST for Polymarket CLOB V2
"""

import asyncio
import json
import logging
from typing import Dict, List, Optional, Tuple
import websockets
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderArgs


class OrderBookManager:
    """
    Manages order book data via CLOB WebSocket and REST API.
    Implements stale quote protection and batch order operations.
    """
    
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        
        # CLOB client
        self._client = None
        self._ws = None
        self._ws_connected = False
        
        # Local order book cache
        self._bids = {}  # market_id -> list of (price, size)
        self._asks = {}
        self._my_orders = {}  # order_id -> order details
        
        # Stale protection
        self._last_update = {}
        
    async def connect(self):
        """Connect to CLOB WebSocket."""
        try:
            # Initialize REST client
            host = self.config.get('clob_api_url', 'https://clob.polymarket.com')
            
            self._client = ClobClient(
                host=host,
                key=self.config.get('private_key', ''),
                chain_id=137 if self.config.get('network') == 'polygon' else 1
            )
            
            # Connect WebSocket
            ws_url = host.replace('https://', 'wss://')
            self._ws = await websockets.connect(f"{ws_url}/book")
            self._ws_connected = True
            
            # Subscribe to order book updates
            await self._subscribe_orderbook()
            
            # Start listener
            asyncio.create_task(self._ws_listener())
            
            self.logger.info("CLOB WebSocket connected")
            
        except Exception as e:
            self.logger.error(f"Failed to connect to CLOB: {e}")
            raise
            
    async def _subscribe_orderbook(self):
        """Subscribe to order book updates."""
        await self._ws.send(json.dumps({
            'type': 'subscribe',
            'channel': 'book',
            'markets': '*'  # Subscribe to all markets
        }))
        
    async def _ws_listener(self):
        """Listen for WebSocket updates."""
        try:
            async for message in self._ws:
                data = json.loads(message)
                await self._handle_update(data)
                
        except Exception as e:
            self.logger.error(f"WebSocket error: {e}")
            self._ws_connected = False
            
    async def _handle_update(self, data: dict):
        """Handle order book update."""
        try:
            msg_type = data.get('type')
            
            if msg_type == 'book':
                market_id = data.get('market')
                
                # Update bids
                bids_raw = data.get('bids', [])
                self._bids[market_id] = [(float(p), float(s)) for p, s in bids_raw]
                
                # Update asks
                asks_raw = data.get('asks', [])
                self._asks[market_id] = [(float(p), float(s)) for p, s in asks_raw]
                
                # Update timestamp
                self._last_update[market_id] = asyncio.get_event_loop().time()
                
            elif msg_type == 'order':
                # My order update
                order = data.get('order', {})
                order_id = order.get('orderID')
                
                if order_id:
                    self._my_orders[order_id] = order
                    
        except Exception as e:
            self.logger.error(f"Error handling update: {e}")
            
    def get_level_2(self, market_id: str) -> Tuple[List, List]:
        """
        Get level 2 order book.
        
        Returns: (bids, asks) - each is list of (price, size)
        """
        bids = self._bids.get(market_id, [])
        asks = self._asks.get(market_id, [])
        return bids, asks
        
    def get_midpoint(self, market_id: str) -> Optional[float]:
        """Get current midpoint price."""
        bids, asks = self.get_level_2(market_id)
        
        if not bids or not asks:
            return None
            
        best_bid = bids[0][0]
        best_ask = asks[0][0]
        
        return (best_bid + best_ask) / 2
        
    def get_spread(self, market_id: str) -> Optional[float]:
        """Get current spread in bps."""
        bids, asks = self.get_level_2(market_id)
        
        if not bids or not asks:
            return None
            
        best_bid = bids[0][0]
        best_ask = asks[0][0]
        
        if best_bid == 0:
            return None
            
        return (best_ask - best_bid) / best_bid * 10000
        
    def is_stale(self, market_id: str, max_age_seconds: int = 60) -> bool:
        """Check if order book data is stale."""
        if market_id not in self._last_update:
            return True
            
        age = asyncio.get_event_loop().time() - self._last_update[market_id]
        return age > max_age_seconds
        
    async def post_orders(self, orders: List[Dict]) -> List[str]:
        """
        Post multiple orders in batch.
        
        Returns: List of order IDs
        """
        if not self._client:
            self.logger.error("CLOB client not initialized")
            return []
            
        order_ids = []
        
        try:
            for order_spec in orders:
                # Build order arguments
                args = OrderArgs(
                    market=order_spec['market_id'],
                    side=order_spec['side'],  # YES or NO
                    size=order_spec['size'],
                    price=order_spec['price'],
                    post_only=order_spec.get('post_only', True),
                    cancel_previous=order_spec.get('cancel_previous', False)
                )
                
                # Post order
                result = await self._client.post_order(args)
                order_id = result.get('orderID') or result.get('id')
                
                if order_id:
                    order_ids.append(order_id)
                    self._my_orders[order_id] = {
                        **order_spec,
                        'orderID': order_id,
                        'status': 'pending'
                    }
                    self.logger.info(f"Posted order {order_id}: {order_spec['side']} @ {order_spec['price']}")
                    
        except Exception as e:
            self.logger.error(f"Error posting orders: {e}")
            
        return order_ids
        
    async def cancel_orders(self, market_id: str) -> int:
        """
        Cancel all orders for a market.
        
        Returns: Number of orders cancelled
        """
        if not self._client:
            return 0
            
        cancelled = 0
        
        try:
            # Find orders for this market
            orders_to_cancel = [
                order_id for order_id, order in self._my_orders.items()
                if order.get('market_id') == market_id and order.get('status') != 'filled'
            ]
            
            # Cancel in batch
            for order_id in orders_to_cancel:
                result = await self._client.cancel_order(order_id)
                if result.get('success'):
                    cancelled += 1
                    self._my_orders[order_id]['status'] = 'cancelled'
                    
        except Exception as e:
            self.logger.error(f"Error cancelling orders: {e}")
            
        self.logger.info(f"Cancelled {cancelled} orders for {market_id}")
        return cancelled
        
    async def cancel_all(self):
        """Cancel ALL orders."""
        if not self._client:
            return
            
        try:
            result = await self._client.cancel_all()
            self.logger.info(f"Cancel all: {result}")
            
            # Update status
            for order in self._my_orders.values():
                order['status'] = 'cancelled'
                
        except Exception as e:
            self.logger.error(f"Error cancelling all orders: {e}")
            
    def get_my_orders(self, market_id: Optional[str] = None) -> List[Dict]:
        """Get my open orders."""
        orders = []
        
        for order in self._my_orders.values():
            if order.get('status') == 'filled':
                continue
            if market_id and order.get('market_id') != market_id:
                continue
            orders.append(order)
            
        return orders
        
    def get_my_position(self, market_id: str) -> float:
        """Get my position in a market."""
        position = 0.0
        
        for order in self._my_orders.values():
            if order.get('market_id') != market_id:
                continue
            if order.get('status') == 'filled':
                size = float(order.get('size', 0))
                if order.get('side') == 'YES':
                    position += size
                else:
                    position -= size
                    
        return position
        
    async def close(self):
        """Close connections."""
        if self._ws:
            await self._ws.close()
        self._ws_connected = False
