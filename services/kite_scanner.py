import os
import time
import requests

from services.scan_result import scan_stock_with_price


KITE_QUOTE_URL = "https://api.kite.trade/quote"
MAX_QUOTE_INSTRUMENTS = 500
QUOTE_REQUEST_INTERVAL_SECONDS = 1.05
REQUEST_TIMEOUT = (3, 10)


class KiteAPIError(RuntimeError):
    pass


def _kite_credentials():
    api_key = os.getenv("KITE_API_KEY", "").strip()
    access_token = os.getenv("KITE_ACCESS_TOKEN", "").strip()

    if not api_key or not access_token:
        raise KiteAPIError(
            "Kite credentials are not configured. Set KITE_API_KEY and "
            "KITE_ACCESS_TOKEN in the application's environment."
        )

    return api_key, access_token


def _instrument_key(stock):
    symbol = str(getattr(stock, "symbol", "") or "").strip().upper()
    exchange = str(getattr(stock, "exchange", "NSE") or "NSE").strip().upper()
    return f"{exchange}:{symbol}" if symbol else None


def fetch_kite_prices(stocks):
    api_key, access_token = _kite_credentials()
    instrument_keys = list(dict.fromkeys(
        key for key in (_instrument_key(stock) for stock in stocks) if key
    ))
    prices = {}

    for offset in range(0, len(instrument_keys), MAX_QUOTE_INSTRUMENTS):
        if offset:
            time.sleep(QUOTE_REQUEST_INTERVAL_SECONDS)

        batch = instrument_keys[offset:offset + MAX_QUOTE_INSTRUMENTS]
        params = [("i", key) for key in batch]
        headers = {
            "X-Kite-Version": "3",
            "Authorization": f"token {api_key}:{access_token}"
        }

        try:
            response = requests.get(
                KITE_QUOTE_URL,
                params=params,
                headers=headers,
                timeout=REQUEST_TIMEOUT
            )
        except requests.RequestException as error:
            raise KiteAPIError(f"Kite quote request failed: {error}") from error

        try:
            payload = response.json()
        except ValueError as error:
            raise KiteAPIError(
                f"Kite returned an invalid quote response (HTTP {response.status_code})."
            ) from error

        if not isinstance(payload, dict):
            raise KiteAPIError("Kite returned an invalid quote response.")

        if response.status_code != 200 or payload.get("status") != "success":
            message = payload.get("message") or f"HTTP {response.status_code}"
            raise KiteAPIError(f"Kite quote request failed: {message}")

        quote_data = payload.get("data")
        if not isinstance(quote_data, dict):
            raise KiteAPIError("Kite returned a quote response with no data.")

        for key, quote in quote_data.items():
            if isinstance(quote, dict) and quote.get("last_price") is not None:
                prices[key] = quote["last_price"]

    return prices


def run_kite_scan(stocks):
    prices = fetch_kite_prices(stocks)
    results = {}
    stocks_scanned = 0
    breakouts_found = 0
    not_found = 0
    errors = 0

    for stock in stocks:
        instrument_key = _instrument_key(stock)
        result = scan_stock_with_price(
            stock,
            prices.get(instrument_key) if instrument_key else None
        )
        results[stock.id] = result

        if result.get("current_price") is not None:
            stocks_scanned += 1

        if result.get("status") == "YES":
            breakouts_found += 1
        elif result.get("status") == "NOT FOUND":
            not_found += 1
        elif result.get("status") == "ERROR":
            errors += 1

    return {
        "results": results,
        "stocks_scanned": stocks_scanned,
        "breakouts_found": breakouts_found,
        "not_found": not_found,
        "errors": errors
    }
