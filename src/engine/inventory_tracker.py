"""
Inventory Tracker
Tracks positions and net delta across all markets
"""

import logging
from typing import Dict, Optional
from collections import defaultdict


class InventoryTracker:
    """
    Tracks inventory positions and calculates net delta exposure.
    Delta = sum of (position * yes_probability) across all markets.
    """
    
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        
        # Positions: market_id -> {'yes': float, 'no': float}
        self._positions = defaultdict(lambda: {'yes': 0, 'no': 0})
        
        # Fills: list of executed trades
        self._fills = []
        
        # Running totals
        self._total_pnl = 0.0
        self._daily_pnl = 0.0
        self._daily_start_time = None
        
    def update_position(self, market_id: str, yes_qty: float, no_qty: float, price: float, side: str):
        """
        Update position based on fill.
        
        Args:
            market_id: Market ID
            yes_qty: YES quantity filled
            no_qty: NO quantity filled
            price: Fill price
            side: 'buy' or 'sell'
        """
        # Determine if long or short
        if side == 'buy':
            self._positions[market_id]['yes'] += yes_qty
            self._positions[market_id]['no'] -= no_qty  # If you buy YES, you have short NO
        else:
            self._positions[market_id]['yes'] -= yes_qty  # If you sell YES, you have short YES
            self._positions[market_id]['no'] += no_qty
            
        # Record fill
        self._fills.append({
            'market_id': market_id,
            'yes_qty': yes_qty,
            'no_qty': no_qty,
            'price': price,
            'side': side,
            'timestamp': self._get_timestamp()
        })
        
        self.logger.debug(f"Fill recorded: {side} {yes_qty} YES @ {price} in {market_id}")
        
    def get_position(self, market_id: str) -> Dict[str, float]:
        """Get position for a specific market."""
        return self._positions[market_id]
        
    def get_net_position(self, market_id: str) -> float:
        """
        Get net position in a market.
        
        Positive = long YES (profit if YES wins)
        Negative = short YES (profit if NO wins)
        """
        pos = self._positions[market_id]
        # Net position = YES - NO
        return pos['yes'] - pos['no']
        
    def get_net_delta(self, fair_prices: Optional[Dict[str, float]] = None) -> float:
        """
        Calculate net delta across all markets.
        
        Delta = sum of (net_position * fair_price) for each market.
        We want delta close to 0 for delta-neutral trading.
        
        Args:
            fair_prices: Optional dict of market_id -> fair probability
            
        Returns:
            Net delta (should be < 0.05 for delta-neutral)
        """
        net_delta = 0.0
        
        for market_id, pos in self._positions.items():
            net_pos = pos['yes'] - pos['no']
            
            # Use provided fair price or assume 0.5
            fair_price = fair_prices.get(market_id, 0.5) if fair_prices else 0.5
            
            # Delta contribution
            net_delta += net_pos * fair_price
            
        return net_delta
        
    def update_pnl(self, market_id: str, final_price: float, settled: bool = False):
        """
        Update PnL when market resolves.
        
        Args:
            market_id: Market that settled
            final_price: Final YES price (1 if YES won, 0 if NO won)
            settled: Whether market is fully settled
        """
        pos = self.get_net_position(market_id)
        
        # PnL = position * (final_price - entry_price)
        # This is simplified - you'd need to track entry prices
        pnl = pos * final_price
        
        self._total_pnl += pnl
        self._daily_pnl += pnl
        
        if settled:
            # Clear position
            self._positions.pop(market_id, None)
            
        self.logger.info(f"Market {market_id} resolved at {final_price}. PnL: {pnl:.2f}")
        
    def get_total_pnl(self) -> float:
        """Get total PnL."""
        return self._total_pnl
        
    def get_daily_pnl(self) -> float:
        """Get daily PnL."""
        return self._daily_pnl
        
    def reset_daily_pnl(self):
        """Reset daily PnL tracker."""
        self._daily_pnl = 0.0
        self._daily_start_time = self._get_timestamp()
        
    def get_total_exposure_usd(self) -> float:
        """Get total exposure in USD notional."""
        total = 0.0
        
        for pos in self._positions.values():
            # Exposure = sum of absolute positions (assuming $1 per unit)
            total += abs(pos['yes'])
            total += abs(pos['no'])
            
        return total
        
    def get_fills(self, market_id: Optional[str] = None, limit: int = 100) -> list:
        """Get recent fills."""
        fills = self._fills
        
        if market_id:
            fills = [f for f in fills if f['market_id'] == market_id]
            
        return fills[-limit:]
        
    def _get_timestamp(self) -> float:
        """Get current timestamp."""
        import time
        return time.time()
        
    def get_state(self) -> Dict:
        """Get full inventory state."""
        return {
            'positions': dict(self._positions),
            'total_pnl': self._total_pnl,
            'daily_pnl': self._daily_pnl,
            'net_delta': self.get_net_delta(),
            'total_exposure_usd': self.get_total_exposure_usd(),
            'num_markets': len(self._positions)
        }
