import os
import io
import csv
import json
from datetime import datetime, date

import pymysql

from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    send_file,
    Response,
    stream_with_context
)

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError
from openpyxl import Workbook, load_workbook
from dotenv import load_dotenv

from services.scanner_provider import (
    ScannerAPIError,
    get_scanner_provider,
    run_selected_scan,
)


# ============================================================
# BASE DIRECTORY / ENV
# ============================================================

BASE_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

ENV_FILE = os.path.join(
    BASE_DIR,
    ".env"
)

load_dotenv(ENV_FILE)


# ============================================================
# DATABASE SETTINGS
# ============================================================

MYSQL_URL = (
    make_url(os.getenv("MYSQL_URL"))
    if os.getenv("MYSQL_URL")
    else None
)

DB_NAME = (
    os.getenv("MYSQL_DATABASE")
    or os.getenv("MYSQLDATABASE")
    or (MYSQL_URL.database if MYSQL_URL else None)
    or "stock_breakout3"
)

DB_USER = (
    os.getenv("MYSQL_USER")
    or os.getenv("MYSQLUSER")
    or (MYSQL_URL.username if MYSQL_URL else None)
    or "root"
)

DB_PASSWORD = (
    os.getenv("MYSQL_PASSWORD")
    or os.getenv("MYSQLPASSWORD")
    or os.getenv("MYSQL_ROOT_PASSWORD")
    or (MYSQL_URL.password if MYSQL_URL else None)
    or ""
)

DB_HOST = (
    os.getenv("MYSQL_HOST")
    or os.getenv("MYSQLHOST")
    or (MYSQL_URL.host if MYSQL_URL else None)
    or "127.0.0.1"
)

DB_PORT = int(
    os.getenv("MYSQL_PORT")
    or os.getenv("MYSQLPORT")
    or (MYSQL_URL.port if MYSQL_URL and MYSQL_URL.port else None)
    or "3306"
)


# ============================================================
# DIAGNOSTIC
# ============================================================

print("")
print("=" * 60)
print("STOCK BREAKOUT 3")
print("=" * 60)
print(
    "ENV FILE       :",
    ENV_FILE
)
print(
    "ENV EXISTS     :",
    os.path.exists(ENV_FILE)
)
print(
    "MYSQL HOST     :",
    DB_HOST
)
print(
    "MYSQL USER     :",
    DB_USER
)
print(
    "MYSQL DATABASE :",
    DB_NAME
)
print(
    "PASSWORD LOADED:",
    bool(DB_PASSWORD)
)
print("=" * 60)
print("")


# ============================================================
# CREATE MYSQL DATABASE
# ============================================================

def ensure_database():

    connection = None

    try:

        connection = pymysql.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            charset="utf8mb4",
            autocommit=True
        )

        with connection.cursor() as cursor:

            cursor.execute(
                f"""
                CREATE DATABASE IF NOT EXISTS
                `{DB_NAME}`
                CHARACTER SET utf8mb4
                COLLATE utf8mb4_unicode_ci
                """
            )

        print(
            f"MySQL database ready: {DB_NAME}"
        )

    except Exception as error:

        print("")
        print("=" * 60)
        print("MYSQL CONNECTION ERROR")
        print("=" * 60)
        print(error)
        print("")
        print(
            "Check MYSQL_USER and MYSQL_PASSWORD "
            "in your .env file."
        )
        print("=" * 60)
        print("")

        raise

    finally:

        if connection:

            connection.close()


ensure_database()


# ============================================================
# FLASK APP
# ============================================================

app = Flask(__name__)


# ============================================================
# SQLALCHEMY
# ============================================================

app.config[
    "SQLALCHEMY_DATABASE_URI"
] = (
    MYSQL_URL.set(
        drivername="mysql+pymysql",
        username=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
    )
    if MYSQL_URL
    else URL.create(
        "mysql+pymysql",
        username=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
    )
)

app.config[
    "SQLALCHEMY_TRACK_MODIFICATIONS"
] = False


db = SQLAlchemy(app)


# ============================================================
# STOCK MASTER TABLE
# ============================================================

