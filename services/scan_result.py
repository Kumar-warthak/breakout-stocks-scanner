from decimal import Decimal

from services.scanner import money


def scan_stock_with_price(stock, current_price):
    symbol = str(getattr(stock, "symbol", "") or "").strip().upper()
    exchange = str(getattr(stock, "exchange", "NSE") or "NSE").strip().upper()
    breakout_level = (
        Decimal(str(stock.breakout_level))
        if stock.breakout_level is not None
        else None
    )
    stoploss = (
        float(stock.stoploss)
        if stock.stoploss is not None
        else None
    )

    result = {
        "id": stock.id,
        "date": stock.date.strftime("%d-%m-%Y") if stock.date else None,
        "symbol": symbol,
        "stock_name": stock.stock_name,
        "exchange": exchange,
        "breakout_level": float(breakout_level) if breakout_level is not None else None,
        "stoploss": stoploss,
        "current_price": None,
        "percent_diff": None,
        "youtuber": stock.youtuber or "",
        "advisor": stock.advisor or "",
        "category": stock.category or ""
    }

    if breakout_level is None or breakout_level <= 0:
        result["status"] = "INVALID LEVEL"
        return result

    if current_price is None:
        result["status"] = "NOT FOUND"
        return result

    current = money(current_price)
    diff = money(((current - breakout_level) / breakout_level) * Decimal("100"))
    stock.current_price = current

    result.update({
        "current_price": float(current),
        "percent_diff": float(diff),
        "status": "YES" if current > breakout_level else "NO"
    })
    return result
