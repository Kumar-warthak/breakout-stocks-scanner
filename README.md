# Stock Breakout 3 - Final CRUD Version

## What this version does

- Automatically creates the MySQL database `stock_breakout3` if the MySQL server is reachable.
- Automatically creates `stock_master` on Flask startup.
- No `scan_runs` table.
- No scan-history table.
- Master columns:
  Date, Symbol, Stocks, Exchange, BreakOut Level, StopLoss, Current Price, YouTuber, Advisor, Category.
- Add records from the web UI.
- Edit existing records.
- Delete records.
- Upload CSV or XLSX.
- Existing symbol + exchange is updated during upload instead of duplicated.
- Category dropdown is populated from the database.
- Run Scan fetches prices only for the selected category.
- Successfully fetched current prices are saved in `stock_master.current_price`.
- Download the filtered master data as Excel.

## Start

1. Copy `.env.example` to `.env`.
2. Set MySQL credentials.
3. Make sure MySQL Server is running.
4. Install:
   `pip install -r requirements.txt`
5. Run:
   `python app.py`

You do NOT need to manually create the database or table. The application calls `CREATE DATABASE IF NOT EXISTS` and then `db.create_all()`.

## Upload format

CSV/XLSX headers should be:

Date, Symbol, Stocks, Exchange, BreakOut Level, StopLoss, Current Price, You Tuber, Advisor, Category

The importer also accepts:
- Stock Name instead of Stocks
- breakout_level / breakout
- stop loss
- youtuber / youtube
- current price

## Kite Connect

Run Scan fetches one Kite quote snapshot for the selected category and saves
successful prices to `stock_master.current_price`. Kite's quote endpoint accepts
up to 500 instruments per request; larger selections are split into batches.

Set `KITE_API_KEY` and the current `KITE_ACCESS_TOKEN` in `.env` (or your
deployment's environment). Kite Connect API access must be enabled for your
account. Keep these credentials private and never commit `.env`.

## Deploy to Railway

1. Create a Railway project from this GitHub repository and add a MySQL service.
2. Deploy the web service. Railway uses the root `Procfile` to start Gunicorn
   on the port assigned by the platform.
3. Add these variables to the web service:
   - `SCANNER_PROVIDER=groww`
   - `GROWW_AUTH_MODE=api_key_secret`
   - `GROWW_API_KEY` and `GROWW_API_SECRET` from your Groww Trading API account
   - Link the MySQL service's `MYSQL_URL` variable to the web service. The app
     also accepts its individual values as `MYSQL_HOST`, `MYSQL_PORT`,
     `MYSQL_USER`, `MYSQL_PASSWORD`, and `MYSQL_DATABASE`, or Railway's
     `MYSQLHOST`, `MYSQLPORT`, `MYSQLUSER`, `MYSQLPASSWORD`, and `MYSQLDATABASE`.

Keep Groww and database credentials in Railway's Variables settings, not in
the repository. Once the variables are set, deploy the web service and check
`/api/health` to confirm that the app can connect to its database.

## Groww Trading API

Groww is the default scanner provider. Set `SCANNER_PROVIDER=groww` to use
Groww quotes, or `SCANNER_PROVIDER=kite` to use Kite instead. Groww LTP
requests are sent in batches of up to 50 symbols.

Groww requires an active Trading API subscription. For API key + secret
authentication, set `GROWW_AUTH_MODE=api_key_secret` and provide
`GROWW_API_KEY` and `GROWW_API_SECRET` in `.env`. Groww requires daily approval
for this authentication flow. Alternatively, set `GROWW_AUTH_MODE=totp` and
provide the TOTP token as `GROWW_API_KEY` and its secret as
`GROWW_TOTP_SECRET`. The app generates and caches an access token until its
documented daily expiry at 6:00 AM IST. Keep these credentials private and
never commit `.env`.