class StockMaster(db.Model):

    __tablename__ = "stock_master"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    # Date stock was entered
    date = db.Column(
        db.Date,
        nullable=False,
        index=True
    )

    symbol = db.Column(
        db.String(50),
        nullable=False,
        index=True
    )

    stock_name = db.Column(
        db.String(255),
        nullable=False
    )

    exchange = db.Column(
        db.String(10),
        nullable=False,
        default="NSE"
    )

    breakout_level = db.Column(
        db.Numeric(14, 2),
        nullable=False
    )

    stoploss = db.Column(
        db.Numeric(14, 2),
        nullable=False
    )

    # Current price from the selected scanner provider
    current_price = db.Column(
        db.Numeric(14, 2),
        nullable=True
    )

    youtuber = db.Column(
        db.String(100),
        nullable=True
    )

    advisor = db.Column(
        db.String(100),
        nullable=True
    )

    category = db.Column(
        db.String(100),
        nullable=False,
        default="Breakouts",
        index=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )





# ============================================================
# CREATE TABLE
# ============================================================

with app.app_context():

    db.create_all()

    print(
        "MySQL table ready: stock_master"
    )


# ============================================================
# HELPERS
# ============================================================

def clean_string(value):

    if value is None:

        return ""

    return str(value).strip()


def parse_date(value):

    if isinstance(
        value,
        datetime
    ):

        return value.date()

    if isinstance(
        value,
        date
    ):

        return value

    if value is None:

        raise ValueError(
            "Date is required"
        )

    value = str(
        value
    ).strip()

    if not value:

        raise ValueError(
            "Date is required"
        )

    formats = [

        "%d-%m-%Y",

        "%Y-%m-%d",

        "%d/%m/%Y",

        "%Y/%m/%d",

        "%d-%m-%y",

        "%d/%m/%y"

    ]

    for fmt in formats:

        try:

            return datetime.strptime(
                value,
                fmt
            ).date()

        except ValueError:

            continue

    raise ValueError(
        f"Invalid date: {value}. "
        f"Use DD-MM-YYYY."
    )


def parse_required_float(
    value,
    field_name,
    row_number=None
):

    if value is None:

        prefix = (
            f"Row {row_number}: "
            if row_number
            else ""
        )

        raise ValueError(
            f"{prefix}{field_name} is blank"
        )

    value = str(
        value
    ).strip()

    if not value:

        prefix = (
            f"Row {row_number}: "
            if row_number
            else ""
        )

        raise ValueError(
            f"{prefix}{field_name} is blank"
        )

    try:

        return float(value)

    except (
        ValueError,
        TypeError
    ):

        prefix = (
            f"Row {row_number}: "
            if row_number
            else ""
        )

        raise ValueError(
            f"{prefix}{field_name} "
            f"must be numeric. "
            f"Found: {value}"
        )


def parse_optional_float(value):

    if value is None:

        return None

    value = str(
        value
    ).strip()

    if not value:

        return None

    try:

        return float(value)

    except (
        ValueError,
        TypeError
    ):

        raise ValueError(
            f"Invalid numeric value: {value}"
        )


def stock_to_dict(
    stock,
    live_result=None
):

    live_result = (
        live_result
        or {}
    )

    current_price = (
        live_result.get(
            "current_price"
        )
    )

    # If scanner did not return a live
    # price, use stored DB price.
    if current_price is None:

        if stock.current_price is not None:

            current_price = float(
                stock.current_price
            )

    percent_diff = (
        live_result.get(
            "percent_diff"
        )
    )

    # Calculate from stored current price
    # if scanner result is unavailable.
    if (
        percent_diff is None
        and current_price is not None
        and stock.breakout_level is not None
    ):

        breakout = float(
            stock.breakout_level
        )

        if breakout != 0:

            percent_diff = round(

                (
                    (
                        float(current_price)
                        - breakout
                    )
                    / breakout
                ) * 100,

                2
            )

    status = live_result.get(
        "status"
    )

    if status is None:

        if current_price is None:

            status = "NOT SCANNED"

        elif (
            float(current_price)
            > float(stock.breakout_level)
        ):

            status = "YES"

        else:

            status = "NO"

    return {

        "id":
            stock.id,

        "date":
            stock.date.strftime(
                "%d-%m-%Y"
            ),

        "symbol":
            stock.symbol,

        "stock_name":
            stock.stock_name,

        "exchange":
            stock.exchange,

        "breakout_level":
            float(
                stock.breakout_level
            ),

        "stoploss":
            float(
                stock.stoploss
            ),

        "current_price":
            current_price,

        "percent_diff":
            percent_diff,

        "youtuber":
            stock.youtuber or "",

        "advisor":
            stock.advisor or "",

        "category":
            stock.category,

        "status":
            status
    }


