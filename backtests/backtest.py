#!/usr/bin/env python3
"""
Backtest Framework for Tennis Market-Maker Bot
Replay historical data with hypothetical fills
"""

import argparse
import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import List, Dict
import pandas as pd
import numpy as np


class BacktestEngine:
    """
    Replay engine for backtesting the MM strategy.
    """
    
    def __init__(self, config: dict):
        self.config = config
        self.logger = logging.getLogger('backtest')
        
        # State tracking
        self.positions = {}
        self.cash = 0
        self.fills = []
        self.metrics = {
            'sharpe': 0,
            'max_drawdown': 0,
            'total_pnl': 0,
            'num_trades': 0,
            'time_flat_pct': 0
        }
        
    async def run(self, market_data: List[Dict]):
        """
        Run backtest on historical market data.
        
        Args:
            market_data: List of {timestamp, market_id, yes_price, no_price, volume}
        """
        self.logger.info(f"Starting backtest with {len(market_data)} data points")
        
        # Group by market
        markets = self._group_by_market(market_data)
        
        # Process each market
        for market_id, prices in markets.items():
            await self._simulate_market(market_id, prices)
            
        # Calculate metrics
        self._calculate_metrics()
        
        return self.metrics
        
    def _group_by_market(self, data: List[Dict]) -> Dict[str, List]:
        """Group price data by market."""
        markets = {}
        for d in data:
            market_id = d.get('market_id')
            if market_id:
                if market_id not in markets:
                    markets[market_id] = []
                markets[market_id].append(d)
        return markets
        
    async def _simulate_market(self, market_id: str, prices: List[Dict]):
        """Simulate market-making for one market."""
        if len(prices) < 2:
            return
            
        # Current state
        inventory = 0
        quotes_active = 0
        flat_time = 0
        total_time = len(prices)
        
        for i, price_point in enumerate(prices):
            timestamp = price_point.get('timestamp')
            yes_price = price_point.get('yes_price', 0.5)
            no_price = price_point.get('no_price', 0.5)
            
            # Midpoint
            midpoint = (yes_price + no_price) / 2
            
            # Generate quote (simulate strategy)
            spread = self.config.get('spread_bps', 50) / 10000
            bid = midpoint - spread / 2
            ask = midpoint + spread / 2
            
            # Simulate fills
            # If price crosses our quote, fill with probability
            if yes_price <= bid and np.random.random() < 0.3:
                # Filled bid (bought YES)
                size = self.config.get('min_size', 0.1)
                cost = size * bid
                inventory += size
                self.cash -= cost
                self.fills.append({
                    'market_id': market_id,
                    'side': 'buy',
                    'size': size,
                    'price': bid,
                    'timestamp': timestamp
                })
                
            if yes_price >= ask and np.random.random() < 0.3:
                # Filled ask (sold YES)
                size = self.config.get('min_size', 0.1)
                proceeds = size * ask
                inventory -= size
                self.cash += proceeds
                self.fills.append({
                    'market_id': market_id,
                    'side': 'sell',
                    'size': size,
                    'price': ask,
                    'timestamp': timestamp
                })
                
            # Track flat time
            if abs(inventory) < 0.01:
                flat_time += 1
                
        # Final PnL for market
        if inventory != 0:
            final_price = prices[-1].get('yes_price', 0.5)
            self.cash += inventory * final_price
            self.metrics['total_pnl'] += inventory * final_price
            
        self.metrics['num_trades'] += len(self.fills)
        self.metrics['time_flat_pct'] = flat_time / total_time if total_time > 0 else 0
        
    def _calculate_metrics(self):
        """Calculate performance metrics."""
        if not self.fills:
            return
            
        # Convert fills to PnL series
        pnl_series = []
        running_pnl = 0
        for fill in self.fills:
            if fill['side'] == 'buy':
                running_pnl -= fill['price'] * fill['size']
            else:
                running_pnl += fill['price'] * fill['size']
            pnl_series.append(running_pnl)
            
        # Sharpe ratio (annualized)
        if len(pnl_series) > 1:
            returns = np.diff(pnl_series)
            self.metrics['sharpe'] = np.mean(returns) / np.std(returns) * np.sqrt(252 * 24) if np.std(returns) > 0 else 0
            
        # Max drawdown
        peak = 0
        max_dd = 0
        for pnl in pnl_series:
            if pnl > peak:
                peak = pnl
            dd = peak - pnl
            if dd > max_dd:
                max_dd = dd
        self.metrics['max_drawdown'] = max_dd
        
    def get_results(self) -> Dict:
        """Get backtest results."""
        return {
            'total_pnl': self.metrics['total_pnl'],
            'num_trades': self.metrics['num_trades'],
            'sharpe_ratio': self.metrics['sharpe'],
            'max_drawdown': self.metrics['max_drawdown'],
            'time_flat_pct': self.metrics['time_flat_pct'],
            'revenue_from_rebates': len(self.fills) * 0.001  # Estimate
        }


async def fetch_historical_data(
    data_api_url: str,
    market_id: str,
    hours: int = 24
) -> List[Dict]:
    """
    Fetch historical price data from Polymarket Data API.
    """
    try:
        import requests
        
        url = f"{data_api_url}/prices-history"
        params = {
            'market': market_id,
            'interval': '1h',
            'start': hours * 3600
        }
        
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        
        data = response.json()
        return data.get('history', [])
        
    except Exception as e:
        print(f"Error fetching data: {e}")
        return []


async def main():
    """Main entry point."""
    import os
    
    # Parse arguments
    parser = argparse.ArgumentParser(description='Backtest Tennis MM Bot')
    parser.add_argument('--market-id', type=str, help='Market ID to backtest')
    parser.add_argument('--hours', type=int, default=24, help='Hours of data')
    parser.add_argument('--spread-bps', type=int, default=50, help='Spread in bps')
    parser.add_argument('--min-size', type=float, default=0.1, help='Min order size')
    
    args = parser.parse_args()
    
    config = {
        'spread_bps': args.spread_bps,
        'min_size': args.min_size
    }
    
    # Initialize engine
    engine = BacktestEngine(config)
    
    # Fetch data or use demo
    if args.market_id:
        print(f"Fetching {args.hours}h of data for {args.market_id}...")
        data = await fetch_historical_data(
            'https://data-api.polymarket.com',
            args.market_id,
            args.hours
        )
    else:
        # Generate demo data
        print("Using demo data...")
        data = generate_demo_data(100)
        
    # Run backtest
    results = await engine.run(data)
    
    # Print results
    print("\n=== Backtest Results ===")
    print(f"Total PnL: ${results['total_pnl']:.2f}")
    print(f"Number of Trades: {results['num_trades']}")
    print(f"Sharpe Ratio: {results['sharpe_ratio']:.2f}")
    print(f"Max Drawdown: ${results['max_drawdown']:.2f}")
    print(f"Time Flat: {results['time_flat_pct']:.1%}")
    print(f"Est. Rebate Revenue: ${results['revenue_from_rebates']:.2f}")


def generate_demo_data(num_points: int) -> List[Dict]:
    """Generate demo price data for testing."""
    import random
    
    data = []
    base_price = 0.5
    
    for i in range(num_points):
        # Random walk
        change = random.gauss(0, 0.02)
        base_price = max(0.01, min(0.99, base_price + change))
        
        data.append({
            'market_id': 'demo_tennis_match',
            'timestamp': i,
            'yes_price': base_price,
            'no_price': 1 - base_price,
            'volume': random.randint(1000, 10000)
        })
        
    return data


if __name__ == '__main__':
    asyncio.run(main())