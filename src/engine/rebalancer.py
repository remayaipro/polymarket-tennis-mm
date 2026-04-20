"""
Rebalancer
Flattens delta exposure using FOK or CTF orders
"""

import logging
from typing import Dict, List


class Rebalancer:
    """
    Rebalances inventory to maintain delta neutrality.
    
    Methods:
    - FOK (Fill-Or-Kill): Execute immediately or cancel
    - CTF (Cancel-Then-Fill): Cancel existing, then post new
    """
    
    def __init__(self, config: dict, logger: logging.Logger, alerts):
        self.config = config
        self.logger = logger
        self.alerts = alerts
        
        self.rebalance_threshold = config.get('rebalance_threshold', 0.05)
        self.rebalance_type = config.get('rebalance_type', 'FOK')
        
    async def rebalance(self, net_delta: float) -> Dict:
        """
        Rebalance to flatten delta exposure.
        
        Args:
            net_delta: Current net delta exposure
            
        Returns:
            Rebalance result details
        """
        if abs(net_delta) < self.rebalance_threshold:
            return {'action': 'none', 'reason': 'delta_within_threshold'}
            
        self.logger.info(f"Rebalancing: net_delta={net_delta:.4f}")
        await self.alerts.send_rebalance_alert(net_delta)
        
        # Determine rebalance direction
        if net_delta > 0:
            # Too long - need to sell YES (buy NO)
            action = 'sell'
            target_side = 'NO'
        else:
            # Too short - need to buy YES (sell NO)
            action = 'buy'
            target_side = 'YES'
            
        # Execute rebalance
        if self.rebalance_type == 'FOK':
            result = await self._rebalance_fok(action, abs(net_delta))
        else:
            result = await self._rebalance_ctf(action, abs(net_delta))
            
        return result
        
    async def _rebalance_fok(self, action: str, size: float) -> Dict:
        """
        Fill-Or-Kill rebalance.
        
        Places aggressive order that must fill completely or be cancelled.
        """
        # Calculate price (aggressive - cross spread)
        # For simplicity, use 1% worse than mid
        if action == 'sell':
            # Selling YES, price slightly below mid
            price = 0.49  # Simplified
        else:
            # Buying YES, price slightly above mid
            price = 0.51  # Simplified
            
        # In production, get actual mid from order book
        self.logger.info(f"FOK Rebalance: {action} {size} @ {price}")
        
        # Would submit FOK order here
        # result = await orderbook.submit_fok_order(...)
        
        return {
            'action': 'fok',
            'side': action,
            'size': size,
            'price': price,
            'filled': True  # Simplified
        }
        
    async def _rebalance_ctf(self, action: str, size: float) -> Dict:
        """
        Cancel-Then-Fill rebalance.
        
        1. Cancel existing orders on the side we need to trade
        2. Post new aggressive order
        """
        self.logger.info(f"CTF Rebalance: {action} {size}")
        
        # Step 1: Cancel - would cancel existing orders
        # await orderbook.cancel_side(target_side)
        
        # Step 2: Fill - place aggressive order
        # result = await orderbook.place_aggressive_order(...)
        
        return {
            'action': 'ctf',
            'side': action,
            'size': size,
            'cancelled_orders': 0,  # Would count
            'filled': True
        }
        
    def adjust_quote_skew(self, current_skew: float, net_delta: float) -> float:
        """
        Adjust quote skew to naturally rebalance.
        
        This makes quotes less attractive on the side you're already exposed to.
        """
        # If long delta, reduce bid size and price, increase ask
        delta_adjustment = self.skew_factor * (net_delta / 1.0)
        
        return current_skew + delta_adjustment
