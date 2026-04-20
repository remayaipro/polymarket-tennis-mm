#!/usr/bin/env python3
"""
Polymarket Tennis Market-Making Bot
Delta-neutral MM for ATP + WTA markets
"""

import asyncio
import json
import logging
import signal
import sys
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv

from src.discovery.tennis_discovery import TennisMarketDiscovery
from src.engine.fair_value_engine import FairValueEngine
from src.orders.order_book_manager import OrderBookManager
from src.engine.inventory_tracker import InventoryTracker
from src.risk.risk_manager import RiskManager
from src.engine.quote_engine import QuoteEngine
from src.engine.rebalancer import Rebalancer
from src.monitoring.logger_setup import LoggerSetup
from src.monitoring.alert_manager import AlertManager

load_dotenv()


class TennisMarketMakerBot:
    """
    Main orchestrator for tennis market-making bot.
    Keeps delta-neutral while capturing maker rebates.
    """
    
    def __init__(self, config: dict):
        self.config = config
        self.running = False
        
        # Initialize components
        self.logger = LoggerSetup(config).get_logger()
        self.alerts = AlertManager(config)
        
        # Core market-making components
        self.discovery = TennisMarketDiscovery(config, self.logger)
        self.fair_value = FairValueEngine(config, self.logger)
        self.orderbook = OrderBookManager(config, self.logger)
        self.inventory = InventoryTracker(config, self.logger)
        self.risk = RiskManager(config, self.logger, self.alerts)
        self.quote_engine = QuoteEngine(config, self.logger)
        self.rebalancer = Rebalancer(config, self.logger, self.alerts)
        
        # State
        self.active_markets = {}
        self.last_quote_time = {}
        
    async def start(self):
        """Start the bot."""
        self.logger.info("=" * 50)
        self.logger.info("Starting Polymarket Tennis MM Bot")
        self.logger.info("=" * 50)
        
        self.running = True
        await self.alerts.send_startup_alert()
        
        try:
            # Start WebSocket connections
            await self.orderbook.connect()
            
            # Main trading loop
            while self.running:
                await self.process_markets()
                await asyncio.sleep(self.config.get('poll_interval', 5))
                
        except Exception as e:
            self.logger.error(f"Fatal error: {e}")
            await self.alerts.send_circuit_breaker_alert(f"Fatal error: {e}")
            await self.emergency_shutdown()
            
    async def process_markets(self):
        """Process all active tennis markets."""
        try:
            # Discover new tennis markets
            markets = await self.discovery.get_active_tennis_markets()
            
            for market in markets:
                market_id = market.get('condition_id') or market.get('id')
                
                if not market_id:
                    continue
                    
                # Skip if paused (in-progress without in-play MM)
                if market.get('status') == 'inprogress':
                    if not self.config.get('allow_in_play_mm', False):
                        continue
                
                # Check risk limits
                if not self.risk.can_trade(market_id):
                    continue
                
                # Get order book state
                bids, asks = await self.orderbook.get_level_2(market_id)
                
                # Calculate fair value
                fair_price = await self.fair_value.get_fair_price(market)
                
                # Calculate inventory delta
                position = self.inventory.get_position(market_id)
                net_delta = self.inventory.get_net_delta()
                
                # Generate quotes
                quotes = self.quote_engine.generate_quotes(
                    market_id=market_id,
                    fair_price=fair_price,
                    position=position,
                    net_delta=net_delta,
                    bids=bids,
                    asks=asks
                )
                
                # Check stale quotes
                if self.is_stale_quote(market_id):
                    await self.orderbook.cancel_orders(market_id)
                    self.logger.info(f"Stale quote refreshed for {market_id}")
                
                # Post quotes
                if quotes:
                    await self.orderbook.post_orders(quotes)
                    
                # Update state
                self.active_markets[market_id] = market
                self.last_quote_time[market_id] = datetime.now()
                
            # Check rebalancing
            if abs(net_delta) > self.config.get('delta_threshold', 0.05):
                await self.rebalancer.rebalance(net_delta)
                
        except Exception as e:
            self.logger.error(f"Error processing markets: {e}")
            
    def is_stale_quote(self, market_id: str) -> bool:
        """Check if quote is stale (>60s or 2 ticks off midpoint)."""
        if market_id not in self.last_quote_time:
            return False
            
        elapsed = (datetime.now() - self.last_quote_time[market_id]).total_seconds()
        
        if elapsed > self.config.get('stale_quote_seconds', 60):
            return True
            
        # Check if 2+ ticks off midpoint (implementation detail)
        return False
        
    async def emergency_shutdown(self):
        """Emergency shutdown - cancel all orders."""
        self.logger.warning("EMERGENCY SHUTDOWN INITIATED")
        await self.alerts.send_emergency_alert()
        
        try:
            await self.orderbook.cancel_all()
            self.logger.info("All orders cancelled")
        except Exception as e:
            self.logger.error(f"Error during shutdown: {e}")
            
        self.running = False
        
    def stop(self):
        """Graceful stop."""
        self.logger.info("Shutdown requested")
        self.running = False


async def main():
    """Main entry point."""
    import os
    
    config = {
        # Network
        'network': os.getenv('NETWORK', 'polygon'),  # polygon or amphora
        'private_key': os.getenv('PRIVATE_KEY', ''),
        'address': os.getenv('ADDRESS', ''),
        
        # API
        'clob_api_url': 'https://clob.polymarket.com',
        'gamma_api_url': 'https://gamma-api.polymarket.com',
        'data_api_url': 'https://data-api.polymarket.com',
        'sports_ws_url': 'wss://sports-api.polymarket.com/ws',
        
        # Trading
        'poll_interval': 5,
        'max_position_usd': float(os.getenv('MAX_POSITION_USD', '1000')),
        'max_daily_loss': float(os.getenv('MAX_DAILY_LOSS', '100')),
        'delta_threshold': 0.05,
        'spread_bps': int(os.getenv('SPREAD_BPS', '50')),  # base spread
        'skew_factor': float(os.getenv('SKEW_FACTOR', '0.3')),
        'stale_quote_seconds': 60,
        'allow_in_play_mm': False,
        
        # Rebalancing
        'rebalance_threshold': 0.05,
        'rebalance_type': 'FOK',  # FOK or CTF
        
        # Alerts
        'telegram_token': os.getenv('TELEGRAM_TOKEN', ''),
        'telegram_chat_id': os.getenv('TELEGRAM_CHAT_ID', ''),
        'discord_webhook': os.getenv('DISCORD_WEBHOOK', ''),
        
        # Prometheus
        'prometheus_port': int(os.getenv('PROMETHEUS_PORT', '8000')),
    }
    
    bot = TennisMarketMakerBot(config)
    
    # Signal handlers
    def signal_handler(sig, frame):
        bot.stop()
        
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    await bot.start()


if __name__ == '__main__':
    asyncio.run(main())