# ============================================================
# QUERY FILTER
# ============================================================

def get_filtered_query():

    category = clean_string(
        request.args.get(
            "category",
            ""
        )
    )

    search = clean_string(
        request.args.get(
            "search",
            ""
        )
    )

    query = StockMaster.query

    if category:

        query = query.filter(
            StockMaster.category
            == category
        )

    if search:

        pattern = (
            f"%{search}%"
        )

        query = query.filter(

            or_(

                StockMaster.symbol.ilike(
                    pattern
                ),

                StockMaster.stock_name.ilike(
                    pattern
                ),

                StockMaster.youtuber.ilike(
                    pattern
                ),

                StockMaster.advisor.ilike(
                    pattern
                ),

                StockMaster.category.ilike(
                    pattern
                )

            )
        )

    return query


# ============================================================
# HOME
# ============================================================

@app.get("/")
def index():
    price_source = {
        "groww": "Groww API",
        "kite": "Kite Connect",
    }.get(get_scanner_provider(), "Unknown")

    return render_template(
        "index.html",
        price_source=price_source
    )


# ============================================================
# CATEGORIES
# ============================================================

@app.get("/api/categories")
def get_categories():

    rows = (

        db.session
        .query(
            StockMaster.category
        )
        .filter(
            StockMaster.category.isnot(None)
        )
        .distinct()
        .order_by(
            StockMaster.category
        )
        .all()

    )

    categories = [

        row[0]

        for row in rows

        if row[0]
    ]

    return jsonify({

        "categories":
            categories
    })


# ============================================================
# GET STOCKS
# ============================================================

@app.get("/api/stocks")
def get_stocks():

    page = max(

        request.args.get(
            "page",
            1,
            type=int
        ),

        1
    )

    page_size = min(

        max(

            request.args.get(
                "page_size",
                100,
                type=int
            ),

            10

        ),

        500
    )

    query = (
        get_filtered_query()
        .order_by(

            StockMaster.date.desc(),

            StockMaster.symbol.asc()

        )
    )

    all_rows = query.all()

    total = len(
        all_rows
    )

    pages = max(

        (
            total
            + page_size
            - 1
        )
        // page_size,

        1
    )

    start = (
        page - 1
    ) * page_size

    rows = all_rows[
        start:
        start + page_size
    ]

    live_results = app.config.get(
        "LIVE_RESULTS",
        {}
    )

    items = [

        stock_to_dict(

            stock,

            live_results.get(
                stock.id
            )

        )

        for stock in rows

    ]

    return jsonify({

        "items":
            items,

        "page":
            page,

        "pages":
            pages,

        "total":
            total,

        "has_next":
            page < pages,

        "has_prev":
            page > 1
    })


# ============================================================
# STATS
# ============================================================

@app.get("/api/stats")
def get_stats():

    rows = (
        get_filtered_query()
        .all()
    )

    live_results = app.config.get(
        "LIVE_RESULTS",
        {}
    )

    items = [

        stock_to_dict(

            stock,

            live_results.get(
                stock.id
            )

        )

        for stock in rows

    ]

    breakout_items = [

        item

        for item in items

        if item["status"] == "YES"

        and item["percent_diff"]
        is not None

    ]

    top_gainer = None

    if breakout_items:

        top_gainer = max(

            breakout_items,

            key=lambda x:
                x["percent_diff"]

        )

    avg_gain = 0

    if breakout_items:

        avg_gain = round(

            sum(

                item["percent_diff"]

                for item
                in breakout_items

            )
            / len(
                breakout_items
            ),

            2
        )

    return jsonify({

        "master_stocks":
            len(rows),

        "stocks_scanned":
            sum(

                item["current_price"]
                is not None

                for item
                in items

            ),

        "breakout_stocks":
            len(
                breakout_items
            ),

        "avg_gain":
            avg_gain,

        "top_gainer":

            (

                {

                    "symbol":
                        top_gainer[
                            "symbol"
                        ],

                    "percent_diff":
                        top_gainer[
                            "percent_diff"
                        ]

                }

                if top_gainer

                else None

            )

    })


# ============================================================
# LIVE RUN SCAN (SERVER-SENT EVENTS)
# ============================================================

