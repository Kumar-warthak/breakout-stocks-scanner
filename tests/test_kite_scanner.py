import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from services.kite_scanner import (
    KiteAPIError,
    fetch_kite_prices,
    run_kite_scan,
)


class KiteScannerTests(unittest.TestCase):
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

    def test_run_scan_uses_kite_quote_and_calculates_breakout(self):
        response = SimpleNamespace(
            status_code=200,
            json=lambda: {
                "status": "success",
                "data": {"NSE:INFY": {"last_price": 105.25}},
            },
        )

        with patch.dict(os.environ, {
            "KITE_API_KEY": "test-key",
            "KITE_ACCESS_TOKEN": "test-token",
        }), patch("services.kite_scanner.requests.get", return_value=response) as get:
            result = run_kite_scan([self.stock])

        get.assert_called_once()
        self.assertEqual(get.call_args.kwargs["params"], [("i", "NSE:INFY")])
        self.assertEqual(
            get.call_args.kwargs["headers"]["Authorization"],
            "token test-key:test-token",
        )
        self.assertEqual(result["results"][1]["current_price"], 105.25)
        self.assertEqual(result["results"][1]["status"], "YES")
        self.assertEqual(result["breakouts_found"], 1)

    def test_fetch_prices_chunks_requests_at_kite_limit(self):
        stocks = [
            SimpleNamespace(symbol=f"STOCK{index}", exchange="NSE")
            for index in range(501)
        ]
        response = SimpleNamespace(
            status_code=200,
            json=lambda: {"status": "success", "data": {}},
        )

        with patch.dict(os.environ, {
            "KITE_API_KEY": "test-key",
            "KITE_ACCESS_TOKEN": "test-token",
        }), patch(
            "services.kite_scanner.requests.get",
            side_effect=[response, response],
        ) as get, patch("services.kite_scanner.time.sleep") as sleep:
            fetch_kite_prices(stocks)

        self.assertEqual(get.call_count, 2)
        self.assertEqual(len(get.call_args_list[0].kwargs["params"]), 500)
        self.assertEqual(len(get.call_args_list[1].kwargs["params"]), 1)
        sleep.assert_called_once()

    def test_400_stock_category_uses_one_quote_request(self):
        stocks = [
            SimpleNamespace(symbol=f"STOCK{index}", exchange="NSE")
            for index in range(400)
        ]
        response = SimpleNamespace(
            status_code=200,
            json=lambda: {"status": "success", "data": {}},
        )

        with patch.dict(os.environ, {
            "KITE_API_KEY": "test-key",
            "KITE_ACCESS_TOKEN": "test-token",
        }), patch("services.kite_scanner.requests.get", return_value=response) as get:
            fetch_kite_prices(stocks)

        get.assert_called_once()
        self.assertEqual(len(get.call_args.kwargs["params"]), 400)

    def test_missing_credentials_raise_clear_error(self):
        with patch.dict(os.environ, {
            "KITE_API_KEY": "",
            "KITE_ACCESS_TOKEN": "",
        }):
            with self.assertRaisesRegex(KiteAPIError, "Kite credentials are not configured"):
                fetch_kite_prices([self.stock])


if __name__ == "__main__":
    unittest.main()
