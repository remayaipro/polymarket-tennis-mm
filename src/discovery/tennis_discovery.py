"""
Tennis Market Discovery
Discovers active ATP + WTA tennis markets from Polymarket
"""

import asyncio
import logging
from typing import List, Dict, Optional
import requests


class TennisMarketDiscovery:
    """
    Discovers and monitors tennis markets via Gamma API + Sports WebSocket.
    """
    
    TENNIS_TAG_ID = "864"  # Shared tag for ATP + WTA
    
    def __init__(self, config: dict, logger: logging.Logger):
        self.config = config
        self.logger = logger
        self.gamma_url = config.get('gamma_api_url', 'https://gamma-api.polymarket.com')
        self.sports_ws_url = config.get('sports_ws_url', 'wss://sports-api.polymarket.com/ws')
        
        self._ws = None
        self._ws_connected = False
        self._market_status_cache = {}
        
    async def get_active_tennis_markets(self) -> List[Dict]:
        """
        Get all active tennis markets.
        Filter: tag_id=864 (ATP + WTA) + active=true + closed=false
        """
        try:
            # Get events
            events_url = f"{self.gamma_url}/events"
            params = {
                'tag_id': self.TENNIS_TAG_ID,
                'active': 'true',
                'closed': 'false'
            }
            
            async with asyncio.Lock():
                response = requests.get(events_url, params=params, timeout=10)
                response.raise_for_status()
                events = response.json().get('events', [])
            
            # Get markets for each event
            all_markets = []
            for event in events:
                event_id = event.get('id')
                if not event_id:
                    continue
                    
                markets = await self._get_event_markets(event_id)
                all_markets.extend(markets)
                
            # Filter to trading markets only
            trading_markets = [m for m in all_markets if m.get('end_date_iso') > asyncio.get_event_loop().time()]
            
            self.logger.info(f"Found {len(trading_markets)} active tennis markets")
            return trading_markets
            
        except Exception as e:
            self.logger.error(f"Error fetching tennis markets: {e}")
            return []
            
    async def _get_event_markets(self, event_id: str) -> List[Dict]:
        """Get all markets for a specific event."""
        try:
            markets_url = f"{self.gamma_url}/markets"
            params = {
                'tag_id': self.TENNIS_TAG_ID,
                'event_id': event_id,
                'active': 'true'
            }
            
            response = requests.get(markets_url, params=params, timeout=10)
            response.raise_for_status()
            
            markets = response.json().get('markets', [])
            
            # Add event context
            for m in markets:
                m['event_id'] = event_id
                
            return markets
            
        except Exception as e:
            self.logger.error(f"Error fetching markets for event {event_id}: {e}")
            return []
            
    async def get_market_price_history(self, market_id: str, hours: int = 24) -> List[Dict]:
        """Get price history for backtesting."""
        try:
            url = f"{self.config.get('data_api_url')}/prices-history"
            params = {
                'market': market_id,
                'interval': '1h',
                'start': hours * 3600  # Unix timestamp
            }
            
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            
            return response.json().get('history', [])
            
        except Exception as e:
            self.logger.error(f"Error fetching price history: {e}")
            return []
            
    async def connect_sports_websocket(self):
        """Connect to Sports WebSocket for live match status."""
        try:
            import websockets
            
            async with websockets.connect(self.sports_ws_url) as ws:
                self._ws = ws
                self._ws_connected = True
                self.logger.info("Sports WebSocket connected")
                
                # Subscribe to tennis events
                await ws.send(json.dumps({
                    'type': 'subscribe',
                    'channel': 'sports',
                    'sport': ['atp', 'wta']
                }))
                
                # Listen for updates
                async for message in ws:
                    data = json.loads(message)
                    await self._handle_sports_update(data)
                    
        except Exception as e:
            self.logger.error(f"Sports WS error: {e}")
            self._ws_connected = False
            
    async def _handle_sports_update(self, data: dict):
        """Handle sports WebSocket updates."""
        try:
            if data.get('type') == 'snapshot':
                # Initial state
                for event in data.get('events', []):
                    self._update_event_status(event)
                    
            elif data.get('type') == 'update':
                # Status change
                event = data.get('event', {})
                self._update_event_status(event)
                
        except Exception as e:
            self.logger.error(f"Error handling sports update: {e}")
            
    def _update_event_status(self, event: dict):
        """Update cached event status."""
        event_id = event.get('id')
        status = event.get('status')  # scheduled, inprogress, finished
        
        if event_id:
            self._market_status_cache[event_id] = status
            
    def get_event_status(self, event_id: str) -> Optional[str]:
        """Get cached status for an event."""
        return self._market_status_cache.get(event_id)
        
    def is_tradeable(self, market: dict) -> bool:
        """Check if market is tradeable based on event status."""
        event_id = market.get('event_id')
        status = self.get_event_status(event_id) if event_id else 'scheduled'
        
        if status == 'inprogress' and not self.config.get('allow_in_play_mm', False):
            return False
            
        if status == 'finished':
            return False
            
        return True