@app.get("/api/run-scan-stream")
def run_breakout_scan_stream():

    category = clean_string(
        request.args.get("category", "")
    )

    query = StockMaster.query

    if category:
        query = query.filter(
            StockMaster.category == category
        )

    selected_stocks = (
        query
        .order_by(StockMaster.symbol.asc())
        .all()
    )

    if not selected_stocks:
        return jsonify({
            "success": False,
            "message": "No stocks found for the selected category."
        }), 400

    @stream_with_context
    def generate():

        total = len(selected_stocks)
        results = {}
        scanned = 0
        breakouts = 0
        not_found = 0
        errors = 0

        # A new scan always starts with an empty latest-run result.
        app.config["LIVE_RESULTS"] = {}

        yield "data: " + json.dumps({
            "type": "start",
            "total": total,
            "category": category or "ALL"
        }) + "\n\n"

        try:
            scan_result = run_selected_scan(selected_stocks)
            db.session.commit()
        except ScannerAPIError as error:
            app.logger.error("Scanner failed: %s", error)
            yield "data: " + json.dumps({
                "type": "error",
                "message": str(error)
            }) + "\n\n"
            return
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.exception("Failed to save scanner prices")
            yield "data: " + json.dumps({
                "type": "error",
                "message": "Live prices were fetched but could not be saved."
            }) + "\n\n"
            return

        for index, stock in enumerate(selected_stocks, start=1):

            result = scan_result["results"][stock.id]

            # Keep only the latest scan in memory; no scan table is used.
            results[stock.id] = result
            app.config["LIVE_RESULTS"] = results.copy()

            if result.get("current_price") is not None:
                scanned += 1

            if result.get("status") == "YES":
                breakouts += 1
            elif result.get("status") == "NOT FOUND":
                not_found += 1
            elif result.get("status") == "ERROR":
                errors += 1

            # Send this stock immediately. Frontend decides whether to display it.
            yield "data: " + json.dumps({
                "type": "stock",
                "index": index,
                "total": total,
                "result": result,
                "summary": {
                    "scanned": scanned,
                    "breakouts": breakouts,
                    "not_found": not_found,
                    "errors": errors
                }
            }) + "\n\n"

        yield "data: " + json.dumps({
            "type": "complete",
            "total": total,
            "summary": {
                "scanned": scanned,
                "breakouts": breakouts,
                "not_found": not_found,
                "errors": errors
            }
        }) + "\n\n"

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive"
        }
    )


# ============================================================
# RUN SCAN
# ============================================================

@app.post("/api/run-scan")
def run_breakout_scan():

    category = clean_string(

        request.args.get(
            "category",
            ""
        )

    )

    query = StockMaster.query

    # --------------------------------------------------------
    # CATEGORY FILTER
    # --------------------------------------------------------

    if category:

        query = query.filter(

            StockMaster.category
            == category

        )

    # --------------------------------------------------------
    # GET ALL STOCKS
    #
    # No pagination here.
    # IMPORTANT: scan ALL selected stocks.
    # --------------------------------------------------------

    selected_stocks = (

        query
        .order_by(
            StockMaster.symbol.asc()
        )
        .all()

    )

    if not selected_stocks:

        return jsonify({

            "success":
                False,

            "message":
                (
                    "No stocks found "
                    "for the selected category."
                ),

            "stocks_scanned":
                0,

            "breakouts_found":
                0,

            "not_found":
                0,

            "errors":
                0

        }), 400

    print("")
    print("=" * 60)
    print("FLASK SCAN REQUEST")
    print("=" * 60)

    print(
        "Category:",
        category or "ALL"
    )

    print(
        "Stocks selected:",
        len(
            selected_stocks
        )
    )

    print("=" * 60)

    # --------------------------------------------------------
    # RUN SCANNER
    # --------------------------------------------------------

    try:
        result = run_selected_scan(selected_stocks)
        db.session.commit()
    except ScannerAPIError as error:
        app.logger.error("Scanner failed: %s", error)
        return jsonify({
            "success": False,
            "message": str(error)
        }), 503
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception("Failed to save scanner prices")
        return jsonify({
            "success": False,
            "message": "Live prices were fetched but could not be saved."
        }), 500

    # --------------------------------------------------------
    # Store latest scan results only in memory.
    #
    # No scan table is created.
    # --------------------------------------------------------

    app.config[
        "LIVE_RESULTS"
    ] = result.get(
        "results",
        {}
    )

    # --------------------------------------------------------
    # Return summary
    # --------------------------------------------------------

    return jsonify({

        "success":
            True,

        "category":
            category or "ALL",

        "stocks_selected":
            len(
                selected_stocks
            ),

        "stocks_scanned":
            result.get(
                "stocks_scanned",
                0
            ),

        "breakouts_found":
            result.get(
                "breakouts_found",
                0
            ),

        "not_found":
            result.get(
                "not_found",
                0
            ),

        "errors":
            result.get(
                "errors",
                0
            ),

        "results":
            result.get(
                "results",
                {}
            )

    })


