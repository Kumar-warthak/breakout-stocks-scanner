import os


class ScannerAPIError(RuntimeError):
    pass


def get_scanner_provider():
    return os.getenv("SCANNER_PROVIDER", "groww").strip().lower()


def run_selected_scan(stocks):
    provider = get_scanner_provider()

    if provider == "kite":
        from services.kite_scanner import KiteAPIError, run_kite_scan

        scanner = run_kite_scan
        provider_error = KiteAPIError
    elif provider == "groww":
        from services.groww_scanner import GrowwAPIError, run_groww_scan

        scanner = run_groww_scan
        provider_error = GrowwAPIError
    else:
        raise ScannerAPIError(
            f"Unsupported SCANNER_PROVIDER '{provider}'. Choose 'kite' or 'groww'."
        )

    try:
        return scanner(stocks)
    except provider_error as error:
        raise ScannerAPIError(str(error)) from error
