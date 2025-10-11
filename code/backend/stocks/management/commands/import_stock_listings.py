# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
Management command to download and import stock listings from NASDAQ and NYSE.
"""
import os
import csv
import requests
from django.core.management.base import BaseCommand
from django.conf import settings
from stocks.models import Stock


class Command(BaseCommand):
    help = 'Download NASDAQ and NYSE stock listings and save to DATA_DIR'

    # Data sources
    NASDAQ_URL = 'https://datahub.io/core/nasdaq-listings/_r/-/data/nasdaq-listed-symbols.csv'
    NYSE_URL = 'https://datahub.io/core/nyse-other-listings/_r/-/data/nyse-listed.csv'


    def handle(self, *args, **options):
        """
        Execute the management command.

        Downloads NASDAQ and NYSE stock listings from remote sources
        and saves them to the data directory.

        Args:
            *args: Variable length argument list
            **options: Arbitrary keyword arguments
        """
        self.stdout.write('Starting stock listings download...')

        # Ensure data directory exists
        os.makedirs(settings.DATA_DIR, exist_ok=True)

        # Download NASDAQ listings
        nasdaq_file = os.path.join(settings.DATA_DIR, 'nasdaq-listed-symbols.csv')
        self.download_file(self.NASDAQ_URL, nasdaq_file, 'NASDAQ')

        # Download NYSE listings
        nyse_file = os.path.join(settings.DATA_DIR, 'nyse-listed.csv')
        self.download_file(self.NYSE_URL, nyse_file, 'NYSE')

        self.stdout.write(self.style.SUCCESS('Download completed'))
        self.stdout.write(f'Files saved to: {settings.DATA_DIR}')

        # Import CSV files into database
        self.stdout.write('\nImporting stocks into database...')
        self.import_csv_to_database(nasdaq_file, 'NASDAQ')
        self.import_csv_to_database(nyse_file, 'NYSE')

        total_count = Stock.objects.count()
        self.stdout.write(self.style.SUCCESS(f'Import completed. Total stocks: {total_count}'))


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

            self.stdout.write(self.style.SUCCESS(f'{exchange_name} downloaded: {destination}'))

        except requests.exceptions.RequestException as e:
            self.stdout.write(self.style.ERROR(f'Error downloading {exchange_name}: {e}'))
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
            self.stdout.write(self.style.ERROR(f'CSV file not found: {csv_file}'))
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

            self.stdout.write(
                f'{exchange_name}: {imported_count} imported, {updated_count} updated'
            )
            return imported_count

        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error importing {exchange_name}: {e}'))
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