# ============================================================
# ADD STOCK
# ============================================================

@app.post("/api/stocks")
def create_stock():

    data = (
        request.get_json()
        or {}
    )

    try:

        symbol = clean_string(
            data.get(
                "symbol"
            )
        ).upper()

        if not symbol:

            raise ValueError(
                "Symbol is required"
            )

        exchange = clean_string(

            data.get(
                "exchange"
            )

            or "NSE"

        ).upper()

        # ----------------------------------------------------
        # DUPLICATE CHECK
        # ----------------------------------------------------

        existing = (

            StockMaster.query

            .filter_by(

                symbol=symbol,

                exchange=exchange

            )

            .first()

        )

        if existing:

            return jsonify({

                "success":
                    False,

                "message":
                    (
                        f"{symbol} already exists "
                        f"in {exchange}."
                    )

            }), 400

        # ----------------------------------------------------
        # CREATE
        # ----------------------------------------------------

        stock = StockMaster(

            date=parse_date(
                data.get(
                    "date"
                )
            ),

            symbol=symbol,

            stock_name=clean_string(
                data.get(
                    "stock_name"
                )
            ),

            exchange=exchange,

            breakout_level=
                parse_required_float(

                    data.get(
                        "breakout_level"
                    ),

                    "Breakout Level"

                ),

            stoploss=
                parse_required_float(

                    data.get(
                        "stoploss"
                    ),

                    "StopLoss"

                ),

            current_price=
                parse_optional_float(

                    data.get(
                        "current_price"
                    )

                ),

            youtuber=clean_string(

                data.get(
                    "youtuber"
                )

            ),

            advisor=clean_string(

                data.get(
                    "advisor"
                )

            ),

            category=(

                clean_string(

                    data.get(
                        "category"
                    )

                )

                or "Breakouts"

            )

        )

        db.session.add(
            stock
        )

        db.session.commit()

        return jsonify({

            "success":
                True,

            "item":
                stock_to_dict(
                    stock
                )

        }), 201

    except Exception as error:

        db.session.rollback()

        return jsonify({

            "success":
                False,

            "message":
                str(error)

        }), 400


# ============================================================
# UPDATE STOCK
# ============================================================

@app.put(
    "/api/stocks/<int:stock_id>"
)
def update_stock(stock_id):

    stock = (
        db.session.get(
            StockMaster,
            stock_id
        )
    )

    if stock is None:

        return jsonify({

            "success":
                False,

            "message":
                "Stock not found."

        }), 404

    data = (
        request.get_json()
        or {}
    )

    try:

        symbol = clean_string(

            data.get(
                "symbol"
            )

        ).upper()

        if not symbol:

            raise ValueError(
                "Symbol is required"
            )

        exchange = clean_string(

            data.get(
                "exchange"
            )

            or "NSE"

        ).upper()

        # ----------------------------------------------------
        # DUPLICATE CHECK
        # ----------------------------------------------------

        duplicate = (

            StockMaster.query

            .filter(

                StockMaster.symbol
                == symbol,

                StockMaster.exchange
                == exchange,

                StockMaster.id
                != stock.id

            )

            .first()

        )

        if duplicate:

            return jsonify({

                "success":
                    False,

                "message":
                    (
                        f"{symbol} already exists "
                        f"in {exchange}."
                    )

            }), 400

        # ----------------------------------------------------
        # UPDATE
        # ----------------------------------------------------

        stock.date = parse_date(

            data.get(
                "date"
            )

        )

        stock.symbol = symbol

        stock.stock_name = clean_string(

            data.get(
                "stock_name"
            )

        )

        stock.exchange = exchange

        stock.breakout_level = (

            parse_required_float(

                data.get(
                    "breakout_level"
                ),

                "Breakout Level"

            )

        )

        stock.stoploss = (

            parse_required_float(

                data.get(
                    "stoploss"
                ),

                "StopLoss"

            )

        )

        # Current price is editable,
        # but can be blank.
        stock.current_price = (

            parse_optional_float(

                data.get(
                    "current_price"
                )

            )

        )

        stock.youtuber = clean_string(

            data.get(
                "youtuber"
            )

        )

        stock.advisor = clean_string(

            data.get(
                "advisor"
            )

        )

        stock.category = (

            clean_string(

                data.get(
                    "category"
                )

            )

            or "Breakouts"

        )

        stock.updated_at = (
            datetime.utcnow()
        )

        db.session.commit()

        return jsonify({

            "success":
                True,

            "item":
                stock_to_dict(
                    stock
                )

        })

    except Exception as error:

        db.session.rollback()

        return jsonify({

            "success":
                False,

            "message":
                str(error)

        }), 400


