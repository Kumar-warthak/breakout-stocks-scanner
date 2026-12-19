import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from services.groww_scanner import (
    GrowwAPIError,
    fetch_groww_prices,
    run_groww_scan,
)
from services.scanner_provider import run_selected_scan, ScannerAPIError
from services import groww_scanner


class GrowwScannerTests(unittest.TestCase):
    def setUp(self):
        self.stock = SimpleNamespace(
            id=1,
            date=None,
            symbol="INFY",
            exchange="NSE",
            stock_name="Infosys",
            breakout_level=100,
            stoploss=90,
            current_price=None,
            youtuber="",
            advisor="",
            category="Breakouts",
        )
        groww_scanner._cached_client = None
        groww_scanner._cached_client_expiry = None

    def test_scan_uses_groww_ltp_and_calculates_breakout(self):
        client = SimpleNamespace(
            SEGMENT_CASH="CASH",
            get_ltp=MagicMock(return_value={"NSE_INFY": 105.25}),
        )
        groww_api = MagicMock()
        groww_api.get_access_token.return_value = "test-access-token"
        groww_api.return_value = client
        with patch.dict(os.environ, {
            "GROWW_AUTH_MODE": "api_key_secret",
            "GROWW_API_KEY": "test-key",
            "GROWW_API_SECRET": "test-secret",
        }), patch(
            "services.groww_scanner.GrowwAPI",
            groww_api,
        ):
            result = run_groww_scan([self.stock])

        groww_api.get_access_token.assert_called_once_with(
            api_key="test-key",
            secret="test-secret",
        )
        groww_api.assert_called_once_with("test-access-token")
        client.get_ltp.assert_called_once_with(
            segment="CASH",
            exchange_trading_symbols=("NSE_INFY",),
            timeout=10,
        )
        self.assertEqual(result["results"][1]["current_price"], 105.25)
        self.assertEqual(result["results"][1]["status"], "YES")
        self.assertEqual(result["breakouts_found"], 1)

    def test_fetch_prices_chunks_at_groww_limit(self):
        stocks = [
            SimpleNamespace(symbol=f"STOCK{index}", exchange="NSE")
            for index in range(51)
        ]
        client = SimpleNamespace(SEGMENT_CASH="CASH", get_ltp=MagicMock(
            side_effect=[{}, {}],
        ))
        groww_api = MagicMock()
        groww_api.get_access_token.return_value = "token"
        groww_api.return_value = client
        with patch.dict(os.environ, {
            "GROWW_AUTH_MODE": "api_key_secret",
            "GROWW_API_KEY": "test-key",
            "GROWW_API_SECRET": "test-secret",
        }), patch(
            "services.groww_scanner.GrowwAPI",
            groww_api,
        ), patch("services.groww_scanner.time.sleep") as sleep:
            fetch_groww_prices(stocks)

        self.assertEqual(sleep.call_count, 1)
        self.assertEqual(client.get_ltp.call_count, 2)
        batches = [
            call.kwargs["exchange_trading_symbols"]
            for call in client.get_ltp.call_args_list
        ]
        self.assertEqual([len(batch) for batch in batches], [50, 1])

    def test_missing_credentials_raise_clear_error(self):
        with patch.dict(os.environ, {
            "GROWW_AUTH_MODE": "api_key_secret",
            "GROWW_API_KEY": "test-key",
            "GROWW_API_SECRET": "",
        }, clear=True):
            with self.assertRaisesRegex(
                GrowwAPIError,
                "Set GROWW_API_SECRET",
            ):
                fetch_groww_prices([self.stock])

    def test_totp_authentication_mode_is_supported(self):
        client = SimpleNamespace(SEGMENT_CASH="CASH")
        groww_api = MagicMock()
        groww_api.get_access_token.return_value = "test-access-token"
        groww_api.return_value = client
        with patch.dict(os.environ, {
            "GROWW_AUTH_MODE": "totp",
            "GROWW_API_KEY": "totp-api-key",
            "GROWW_TOTP_SECRET": "totp-secret",
        }, clear=True), patch("services.groww_scanner.pyotp.TOTP") as totp, patch(
            "services.groww_scanner.GrowwAPI",
            groww_api,
        ):
            totp.return_value.now.return_value = "123456"
            groww_scanner._groww_client()

        groww_api.get_access_token.assert_called_once_with(
            api_key="totp-api-key",
            totp="123456",
        )

    def test_scanner_provider_can_select_groww(self):
        expected = {"results": {}}
        with patch.dict(os.environ, {"SCANNER_PROVIDER": "groww"}), patch(
            "services.groww_scanner.run_groww_scan",
            return_value=expected,
        ) as scan:
            result = run_selected_scan([self.stock])

        scan.assert_called_once_with([self.stock])
        self.assertIs(result, expected)

    def test_scanner_provider_defaults_to_groww(self):
        expected = {"results": {}}
        with patch.dict(os.environ, {}, clear=True), patch(
            "services.groww_scanner.run_groww_scan",
            return_value=expected,
        ) as scan:
            result = run_selected_scan([self.stock])

        scan.assert_called_once_with([self.stock])
        self.assertIs(result, expected)

    def test_unknown_scanner_provider_is_reported(self):
        with patch.dict(os.environ, {"SCANNER_PROVIDER": "unknown"}):
            with self.assertRaisesRegex(ScannerAPIError, "Choose 'kite' or 'groww'"):
                run_selected_scan([self.stock])


if __name__ == "__main__":
    unittest.main()
