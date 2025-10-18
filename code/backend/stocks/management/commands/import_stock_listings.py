# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to download and import stock listings from NASDAQ and NYSE.
"""
import os
import csv
import logging
import requests
from django.core.management.base import BaseCommand
from django.conf import settings
from django.db.models.functions import Length
from stocks.models import Stock

logger = logging.getLogger('stocks')


class Command(BaseCommand):
    help = 'Download NASDAQ and NYSE stock listings and save to DATA_DIR'

    # Data sources
    NASDAQ_URL = 'https://datahub.io/core/nasdaq-listings/_r/-/data/nasdaq-listed-symbols.csv'
    NYSE_URL = 'https://datahub.io/core/nyse-other-listings/_r/-/data/nyse-listed.csv'

    # Ticker filtering configuration
    MIN_TICKER_LENGTH = 2

    BLACKLIST = {
        'AGO', 'ALL', 'AM', 'AN', 'ARE', 'AS', 'BE', 'BRO', 'BULL', 'BY', 'DAY', 'DD', 'EOD', 'FOR', 'GO', 'HAS', 'HE', 'HIT', 'HOPE',
        'IT', 'MAN', 'MOVE', 'NEXT', 'NO', 'NOW', 'ON', 'OP', 'OPEN', 'OR', 'OUT', 'PLAY', 'PM', 'POST', 'PUMP', 'REAL', 'RUN',
        'SEE', 'SO', 'TOP', 'TV', 'UP', 'WAY', 'WELL', 'WTF', 'WWW', 'YOU'
    }

    # Primary stocks (commodities, crypto, ETFs)
    ADDITIONAL_TICKERS = [
        # Commodities
        {'symbol': 'GOLD', 'name': 'Gold Commodity', 'exchange': 'OTHER'},
        {'symbol': 'SILVER', 'name': 'Silver Commodity', 'exchange': 'OTHER'},
        {'symbol': 'OIL', 'name': 'Oil Commodity', 'exchange': 'OTHER'},

        # Cryptocurrencies
        {'symbol': 'BITCOIN', 'name': 'Bitcoin Cryptocurrency', 'exchange': 'OTHER'},
        {'symbol': 'ETHEREUM', 'name': 'Ethereum Cryptocurrency', 'exchange': 'OTHER'},
        {'symbol': 'XRP', 'name': 'Ripple Cryptocurrency', 'exchange': 'OTHER'},
        {'symbol': 'DOGE', 'name': 'Dogecoin Cryptocurrency', 'exchange': 'OTHER'},
        {'symbol': 'SOL', 'name': 'Solana Cryptocurrency', 'exchange': 'OTHER'},
        {'symbol': 'ADA', 'name': 'Cardano Cryptocurrency', 'exchange': 'OTHER'},
        {'symbol': 'AVAX', 'name': 'Avalanche Cryptocurrency', 'exchange': 'OTHER'},
        {'symbol': 'BNB', 'name': 'Binance Coin Cryptocurrency', 'exchange': 'OTHER'},
        {'symbol': 'USDT', 'name': 'Tether Stablecoin', 'exchange': 'OTHER'},
        {'symbol': 'USDC', 'name': 'USD Coin Stablecoin', 'exchange': 'OTHER'},

        # Index ETFs (primary)
        {'symbol': 'SPY', 'name': 'SPDR S&P 500 ETF Trust', 'exchange': 'OTHER'},
        {'symbol': 'QQQ', 'name': 'Invesco QQQ Trust', 'exchange': 'OTHER'},
        {'symbol': 'DIA', 'name': 'SPDR Dow Jones Industrial Average ETF', 'exchange': 'OTHER'},
        {'symbol': 'IWM', 'name': 'iShares Russell 2000 ETF', 'exchange': 'OTHER'},

        # Sector ETFs
        {'symbol': 'XLF', 'name': 'Financial Select Sector SPDR Fund', 'exchange': 'OTHER'},
        {'symbol': 'XLE', 'name': 'Energy Select Sector SPDR Fund', 'exchange': 'OTHER'},
        {'symbol': 'XLK', 'name': 'Technology Select Sector SPDR Fund', 'exchange': 'OTHER'},
        {'symbol': 'SMH', 'name': 'VanEck Semiconductor ETF', 'exchange': 'OTHER'},
        {'symbol': 'ARKK', 'name': 'ARK Innovation ETF', 'exchange': 'OTHER'},

        # Treasury/Bonds
        {'symbol': 'TLT', 'name': 'iShares 20+ Year Treasury Bond ETF', 'exchange': 'OTHER'},
        {'symbol': 'SHY', 'name': 'iShares 1-3 Year Treasury Bond ETF', 'exchange': 'OTHER'},

        # Volatility
        {'symbol': 'UVXY', 'name': 'ProShares Ultra VIX Short-Term Futures ETF', 'exchange': 'OTHER'}
    ]

    # Aliases pointing to primary stocks
    ALIASES = [
        # Commodity aliases
        {'symbol': 'GLD', 'name': 'SPDR Gold Trust ETF', 'alias_for': 'GOLD'},
        {'symbol': 'SLV', 'name': 'iShares Silver Trust ETF', 'alias_for': 'SILVER'},
        {'symbol': 'USO', 'name': 'United States Oil Fund ETF', 'alias_for': 'OIL'},
        {'symbol': 'WTI', 'name': 'West Texas Intermediate', 'alias_for': 'OIL'},
        {'symbol': 'BRENT', 'name': 'Brent Crude Oil', 'alias_for': 'OIL'},

        # Crypto aliases
        {'symbol': 'BTC', 'name': 'Bitcoin Alias', 'alias_for': 'BITCOIN'},
        {'symbol': 'ETH', 'name': 'Ethereum Alias', 'alias_for': 'ETHEREUM'},

        # Index ETF aliases
        {'symbol': 'VOO', 'name': 'Vanguard S&P 500 ETF', 'alias_for': 'SPY'},

        # Leveraged ETF aliases (3x leverage on underlying)
        {'symbol': 'TQQQ', 'name': 'ProShares UltraPro QQQ (3x)', 'alias_for': 'QQQ'},
        {'symbol': 'SQQQ', 'name': 'ProShares UltraPro Short QQQ (3x inverse)', 'alias_for': 'QQQ'},
        {'symbol': 'SPXL', 'name': 'Direxion Daily S&P 500 Bull 3x', 'alias_for': 'SPY'},
        {'symbol': 'SPXS', 'name': 'Direxion Daily S&P 500 Bear 3x (inverse)', 'alias_for': 'SPY'},
        {'symbol': 'SOXL', 'name': 'Direxion Daily Semiconductor Bull 3x', 'alias_for': 'SMH'},
        {'symbol': 'SOXS', 'name': 'Direxion Daily Semiconductor Bear 3x (inverse)', 'alias_for': 'SMH'},
        {'symbol': 'SOXX', 'name': 'iShares Semiconductor ETF', 'alias_for': 'SMH'},
    ]


    def handle(self, *args, **options):
        """
        Execute the management command.

        Downloads NASDAQ and NYSE stock listings from remote sources
        and saves them to the data directory.

        Args:
            *args: Variable length argument list
            **options: Arbitrary keyword arguments
        """
        self.import_stock_listings()

        # Delete stocks with symbols shorter than MIN_TICKER_LENGTH
        deleted_count = Stock.objects.annotate(symbol_length=Length('symbol')).filter(
            symbol_length__lt=self.MIN_TICKER_LENGTH
        ).delete()[0]
        logger.info(f'Deleted {deleted_count} stocks with symbols < {self.MIN_TICKER_LENGTH} characters')

        # Delete stocks in BLACKLIST
        blacklist_deleted = Stock.objects.filter(symbol__in=self.BLACKLIST).delete()[0]
        logger.info(f'Deleted {blacklist_deleted} blacklisted stocks')

        # Import additional tickers and aliases
        self.import_additional_tickers_and_aliases()


    def import_additional_tickers_and_aliases(self):
        """
        Import additional tickers (commodities, crypto) and their aliases.

        Creates Stock entries for ADDITIONAL_TICKERS with filter_type='W'
        and ALIASES pointing to primary stocks.
        """
        logger.info('Importing additional tickers and aliases...')

        created_count = 0
        updated_count = 0

        # Create additional tickers (commodities, crypto)
        for ticker_data in self.ADDITIONAL_TICKERS:
            stock, created = Stock.objects.update_or_create(
                symbol=ticker_data['symbol'],
                defaults={
                    'name': ticker_data['name'],
                    'exchange': ticker_data['exchange'],
                    'filter_type': 'W',  # Whitelist
                }
            )
            if created:
                created_count += 1
                logger.info(f'Created additional ticker: {stock.symbol}')
            else:
                updated_count += 1

        # Create aliases
        for alias_data in self.ALIASES:
            # Get the primary stock
            primary_stock = Stock.objects.filter(symbol=alias_data['alias_for']).first()
            if not primary_stock:
                logger.warning(f'Primary stock {alias_data["alias_for"]} not found for alias {alias_data["symbol"]}, skipping')
                continue

            alias_stock, created = Stock.objects.update_or_create(
                symbol=alias_data['symbol'],
                defaults={
                    'name': alias_data['name'],
                    'exchange': 'OTHER',
                    'alias_for': primary_stock,
                    'filter_type': 'W',  # Whitelist
                }
            )
            if created:
                created_count += 1
                logger.info(f'Created alias: {alias_stock.symbol} -> {primary_stock.symbol}')
            else:
                updated_count += 1

        logger.info(f'Additional tickers and aliases: {created_count} created, {updated_count} updated')


    def import_stock_listings(self):
        """
        Download and import NASDAQ and NYSE stock listings.

        Downloads CSV files from remote sources and imports them into the database.
        """
        logger.info('Starting stock listings download...')
        
        # Ensure data directory exists
        os.makedirs(settings.DATA_DIR, exist_ok=True)

        # Download NASDAQ listings
        nasdaq_file = os.path.join(settings.DATA_DIR, 'nasdaq-listed-symbols.csv')
        self.download_file(self.NASDAQ_URL, nasdaq_file, 'NASDAQ')

        # Download NYSE listings
        nyse_file = os.path.join(settings.DATA_DIR, 'nyse-listed.csv')
        self.download_file(self.NYSE_URL, nyse_file, 'NYSE')

        logger.info('Download completed')
        logger.info(f'Files saved to: {settings.DATA_DIR}')

        # Import CSV files into database
        logger.info('Importing stocks into database...')
        self.import_csv_to_database(nasdaq_file, 'NASDAQ')
        self.import_csv_to_database(nyse_file, 'NYSE')

        total_count = Stock.objects.count()
        logger.info(f'Import completed. Total stocks: {total_count}')


    def download_file(self, url, destination, exchange_name):
        """
        Download a CSV file from URL and save to destination.

        Args:
            url: Source URL for the CSV file
            destination: Local file path where file will be saved
            exchange_name: Name of the exchange for logging purposes

        Raises:
            requests.exceptions.RequestException: If download fails
        """
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()

            with open(destination, 'wb') as f:
                f.write(response.content)

            logger.info(f'{exchange_name} downloaded: {destination}')

        except requests.exceptions.RequestException as e:
            logger.error(f'Error downloading {exchange_name}: {e}')
            raise


    def import_csv_to_database(self, csv_file, exchange_name):
        """
        Parse CSV file and import stocks into database.

        Args:
            csv_file: Path to CSV file
            exchange_name: NASDAQ or NYSE for stock exchange identification

        Returns:
            Number of stocks imported
        """
        if not os.path.exists(csv_file):
            logger.error(f'CSV file not found: {csv_file}')
            return 0

        imported_count = 0
        updated_count = 0

        try:
            with open(csv_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)

                for row in reader:
                    # Extract symbol and name based on exchange format
                    if exchange_name == 'NASDAQ':
                        symbol = row.get('Symbol', '').strip()
                        security_name = row.get('Security Name', '').strip()
                        company_name = row.get('Company Name', '').strip()
                        etf_flag = row.get('ETF', '').strip()

                        # Skip ETFs
                        if etf_flag == 'Y':
                            continue

                        # Only accept ordinary shares and common stock, exclude ADS
                        security_lower = security_name.lower()
                        if 'depositary' in security_lower or 'adr' in security_lower or 'ads' in security_lower:
                            continue
                        if not ('common stock' in security_lower or 'ordinary shares' in security_lower):
                            continue

                        name = self.clean_stock_name(security_name)

                    else:  # NYSE
                        symbol = row.get('ACT Symbol', '').strip()
                        company_name = row.get('Company Name', '').strip()

                        # Only accept common stock and ordinary shares, exclude ADS
                        company_lower = company_name.lower()
                        if 'depositary' in company_lower or 'adr' in company_lower or 'ads' in company_lower:
                            continue
                        if not ('common stock' in company_lower or 'ordinary shares' in company_lower):
                            continue

                        name = self.clean_stock_name(company_name)

                    # Skip empty rows
                    if not symbol or not name:
                        continue

                    # Skip symbols with dots (e.g., AAM.U, ABR.D)
                    if '.' in symbol:
                        continue

                    # Create or update stock
                    stock, created = Stock.objects.update_or_create(
                        symbol=symbol,
                        defaults={
                            'name': name,
                            'exchange': exchange_name,
                        }
                    )

                    if created:
                        imported_count += 1
                    else:
                        updated_count += 1

            logger.info(f'{exchange_name}: {imported_count} imported, {updated_count} updated')
            return imported_count

        except Exception as e:
            logger.error(f'Error importing {exchange_name}: {e}')
            raise


    def clean_stock_name(self, name):
        """
        Clean stock name by removing common suffixes.

        Removes 'Common Stock', 'Ordinary Shares', 'Class A/B' and their variants
        with different separators (space, comma-space, dash).

        Args:
            name: Original stock name

        Returns:
            Cleaned stock name
        """
        import re

        # Patterns to remove (case insensitive)
        # Remove Common Stock and everything after it
        # Remove Ordinary Shares and everything after it
        patterns = [
            r'\s+Common Stock.*$',
            r',\s*Common Stock.*$',
            r'\s*,\s*Common Stock.*$',
            r'\s+-\s+Common Stock.*$',
            r'\s+Ordinary Shares.*$',
            r',\s*Ordinary Shares.*$',
            r'\s*,\s*Ordinary Shares.*$',
            r'\s+-\s+Ordinary Shares.*$',
            r'\s+-\s+Class\s+[A-Z].*$',
            r',\s*Class\s+[A-Z].*$',
            r'\s*,\s*Class\s+[A-Z].*$',
            r'\s+Class\s+[A-Z].*$',
            r'\s*\(REIT\)$',
            r'\s*\(New\)$',
            r'\s*\(NEW\)$',
            r'\s*\(new\)$',
        ]

        cleaned = name
        for pattern in patterns:
            cleaned = re.sub(pattern, '', cleaned, flags=re.IGNORECASE)

        # Remove trailing dash or comma with optional spaces (only at the end)
        cleaned = re.sub(r'\s*[-,]\s*$', '', cleaned)

        return cleaned.strip()