# ============================================================
# DELETE STOCK
# ============================================================

@app.delete(
    "/api/stocks/<int:stock_id>"
)
def delete_stock(stock_id):

    stock = (
        db.session.get(
            StockMaster,
            stock_id
        )
    )

    if stock is None:

        return jsonify({

            "success":
                False,

            "message":
                "Stock not found."

        }), 404

    db.session.delete(
        stock
    )

    db.session.commit()

    # Remove from current scan result
    live_results = app.config.get(
        "LIVE_RESULTS",
        {}
    )

    live_results.pop(
        stock_id,
        None
    )

    return jsonify({

        "success":
            True

    })


# ============================================================
# UPLOAD EXCEL / CSV
# ============================================================

@app.post("/api/upload")
def upload_file():

    uploaded_file = (
        request.files.get("file")
    )

    if not uploaded_file:
        return jsonify({
            "success": False,
            "message": "Please select a file."
        }), 400

    filename = (
        uploaded_file.filename or ""
    ).lower()

    if not (
        filename.endswith(".xlsx")
        or filename.endswith(".csv")
    ):
        return jsonify({
            "success": False,
            "message": "Only XLSX and CSV files are supported."
        }), 400

    try:

        rows = []

        # ====================================================
        # EXCEL
        # ====================================================

        if filename.endswith(".xlsx"):

            workbook = load_workbook(
                uploaded_file,
                read_only=True,
                data_only=True
            )

            worksheet = workbook.active

            values = list(
                worksheet.values
            )

            if not values:
                return jsonify({
                    "success": False,
                    "message": "Excel file is empty."
                }), 400

            headers = []

            for value in values[0]:

                header = clean_string(
                    value
                )

                header = (
                    header
                    .lower()
                    .replace("\n", " ")
                    .strip()
                )

                headers.append(header)

            for row_number, row_values in enumerate(
                values[1:],
                start=2
            ):

                row = dict(
                    zip(
                        headers,
                        row_values
                    )
                )

                rows.append(
                    (
                        row_number,
                        row
                    )
                )

        # ====================================================
        # CSV
        # ====================================================

        else:

            text_file = io.TextIOWrapper(
                uploaded_file.stream,
                encoding="utf-8-sig"
            )

            reader = csv.DictReader(
                text_file
            )

            for row_number, row in enumerate(
                reader,
                start=2
            ):

                cleaned = {}

                for key, value in row.items():

                    cleaned[
                        clean_string(key)
                        .lower()
                        .strip()
                    ] = value

                rows.append(
                    (
                        row_number,
                        cleaned
                    )
                )

        # ====================================================
        # COLUMN HELPER
        # ====================================================

        def get_value(row, *names):

            for name in names:

                normalized = (
                    clean_string(name)
                    .lower()
                    .replace("\n", " ")
                    .strip()
                )

                if normalized in row:
                    return row[normalized]

            return None

        # ====================================================
        # COUNTERS
        # ====================================================

        added = 0
        skipped = 0
        errors = []

        # ====================================================
        # PROCESS ROWS
        #
        # IMPORTANT:
        # NO DUPLICATE CHECK.
        #
        # Every valid row is INSERTED as a NEW record.
        #
        # A row is skipped ONLY when:
        #   1. Date is blank
        #   2. Symbol is blank
        #   3. BreakOut Level is blank
        # ====================================================

        for row_number, row in rows:

            # ------------------------------------------------
            # CHECK WHETHER ENTIRE ROW IS BLANK
            # ------------------------------------------------

            if not any(
                value is not None
                and str(value).strip() != ""
                for value in row.values()
            ):
                skipped += 1

                errors.append({
                    "row": row_number,
                    "symbol": "",
                    "error": "Entire row is blank"
                })

                continue

            try:

                # ------------------------------------------------
                # SYMBOL
                # ------------------------------------------------

                symbol_value = get_value(
                    row,
                    "symbol"
                )

                symbol = clean_string(
                    symbol_value
                ).upper()

                if not symbol:

                    skipped += 1

                    errors.append({
                        "row": row_number,
                        "symbol": "",
                        "error": "Symbol is blank"
                    })

                    continue

                # ------------------------------------------------
                # DATE
                # ------------------------------------------------

                date_value = get_value(
                    row,
                    "date"
                )

                if (
                    date_value is None
                    or str(date_value).strip() == ""
                ):

                    skipped += 1

                    errors.append({
                        "row": row_number,
                        "symbol": symbol,
                        "error": "Date is blank"
                    })

                    continue

                try:

                    stock_date = parse_date(
                        date_value
                    )

                except Exception as date_error:

                    skipped += 1

                    errors.append({
                        "row": row_number,
                        "symbol": symbol,
                        "error": str(date_error)
                    })

                    continue

                # ------------------------------------------------
                # EXCHANGE
                # ------------------------------------------------

                exchange = clean_string(
                    get_value(
                        row,
                        "exchange"
                    )
                    or "NSE"
                ).upper()

                # ------------------------------------------------
                # STOCK NAME
                # ------------------------------------------------

                stock_name = clean_string(
                    get_value(
                        row,
                        "stocks",
                        "stock",
                        "stock name",
                        "stock_name"
                    )
                )

                # ------------------------------------------------
                # BREAKOUT LEVEL
                # ------------------------------------------------

                breakout_value = get_value(
                    row,
                    "breakout level",
                    "breakout_level",
                    "breakout"
                )

                if (
                    breakout_value is None
                    or str(breakout_value).strip() == ""
                ):

                    skipped += 1

                    errors.append({
                        "row": row_number,
                        "symbol": symbol,
                        "error": "BreakOut Level is blank"
                    })

                    continue

                try:

                    breakout_level = parse_required_float(
                        breakout_value,
                        "BreakOut Level",
                        row_number
                    )

                except Exception as breakout_error:

                    skipped += 1

                    errors.append({
                        "row": row_number,
                        "symbol": symbol,
                        "error": str(breakout_error)
                    })

                    continue

                # ------------------------------------------------
                # STOCK NAME
                #
                # Database requires this field.
                # Keep the existing behavior for valid rows.
                # ------------------------------------------------

                if not stock_name:

                    raise ValueError(
                        "Stocks/Stock Name is blank"
                    )

                # ------------------------------------------------
                # STOP LOSS
                #
                # Database column is NOT NULL.
                # ------------------------------------------------

                stoploss = parse_required_float(
                    get_value(
                        row,
                        "stoploss",
                        "stop loss",
                        "stop_loss"
                    ),
                    "StopLoss",
                    row_number
                )

                # ------------------------------------------------
                # CURRENT PRICE
                # ------------------------------------------------

                current_price_value = get_value(
                    row,
                    "current price",
                    "current_price",
                    "currentprice"
                )

                current_price = parse_optional_float(
                    current_price_value
                )

                # ------------------------------------------------
                # YOUTUBER
                # ------------------------------------------------

                youtuber = clean_string(
                    get_value(
                        row,
                        "you tuber",
                        "youtuber",
                        "youtube",
                        "you_tuber"
                    )
                )

                # ------------------------------------------------
                # ADVISOR
                # ------------------------------------------------

                advisor = clean_string(
                    get_value(
                        row,
                        "advisor"
                    )
                )

                # ------------------------------------------------
                # CATEGORY
                # ------------------------------------------------

                category = clean_string(
                    get_value(
                        row,
                        "category"
                    )
                )

                if not category:
                    category = "Breakouts"

                # =================================================
                # ALWAYS INSERT
                #
                # NO EXISTING STOCK LOOKUP.
                # NO DUPLICATE FILTER.
                #
                # Same symbol + same date is allowed.
                # Same symbol + same date + same breakout is allowed.
                # =================================================

                stock = StockMaster(
                    date=stock_date,
                    symbol=symbol,
                    stock_name=stock_name,
                    exchange=exchange,
                    breakout_level=breakout_level,
                    stoploss=stoploss,
                    current_price=current_price,
                    youtuber=youtuber,
                    advisor=advisor,
                    category=category
                )

                db.session.add(stock)

                # Flush this row so a database error is caught
                # for this row instead of affecting the whole batch.
                db.session.flush()
                db.session.commit()

                added += 1

            except Exception as row_error:

                # Roll back only the current transaction state.
                # No valid rows already flushed are discarded because
                # each row is committed separately below.
                db.session.rollback()

                skipped += 1

                errors.append({
                    "row": row_number,
                    "symbol": clean_string(
                        get_value(
                            row,
                            "symbol"
                        )
                    ).upper(),
                    "error": str(row_error)
                })

        # ====================================================
        # NOTE:
        # Because rows are committed individually below, there
        # is no final batch commit here.
        # ====================================================

        app.config["LIVE_RESULTS"] = {}

        return jsonify({

            "success": True,

            "added": added,

            "updated": 0,

            "skipped": skipped,

            "errors": errors,

            "message": (
                f"Upload completed. "
                f"{added} inserted, "
                f"{skipped} skipped."
            )

        })

    except Exception as error:

        db.session.rollback()

        return jsonify({

            "success": False,

            "message": f"Upload failed: {error}"

        }), 400


