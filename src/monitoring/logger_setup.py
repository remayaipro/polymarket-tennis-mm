"""
Logger Setup
Structured JSON logging + Prometheus-ready metrics
"""

import logging
import json
import sys
from typing import Dict


class LoggerSetup:
    """
    Sets up structured logging with JSON output for log aggregation.
    """
    
    def __init__(self, config: dict):
        self.config = config
        self.logger = self._setup_logging()
        
    def _setup_logging(self) -> logging.Logger:
        """Configure structured logging."""
        logger = logging.getLogger('tennis-mm')
        logger.setLevel(logging.INFO)
        
        # Clear existing handlers
        logger.handlers.clear()
        
        # Console handler with JSON
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        
        return logger
        
    def get_logger(self) -> logging.Logger:
        """Get the configured logger."""
        return self.logger


class JsonFormatter(logging.Formatter):
    """JSON formatter for log aggregation."""
    
    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON."""
        log_data = {
            'timestamp': self.formatTime(record, '%Y-%m-%dT%H:%M:%S.%fZ'),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
        }
        
        # Add extra fields
        if hasattr(record, 'market_id'):
            log_data['market_id'] = record.market_id
        if hasattr(record, 'position'):
            log_data['position'] = record.position
        if hasattr(record, 'delta'):
            log_data['delta'] = record.delta
            
        # Add exception info
        if record.exc_info:
            log_data['exception'] = self.formatException(record.exc_info)
            
        return json.dumps(log_data)


class MetricsExporter:
    """
    Prometheus metrics exporter.
    Collects and exposes metrics for Prometheus scraping.
    """
    
    def __init__(self, port: int = 8000):
        try:
            from prometheus_client import start_http_server, Counter, Gauge, Histogram
            
            self.port = port
            self.start_http_server(port)
            
            # Define metrics
            self.orders_placed = Counter(
                'orders_placed_total',
                'Total orders placed',
                ['side', 'market']
            )
            
            self.orders_filled = Counter(
                'orders_filled_total',
                'Total orders filled',
                ['side', 'market']
            )
            
            self.position_usd = Gauge(
                'position_usd',
                'Current position in USD',
                ['market']
            )
            
            self.net_delta = Gauge(
                'net_delta',
                'Current net delta exposure'
            )
            
            self.daily_pnl = Gauge(
                'daily_pnl',
                'Daily PnL in USD'
            )
            
            self.circuit_breaker_trips = Counter(
                'circuit_breaker_trips_total',
                'Total circuit breaker trips',
                ['breaker']
            )
            
            self.order_latency = Histogram(
                'order_latency_seconds',
                'Order submission latency',
                buckets=[0.1, 0.25, 0.5, 1.0, 2.5, 5.0]
            )
            
            self.logger.info(f"Prometheus metrics server started on port {port}")
            
        except ImportError:
            self.logger.warning("Prometheus client not installed, metrics disabled")
            
    def record_fill(self, market: str, side: str, size: float):
        """Record a filled order."""
        self.orders_filled.labels(side=side, market=market).inc()
        
    def record_order_latency(self, latency: float):
        """Record order submission latency."""
        self.order_latency.observe(latency)
        
    def update_position(self, market: str, position: float):
        """Update position metric."""
        self.position_usd.labels(market=market).set(position)
        
    def update_delta(self, delta: float):
        """Update delta metric."""
        self.net_delta.set(delta)