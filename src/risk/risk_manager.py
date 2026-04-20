"""
Risk Manager
Circuit breakers, position limits, and risk controls
"""

import logging
import time
from typing import Dict, Optional
from collections import defaultdict, deque


class RiskManager:
    """
    Risk management with circuit breakers and position limits.
    
    Circuit breakers:
    - Price sanity check
    - Volatility spike
    - Exposure breach
    - Daily loss limit
    - WebSocket disconnect
    - Error rate
    """
    
    def __init__(self, config: dict, logger: logging.Logger, alerts):
        self.config = config
        self.logger = logger
        self.alerts = alerts
        
        # Limits
        self.max_position_usd = config.get('max_position_usd', 1000)
        self.max_daily_loss = config.get('max_daily_loss', 100)
        self.max_slippage_bps = config.get('max_slippage_bps', 100)
        
        # Circuit breaker states
        self._breakers = {
            'price_sanity': False,
            'vol_spike': False,
            'exposure_breach': False,
            'daily_loss': False,
            'ws_disconnect': False,
            'error_rate': False
        }
        
        # Error tracking (for error rate breaker)
        self._errors = deque(maxlen=100)
        self._error_rate_threshold = 0.2  # 20% errors triggers breaker
        self._error_rate_window = 60  # 1 minute window
        
        # Tracking
        self._last_ws_heartbeat = time.time()
        self._ws_timeout_seconds = 60
        
        # Pause state
        self._paused_until = 0
        
    def can_trade(self, market_id: str) -> bool:
        """
        Check if trading is allowed.
        
        Returns True if all checks pass.
        """
        # Check pause
        if time.time() < self._paused_until:
            return False
            
        # Check all circuit breakers
        for name, tripped in self._breakers.items():
            if tripped:
                self.logger.warning(f"Circuit breaker TRIPPED: {name}")
                return False
                
        return True
        
    def check_price_sanity(self, market_id: str, price: float, fair_price: float) -> bool:
        """
        Check if price is sane vs fair value.
        
        Trips breaker if price is > 50% away from fair value.
        """
        if fair_price == 0:
            return True
            
        deviation = abs(price - fair_price) / fair_price
        
        if deviation > 0.5:
            self.logger.warning(f"Price sanity check failed: price={price}, fair={fair_price}, deviation={deviation:.2%}")
            self._trip_breaker('price_sanity', f"Price deviation {deviation:.2%} exceeds 50%")
            return False
            
        return True
        
    def check_volatility(self, market_id: str, price_changes: list) -> bool:
        """
        Check for volatility spike.
        
        Trips breaker if vol > 3x normal.
        """
        if len(price_changes) < 5:
            return True
            
        # Calculate recent volatility
        import numpy as np
        vol = np.std(price_changes[-10:]) if len(price_changes) >= 10 else np.std(price_changes)
        
        # Compare to historical average (simplified)
        avg_vol = 0.01  # 1% normal tick
        
        if vol > avg_vol * 3:
            self.logger.warning(f"Volatility spike detected: {vol:.4f} vs normal {avg_vol:.4f}")
            self._trip_breaker('vol_spike', f"Volatility {vol:.4f} > 3x normal")
            return False
            
        return True
        
    def check_exposure(self, net_delta: float, threshold: float = 0.05) -> bool:
        """
        Check if exposure exceeds threshold.
        """
        if abs(net_delta) > threshold:
            self.logger.warning(f"Exposure breach: delta={net_delta:.4f} > {threshold}")
            self._trip_breaker('exposure_breach', f"Net delta {net_delta:.4f} exceeds threshold")
            return False
            
        return True
        
    def check_daily_loss(self, daily_pnl: float) -> bool:
        """
        Check if daily loss limit exceeded.
        """
        if daily_pnl < -self.max_daily_loss:
            self.logger.warning(f"Daily loss limit exceeded: {daily_pnl:.2f} < {-self.max_daily_loss}")
            self._trip_breaker('daily_loss', f"Daily loss {daily_pnl:.2f} exceeds limit")
            return False
            
        return True
        
    def check_ws_heartbeat(self) -> bool:
        """
        Check if WebSocket is still connected.
        """
        elapsed = time.time() - self._last_ws_heartbeat
        
        if elapsed > self._ws_timeout_seconds:
            self.logger.warning(f"WebSocket heartbeat timeout: {elapsed:.1f}s")
            self._trip_breaker('ws_disconnect', f"No WS heartbeat for {elapsed:.1f}s")
            return False
            
        return True
        
    def record_error(self, error: Exception):
        """Record an error for error rate tracking."""
        self._errors.append(time.time())
        
        # Check error rate
        recent_errors = sum(1 for t in self._errors if time.time() - t < self._error_rate_window)
        error_rate = recent_errors / len(self._errors) if self._errors else 0
        
        if error_rate > self._error_rate_threshold:
            self.logger.warning(f"Error rate {error_rate:.2%} exceeds threshold")
            self._trip_breaker('error_rate', f"Error rate {error_rate:.2%} too high")
            
    def update_ws_heartbeat(self):
        """Update WebSocket heartbeat timestamp."""
        self._last_ws_heartbeat = time.time()
        
    def pause_trading(self, duration_seconds: int):
        """Pause trading for a duration."""
        self._paused_until = time.time() + duration_seconds
        self.logger.info(f"Trading paused for {duration_seconds}s")
        
    def _trip_breaker(self, name: str, reason: str):
        """Trip a circuit breaker."""
        if not self._breakers[name]:
            self._breakers[name] = True
            self.logger.error(f"CIRCUIT BREAKER TRIPPED: {name} - {reason}")
            
            # Send alert
            asyncio_run(self.alerts.send_circuit_breaker_alert(f"{name}: {reason}"))
            
    def reset_breaker(self, name: str):
        """Reset a circuit breaker (manual override)."""
        self.logger.warning(f"Resetting circuit breaker: {name}")
        self._breakers[name] = False
        
    def reset_all_breakers(self):
        """Reset all circuit breakers (emergency override)."""
        self.logger.warning("EMERGENCY: Resetting all circuit breakers")
        for name in self._breakers:
            self._breakers[name] = False
            
    def get_breaker_status(self) -> Dict[str, bool]:
        """Get status of all circuit breakers."""
        return dict(self._breakers)
        
    def get_risk_state(self) -> Dict:
        """Get full risk state."""
        return {
            'breakers': self.get_breaker_status(),
            'paused': time.time() < self._paused_until,
            'pause_remaining': max(0, self._paused_until - time.time()),
            'max_position_usd': self.max_position_usd,
            'max_daily_loss': self.max_daily_loss
        }


def asyncio_run(coro):
    """Helper to run async from sync context."""
    import asyncio
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        asyncio.run(coro)