# ============================================================
# DOWNLOAD EXCEL
# ============================================================

@app.get("/api/download-excel")
def download_excel():

    rows = (
        get_filtered_query()
        .order_by(
            StockMaster.date.desc(),
            StockMaster.symbol.asc()
        )
        .all()
    )

    workbook = Workbook()

    worksheet = workbook.active
    worksheet.title = "Breakout Stocks"

    # --------------------------------------------------
    # EXCEL HEADER
    # --------------------------------------------------

    worksheet.append([
        "Date",
        "Symbol",
        "Stocks",
        "Exchange",
        "BreakOut Level",
        "StopLoss",
        "Current Price",
        "You Tuber",
        "Advisor",
        "Category"
    ])

    # --------------------------------------------------
    # ONLY EXPORT BREAKOUT = YES
    #
    # YES means:
    # Current Price >= BreakOut Level
    # --------------------------------------------------

    for stock in rows:

        # No current price -> cannot determine breakout
        if stock.current_price is None:
            continue

        # No breakout level -> cannot determine breakout
        if stock.breakout_level is None:
            continue

        try:

            current_price = float(
                stock.current_price
            )

            breakout_level = float(
                stock.breakout_level
            )

        except (
            TypeError,
            ValueError
        ):

            continue

        # Avoid invalid breakout level
        if breakout_level <= 0:
            continue

        # --------------------------------------------------
        # BREAKOUT = YES
        # --------------------------------------------------

        if current_price < breakout_level:
            continue

        # --------------------------------------------------
        # ADD ONLY BREAKOUT STOCK
        # --------------------------------------------------

        worksheet.append([

            stock.date,

            stock.symbol,

            stock.stock_name,

            stock.exchange,

            breakout_level,

            (
                float(stock.stoploss)
                if stock.stoploss is not None
                else None
            ),

            current_price,

            stock.youtuber,

            stock.advisor,

            stock.category

        ])

    # --------------------------------------------------
    # SAVE EXCEL
    # --------------------------------------------------

    output = io.BytesIO()

    workbook.save(output)

    output.seek(0)

    return send_file(

        output,

        as_attachment=True,

        download_name="breakout_stocks.xlsx",

        mimetype=(
            "application/vnd.openxmlformats-"
            "officedocument.spreadsheetml.sheet"
        )
    )

# ============================================================
# HEALTH CHECK
# ============================================================

@app.get("/api/health")
def health():

    try:

        db.session.execute(
            db.text(
                "SELECT 1"
            )
        )

        stock_count = (
            StockMaster.query.count()
        )

        return jsonify({

            "success":
                True,

            "database":
                "connected",

            "stock_count":
                stock_count

        })

    except Exception as error:

        return jsonify({

            "success":
                False,

            "database":
                "error",

            "message":
                str(error)

        }), 500


# ============================================================
# APPLICATION START
# ============================================================

if __name__ == "__main__":

    app.run(

        host="0.0.0.0",

        port=int(

            os.getenv(
                "PORT",
                "5000"
            )

        ),

        debug=True

    )