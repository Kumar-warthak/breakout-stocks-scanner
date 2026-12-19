import binascii
import os
import threading
import time
from datetime import datetime, time as datetime_time, timedelta, timezone

import pyotp
import requests
from growwapi import GrowwAPI
from growwapi.groww.exceptions import BaseGrowwException

from services.scan_result import scan_stock_with_price


MAX_LTP_INSTRUMENTS = 50
LTP_REQUEST_INTERVAL_SECONDS = 0.11
INDIA_TIMEZONE = timezone(timedelta(hours=5, minutes=30))

_client_lock = threading.Lock()
_cached_client = None
_cached_client_expiry = None


class GrowwAPIError(RuntimeError):
    pass


def _groww_client():
    global _cached_client, _cached_client_expiry

    auth_mode = os.getenv("GROWW_AUTH_MODE", "api_key_secret").strip().lower()
    api_key = os.getenv("GROWW_API_KEY", "").strip()
    if not api_key:
        raise GrowwAPIError(
            "Groww API key is not configured. Set GROWW_API_KEY in the "
            "application's environment."
        )

    totp_secret = os.getenv("GROWW_TOTP_SECRET", "").strip()
    api_secret = os.getenv("GROWW_API_SECRET", "").strip()
    if auth_mode == "api_key_secret" and not api_secret:
        raise GrowwAPIError(
            "Groww API secret is not configured. Set GROWW_API_SECRET in the "
            "application's environment."
        )
    if auth_mode == "totp" and not totp_secret:
        raise GrowwAPIError(
            "Groww TOTP secret is not configured. Set GROWW_TOTP_SECRET in "
            "the application's environment."
        )
    if auth_mode not in {"api_key_secret", "totp"}:
        raise GrowwAPIError(
            "Unsupported GROWW_AUTH_MODE. Choose 'api_key_secret' or 'totp'."
        )

    with _client_lock:
        now = datetime.now(INDIA_TIMEZONE)
        if _cached_client is not None and now < _cached_client_expiry:
            return _cached_client

        expires_at = datetime.combine(
            now.date(),
            datetime_time(hour=6),
            tzinfo=INDIA_TIMEZONE
        )
        if now >= expires_at:
            expires_at += timedelta(days=1)

        try:
            if auth_mode == "api_key_secret":
                access_token = GrowwAPI.get_access_token(
                    api_key=api_key,
                    secret=api_secret
                )
            else:
                totp = pyotp.TOTP(totp_secret).now()
                access_token = GrowwAPI.get_access_token(
                    api_key=api_key,
                    totp=totp
                )
            _cached_client = GrowwAPI(access_token)
            _cached_client_expiry = expires_at
        except (
            BaseGrowwException,
            requests.RequestException,
            binascii.Error,
            TypeError,
            ValueError,
        ) as error:
            raise GrowwAPIError(
                f"Could not authenticate with Groww: {error}"
            ) from error

        return _cached_client


def _instrument_key(stock):
    symbol = str(getattr(stock, "symbol", "") or "").strip().upper()
    exchange = str(getattr(stock, "exchange", "NSE") or "NSE").strip().upper()
    if not symbol:
        return None
    if exchange not in {"NSE", "BSE"}:
        raise GrowwAPIError(
            f"Unsupported Groww exchange '{exchange}' for {symbol}; "
            "Groww equity LTP supports NSE and BSE."
        )
    return f"{exchange}_{symbol}"


def fetch_groww_prices(stocks):
    instrument_keys = list(dict.fromkeys(
        key for key in (_instrument_key(stock) for stock in stocks) if key
    ))
    if not instrument_keys:
        return {}

    groww = _groww_client()
    prices = {}
    for offset in range(0, len(instrument_keys), MAX_LTP_INSTRUMENTS):
        if offset:
            time.sleep(LTP_REQUEST_INTERVAL_SECONDS)

        batch = tuple(instrument_keys[offset:offset + MAX_LTP_INSTRUMENTS])
        try:
            response = groww.get_ltp(
                segment=groww.SEGMENT_CASH,
                exchange_trading_symbols=batch,
                timeout=10
            )
        except (BaseGrowwException, requests.RequestException) as error:
            raise GrowwAPIError(f"Groww LTP request failed: {error}") from error

        if not isinstance(response, dict):
            raise GrowwAPIError("Groww returned an invalid LTP response.")
        prices.update(response)

    return prices


def run_groww_scan(stocks):
    prices = fetch_groww_prices(stocks)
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
