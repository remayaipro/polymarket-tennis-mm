"""
Alert Manager
Telegram and Discord notifications
"""

import asyncio
import logging
from typing import Optional


class AlertManager:
    """
    Sends alerts via Telegram and Discord.
    """
    
    def __init__(self, config: dict):
        self.config = config
        self.logger = logging.getLogger('tennis-mm-alerts')
        
        # Telegram config
        self.telegram_token = config.get('telegram_token', '')
        self.telegram_chat_id = config.get('telegram_chat_id', '')
        
        # Discord config
        self.discord_webhook = config.get('discord_webhook', '')
        
    async def send_telegram_message(self, message: str):
        """Send message via Telegram."""
        if not self.telegram_token or not self.telegram_chat_id:
            return
            
        try:
            import aiohttp
            
            url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            data = {
                'chat_id': self.telegram_chat_id,
                'text': message,
                'parse_mode': 'Markdown'
            }
            
            async with aiohttp.ClientSession() as session:
                await session.post(url, json=data)
                
        except Exception as e:
            self.logger.error(f"Telegram error: {e}")
            
    async def send_discord_message(self, message: str, color: int = 0x00FF00):
        """Send message via Discord webhook."""
        if not self.discord_webhook:
            return
            
        try:
            import aiohttp
            
            import datetime
            data = {
                'embeds': [{
                    'title': 'Tennis MM Alert',
                    'description': message,
                    'color': color,
                    'timestamp': datetime.datetime.now().isoformat()
                }]
            }
            
            async with aiohttp.ClientSession() as session:
                await session.post(self.discord_webhook, json=data)
                
        except Exception as e:
            self.logger.error(f"Discord error: {e}")
            
    async def send_startup_alert(self):
        """Send startup notification."""
        message = "🤖 *Tennis MM Bot Started*"
        await asyncio.gather(
            self.send_telegram_message(message),
            self.send_discord_message(message)
        )
        
    async def send_shutdown_alert(self):
        """Send shutdown notification."""
        message = "⏹️ *Tennis MM Bot Stopped*"
        await asyncio.gather(
            self.send_telegram_message(message),
            self.send_discord_message(message, color=0xFF0000)
        )
        
    async def send_circuit_breaker_alert(self, reason: str):
        """Send circuit breaker alert."""
        message = f"🛑 *CIRCUIT BREAKER TRIPPED*\n{reason}"
        await asyncio.gather(
            self.send_telegram_message(message),
            self.send_discord_message(message, color=0xFF0000)
        )
        
    async def send_emergency_alert(self):
        """Send emergency shutdown alert."""
        message = "🚨 *EMERGENCY SHUTDOWN*\nAll positions closed"
        await asyncio.gather(
            self.send_telegram_message(message),
            self.send_discord_message(message, color=0xFF0000)
        )
        
    async def send_rebalance_alert(self, delta: float):
        """Send rebalance alert."""
        message = f"⚖️ *Rebalancing*\nDelta: {delta:.4f}"
        await self.send_telegram_message(message)
        
    async def send_error_alert(self, error: str):
        """Send error alert."""
        message = f"❌ *Error*\n{error}"
        await asyncio.gather(
            self.send_telegram_message(message),
            self.send_discord_message(message, color=0xFF6600)
        )
        
    async def send_daily_summary(self, pnl: float, num_trades: int, delta: float):
        """Send daily summary."""
        emoji = "🟢" if pnl >= 0 else "🔴"
        message = f"{emoji} *Daily Summary*\nPnL: ${pnl:.2f}\nTrades: {num_trades}\nDelta: {delta:.4f}"
        await self.send_telegram_message(message)