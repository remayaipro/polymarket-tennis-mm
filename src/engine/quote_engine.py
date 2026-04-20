"""
Quote Engine
Generates two-sided quotes with spread and skew
"""

import logging
from typing import Dict, List, Tuple, Optional


class QuoteEngine:
    """
    Generates market-making quotes for tennis markets.
    
    Features:
    - Two-sided quoting (bid/ask)
    - Inventory skew (widen on side you're long)
    - Spread adjustment based on volatility
    - GTD (Good-Till-Date) for stale protection
    """
    
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        
        # Base parameters
        self.base_spread_bps = config.get('spread_bps', 50)  # 50 bps = 0.5%
        self.skew_factor = config.get('skew_factor', 0.3)
        self.max_position = config.get('max_position_usd', 1000)
        
        # Quote sizes
        self.min_size = 0.1  # Min order size
        self.max_size = 10   # Max order size
        
    def generate_quotes(
        self,
        market_id: str,
        fair_price: float,
        position: float,
        net_delta: float,
        bids: List[Tuple[float, float]],
        asks: List[Tuple[float, float]]
    ) -> List[Dict]:
        """
        Generate two-sided quotes.
        
        Args:
            market_id: Market to quote
            fair_price: Estimated fair probability
            position: Current position in market
            net_delta: Net delta across all markets
            bids: Current order book bids
            asks: Current order book asks
            
        Returns:
            List of order specs
        """
        quotes = []
        
        # Get current best prices
        best_bid = bids[0][0] if bids else fair_price - 0.01
        best_ask = asks[0][0] if asks else fair_price + 0.01
        
        # Calculate adjusted spread
        spread_bps = self._calculate_spread(fair_price, best_bid, best_ask)
        
        # Calculate skew based on inventory
        skew = self._calculate_skew(position, net_delta)
        
        # Generate bid (buy YES = bid)
        bid_price = fair_price - spread_bps / 20000 - skew
        bid_price = max(0.01, min(0.99, bid_price))  # Clamp
        
        # Generate ask (sell YES = ask)
        ask_price = fair_price + spread_bps / 20000 + skew
        ask_price = max(0.01, min(0.99, ask_price))  # Clamp
        
        # Calculate sizes
        bid_size = self._calculate_size(bid_price, position, 'bid')
        ask_size = self._calculate_size(ask_price, position, 'ask')
        
        # Only quote if spread is positive
        if ask_price > bid_price and bid_size >= self.min_size and ask_size >= self.min_size:
            quotes.append({
                'market_id': market_id,
                'side': 'YES',
                'price': bid_price,
                'size': bid_size,
                'post_only': True,
                'cancel_previous': False,
                'order_type': 'GTD',
                'expires_in': 60  # 60 seconds GTD
            })
            
            quotes.append({
                'market_id': market_id,
                'side': 'NO',  # Selling YES = buying NO
                'price': 1 - ask_price,  # NO price = 1 - YES price
                'size': ask_size,
                'post_only': True,
                'cancel_previous': False,
                'order_type': 'GTD',
                'expires_in': 60
            })
            
        return quotes
        
    def _calculate_spread(
        self,
        fair_price: float,
        best_bid: float,
        best_ask: float
    ) -> float:
        """
        Calculate dynamic spread based on competition and vol.
        
        Returns spread in basis points.
        """
        # Current market spread
        market_spread = (best_ask - best_bid) if best_ask > best_bid else self.base_spread_bps / 100
        
        # Base spread in decimal
        base_spread = self.base_spread_bps / 10000
        
        # Widen spread if market is illiquid
        if not best_bid or not best_ask:
            return self.base_spread_bps * 2
            
        # Take wider of our base or 1.5x market spread
        effective_spread = max(base_spread, market_spread * 1.5)
        
        return effective_spread * 10000  # Convert to bps
        
    def _calculate_skew(self, position: float, net_delta: float) -> float:
        """
        Calculate price skew based on inventory.
        
        If we're long, we want to sell more (widen bid, tighten ask)
        If we're short, we want to buy more (tighten bid, widen ask)
        """
        # Position influence (0 to skew_factor)
        pos_skew = self.skew_factor * (position / self.max_position)
        
        # Delta influence
        delta_skew = self.skew_factor * (net_delta / 1.0)  # Normalize delta
        
        # Combined skew
        total_skew = pos_skew + delta_skew
        
        # Clamp to reasonable range
        return max(-0.1, min(0.1, total_skew))
        
    def _calculate_size(
        self,
        price: float,
        position: float,
        side: str
    ) -> float:
        """
        Calculate order size based on price and position.
        
        Smaller sizes when:
        - Price is far from fair
        - We're heavily positioned on that side
        """
        # Base size
        size = self.max_size / 2
        
        # Reduce if we're on the side we're already long/short
        if side == 'bid' and position > 0:
            # Long YES - reduce bid size
            reduction = min(0.8, abs(position) / self.max_position)
            size *= (1 - reduction)
        elif side == 'ask' and position < 0:
            # Short YES (long NO) - reduce ask size
            reduction = min(0.8, abs(position) / self.max_position)
            size *= (1 - reduction)
            
        # Reduce if far from par (simplified)
        # In production, use your fair value model
        
        # Clamp to min/max
        return max(self.min_size, min(self.max_size, size))
        
    def estimate_rebate(
        self,
        quote_price: float,
        size: float,
        side: str
    ) -> float:
        """
        Estimate maker rebate for a quote.
        
        Polymarket: 0% maker fee + 25% rebate on spread
        """
        if side == 'bid':
            # Buy YES - rebate = size * price * 0.0025
            return size * quote_price * 0.0025
        else:
            # Sell YES - rebate = size * (1-price) * 0.0025
            return size * (1 - quote_price) * 0.0025
