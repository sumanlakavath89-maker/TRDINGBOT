"""Stage 13 — Read-Only Actual CoinDCX Trade-Fee Reconciliation.

Supports:
- Read-only authenticated CoinDCX trade-history endpoints (when env credentials exist).
- Official CoinDCX trade-history CSV import.
- Separate entry/exit fee calculation, multi-currency fee totals, partial-fill
  aggregation, duplicate detection, and strict separation of GST, TDS, slippage, and funding.
- Never substitutes estimated/published fees for missing actual charged fees (reports INCOMPLETE).
"""
import hashlib
import hmac
import json
import os
import time
import pandas as pd
import requests
import db

SPOT_TRADE_HISTORY_URL = "https://api.coindcx.com/exchange/v1/orders/trade_history"
FUTURES_TRADE_HISTORY_URL = "https://api.coindcx.com/exchange/v1/derivatives/futures/trades"


def _signed_post(url, body, api_key, api_secret):
    payload = json.dumps(body, separators=(",", ":"))
    sig = hmac.new(api_secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json", "X-AUTH-APIKEY": api_key, "X-AUTH-SIGNATURE": sig}
    r = requests.post(url, data=payload, headers=headers, timeout=15)
    r.raise_for_status()
    return r.json()


def fetch_coindcx_trade_history(market_type="futures", limit=500, api_key=None, api_secret=None):
    """Read-only fetch of actual CoinDCX fills. Reports INCOMPLETE when credentials are absent."""
    key = api_key or os.environ.get("COINDCX_API_KEY")
    secret = api_secret or os.environ.get("COINDCX_API_SECRET")
    mtype = str(market_type).lower()

    if not key or not secret:
        return {
            "status": "INCOMPLETE",
            "source": "unavailable",
            "fills": [],
            "reason": (
                f"Authenticated CoinDCX credentials unavailable for {mtype.upper()} trade history. "
                "Provide read-only env credentials or import an official CoinDCX trade-history CSV export."
            ),
        }

    url = FUTURES_TRADE_HISTORY_URL if mtype == "futures" else SPOT_TRADE_HISTORY_URL
    try:
        raw = _signed_post(url, {"timestamp": int(time.time() * 1000), "limit": int(limit)}, key, secret)
        if not isinstance(raw, list):
            return {"status": "INCOMPLETE", "source": url, "fills": [], "reason": f"Unexpected response type: {type(raw).__name__}"}
        fills = _normalize_records(raw, default_market_type=mtype)
        return {"status": "COMPLETE" if fills else "INCOMPLETE", "source": url, "fills": fills, "reason": None if fills else "No fills returned."}
    except Exception as e:
        return {"status": "INCOMPLETE", "source": url, "fills": [], "reason": f"API error: {e}"}


def _pick(row, keys, default=None):
    for k in keys:
        if k in row and pd.notna(row[k]) and str(row[k]).strip() != "":
            return row[k]
    return default


def _to_ts(val):
    if val is None:
        return None
    try:
        v = float(val)
        return v / 1000.0 if v > 1e12 else v
    except (TypeError, ValueError):
        return pd.Timestamp(val, tz="UTC").timestamp()


def _normalize_records(records, default_market_type="futures"):
    normalized = []
    seen_ids = set()
    dup_count = 0

    for idx, row in enumerate(records):
        fill_id = str(_pick(row, ["id", "trade_id", "fill_id"], f"row_{idx}"))
        if fill_id in seen_ids:
            dup_count += 1
            continue
        seen_ids.add(fill_id)

        order_id = str(_pick(row, ["order_id", "client_order_id"], fill_id))
        symbol = str(_pick(row, ["symbol", "pair", "market"], ""))
        side = str(_pick(row, ["side", "direction"], "")).upper()
        mtype = str(_pick(row, ["market_type", "account_type"], default_market_type)).lower()
        price = _pick(row, ["price", "exec_price", "fill_price"])
        qty = _pick(row, ["quantity", "qty", "exec_qty", "size"])
        ts = _to_ts(_pick(row, ["timestamp", "created_at", "ts", "time"]))

        maker_raw = _pick(row, ["is_maker", "maker_taker", "role", "liquidity"])
        if maker_raw is None:
            maker_taker = "UNKNOWN"
        elif str(maker_raw).lower() in ("true", "1", "maker", "m"):
            maker_taker = "MAKER"
        elif str(maker_raw).lower() in ("false", "0", "taker", "t"):
            maker_taker = "TAKER"
        else:
            maker_taker = str(maker_raw).upper()

        fee_raw = _pick(row, ["fee_amount", "fee", "commission"])
        missing_fee = fee_raw is None
        fee_amount = float(fee_raw) if not missing_fee else None
        fee_currency = str(_pick(row, ["fee_currency", "commission_asset", "fee_asset"], "UNKNOWN")).upper()

        gst = float(_pick(row, ["gst", "gst_amount"], 0.0))
        tds = float(_pick(row, ["tds", "tds_amount"], 0.0))
        funding = float(_pick(row, ["funding", "funding_fee"], 0.0))
        slippage = float(_pick(row, ["slippage"], 0.0))
        leg = str(_pick(row, ["leg", "position_effect"], "")).upper()

        normalized.append({
            "fill_id": fill_id,
            "order_id": order_id,
            "market": symbol,
            "market_type": mtype,
            "side": side,
            "leg": leg,
            "price": float(price) if price is not None else None,
            "qty": float(qty) if qty is not None else None,
            "timestamp": ts,
            "maker_taker": maker_taker,
            "fee_amount": fee_amount,
            "fee_currency": fee_currency,
            "missing_fee": missing_fee,
            "gst": gst,
            "tds": tds,
            "funding": funding,
            "slippage": slippage,
            "_dup_removed_marker": dup_count,
        })
    return normalized, dup_count


def parse_coindcx_trade_csv(csv_path, default_market_type="futures"):
    """Parse official CoinDCX trade-history CSV export without fabricating missing fees."""
    if not os.path.exists(csv_path):
        return {"status": "INCOMPLETE", "fills": [], "duplicate_fills_removed": 0, "reason": f"CSV not found: {csv_path}"}
    try:
        df = pd.read_csv(csv_path)
    except pd.errors.EmptyDataError:
        return {"status": "INCOMPLETE", "fills": [], "duplicate_fills_removed": 0, "reason": "Empty trade-history CSV."}
    if df.empty:
        return {"status": "INCOMPLETE", "fills": [], "duplicate_fills_removed": 0, "reason": "CSV has 0 fill rows."}

    fills, dups = _normalize_records(df.to_dict("records"), default_market_type=default_market_type)
    missing_cnt = sum(1 for f in fills if f["missing_fee"])
    return {
        "status": "COMPLETE" if missing_cnt == 0 else "INCOMPLETE",
        "fills": fills,
        "duplicate_fills_removed": dups,
        "missing_fee_records": missing_cnt,
        "reason": None if missing_cnt == 0 else f"{missing_cnt} fill(s) are missing actual charged fee amounts.",
    }


def aggregate_partial_fills(fills):
    """Aggregate partial fills sharing the same order_id into execution-level records."""
    if not fills:
        return []
    groups = {}
    for f in fills:
        groups.setdefault(f["order_id"], []).append(f)

    orders = []
    for oid, items in groups.items():
        total_qty = sum(x["qty"] or 0.0 for x in items)
        vwap = (sum((x["price"] or 0.0) * (x["qty"] or 0.0) for x in items) / total_qty) if total_qty > 0 else None
        missing_any = any(x["missing_fee"] for x in items)
        fees_by_ccy = {}
        if not missing_any:
            for x in items:
                ccy = x["fee_currency"]
                fees_by_ccy[ccy] = fees_by_ccy.get(ccy, 0.0) + float(x["fee_amount"])
        orders.append({
            "order_id": oid,
            "fill_count": len(items),
            "market": items[0]["market"],
            "market_type": items[0]["market_type"],
            "side": items[0]["side"],
            "leg": items[0]["leg"],
            "vwap_price": vwap,
            "total_qty": total_qty,
            "timestamp": min((x["timestamp"] for x in items if x["timestamp"] is not None), default=None),
            "maker_taker": items[0]["maker_taker"] if len({x["maker_taker"] for x in items}) == 1 else "MIXED",
            "missing_fee": missing_any,
            "fees_by_currency": fees_by_ccy,
            "gst": sum(x["gst"] for x in items),
            "tds": sum(x["tds"] for x in items),
            "funding": sum(x["funding"] for x in items),
            "slippage": sum(x["slippage"] for x in items),
        })
    return orders


def reconcile_fills_with_db(fills, db_trades=None, duplicate_fills_removed=0):
    """Reconcile actual CoinDCX fill/order records against bot.db trades."""
    if db_trades is None:
        db_trades = db.get_trades()

    if not fills:
        return {
            "status": "INCOMPLETE",
            "reason": "No actual CoinDCX trade-history fills available to reconcile.",
            "matched_orders": [],
            "unmatched_orders": [],
            "unmatched_db_trades": [t["id"] for t in db_trades],
            "duplicate_fills_removed": duplicate_fills_removed,
            "missing_fee_records": 0,
            "entry_fees_by_currency": {},
            "exit_fees_by_currency": {},
            "fee_totals_by_currency": {},
            "tds_total": 0.0,
            "gst_total": 0.0,
            "funding_total": 0.0,
            "slippage_total": 0.0,
            "discrepancies": [],
        }

    orders = aggregate_partial_fills(fills)
    missing_fee_orders = sum(1 for o in orders if o["missing_fee"])

    # Match orders to DB trades by market + market_type + (timestamp/qty proximity)
    used_orders = set()
    matched = []
    discrepancies = []
    unmatched_db = []

    entry_fees_ccy = {}
    exit_fees_ccy = {}
    total_fees_ccy = {}

    for t in db_trades:
        t_pair = t["market"]
        t_mtype = str(t["market_type"]).lower()
        t_qty = float(t["qty"])
        t_open = float(t["opened_at"])
        t_close = float(t["closed_at"]) if t.get("closed_at") else None

        entry_match = None
        exit_match = None
        for idx, o in enumerate(orders):
            if idx in used_orders:
                continue
            if o["market"] != t_pair or o["market_type"] != t_mtype:
                continue
            if o["leg"] == "ENTRY" or (o["leg"] == "" and o["timestamp"] is not None and abs(o["timestamp"] - t_open) <= 300):
                if entry_match is None and o["total_qty"] and abs(o["total_qty"] - t_qty) <= max(1e-6, t_qty * 0.01):
                    entry_match = (idx, o)
                    continue
            if t_close is not None and (o["leg"] == "EXIT" or (o["leg"] == "" and o["timestamp"] is not None and abs(o["timestamp"] - t_close) <= 300)):
                if exit_match is None and o["total_qty"] and abs(o["total_qty"] - t_qty) <= max(1e-6, t_qty * 0.01):
                    exit_match = (idx, o)

        if entry_match is None and exit_match is None:
            unmatched_db.append(t["id"])
            continue

        if entry_match is not None:
            used_orders.add(entry_match[0])
            o_e = entry_match[1]
            for ccy, amt in o_e["fees_by_currency"].items():
                entry_fees_ccy[ccy] = entry_fees_ccy.get(ccy, 0.0) + amt
                total_fees_ccy[ccy] = total_fees_ccy.get(ccy, 0.0) + amt
        if exit_match is not None:
            used_orders.add(exit_match[0])
            o_x = exit_match[1]
            for ccy, amt in o_x["fees_by_currency"].items():
                exit_fees_ccy[ccy] = exit_fees_ccy.get(ccy, 0.0) + amt
                total_fees_ccy[ccy] = total_fees_ccy.get(ccy, 0.0) + amt

        # Check fee discrepancy if same quote currency
        db_fee = float(t.get("fees") or 0.0)
        actual_sum = (
            sum(entry_match[1]["fees_by_currency"].values()) if entry_match and not entry_match[1]["missing_fee"] else 0.0
        ) + (
            sum(exit_match[1]["fees_by_currency"].values()) if exit_match and not exit_match[1]["missing_fee"] else 0.0
        )
        if entry_match and exit_match and not entry_match[1]["missing_fee"] and not exit_match[1]["missing_fee"]:
            diff = actual_sum - db_fee
            if abs(diff) > 1e-6:
                discrepancies.append({
                    "trade_id": t["id"],
                    "db_fees": round(db_fee, 6),
                    "actual_fill_fees": round(actual_sum, 6),
                    "diff": round(diff, 6),
                })

        matched.append({
            "trade_id": t["id"],
            "entry_order_id": entry_match[1]["order_id"] if entry_match else None,
            "exit_order_id": exit_match[1]["order_id"] if exit_match else None,
        })

    unmatched_orders = [o["order_id"] for idx, o in enumerate(orders) if idx not in used_orders]
    status = (
        "COMPLETE"
        if (missing_fee_orders == 0 and not unmatched_orders and not unmatched_db and len(matched) > 0)
        else "INCOMPLETE"
    )

    return {
        "status": status,
        "matched_orders": matched,
        "unmatched_orders": unmatched_orders,
        "unmatched_db_trades": unmatched_db,
        "duplicate_fills_removed": duplicate_fills_removed,
        "missing_fee_records": missing_fee_orders,
        "entry_fees_by_currency": entry_fees_ccy,
        "exit_fees_by_currency": exit_fees_ccy,
        "fee_totals_by_currency": total_fees_ccy,
        "tds_total": round(sum(o["tds"] for o in orders), 6),
        "gst_total": round(sum(o["gst"] for o in orders), 6),
        "funding_total": round(sum(o["funding"] for o in orders), 6),
        "slippage_total": round(sum(o["slippage"] for o in orders), 6),
        "discrepancies": discrepancies,
    }


def _parse_inr_num(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return 0.0
    s = str(val).replace("INR", "").replace(",", "").strip()
    if s in ("", "NA", "None", "-"):
        return 0.0
    return float(s)


def parse_coindcx_tds_csv(csv_path):
    """Parse CoinDCX Quarterly/Total TDS CSV export without double-counting summary rows."""
    df = pd.read_csv(csv_path)
    records = []
    for _, row in df.iterrows():
        created = str(row.get("Created At", "")).strip()
        if not created or created.lower() == "nan" or str(row.get("TDS deducted", "")).strip() == "Total":
            continue
        records.append({
            "source_file": os.path.basename(csv_path),
            "created_at": created,
            "order_type": str(row.get("Order Type", "")).strip(),
            "side": str(row.get("Side", "")).strip(),
            "pair": str(row.get("Crypto Pair / Token name", "")).strip(),
            "order_value_inr": _parse_inr_num(row.get("Order Value")),
            "tds_inr": _parse_inr_num(row.get("TDS (In INR)")),
        })
    return {"records": records, "total_tds_inr": sum(r["tds_inr"] for r in records)}


def parse_coindcx_tds_pdf(pdf_path):
    """Extract Form 16A TDS summary fields from CoinDCX PDF certificate."""
    import pypdf
    reader = pypdf.PdfReader(pdf_path)
    text = "\n".join(p.extract_text() or "" for p in reader.pages)
    import re
    cert_m = re.search(r"Certificate Number:\s*([A-Z0-9]+)", text)
    ay_m = re.search(r"Assessment Year\s*\n?\s*(\d{4}-\d{2})", text)
    q_m = re.search(r"\b(Q[1-4])\s+([A-Z]{8})\s+([\d.]+)\s+([\d.]+)", text)
    tot_m = re.search(r"Total \(Rs\.\)\s*([\d.]+)", text)
    return {
        "source_file": os.path.basename(pdf_path),
        "pages": len(reader.pages),
        "certificate_number": cert_m.group(1) if cert_m else None,
        "assessment_year": ay_m.group(1) if ay_m else None,
        "quarter": q_m.group(1) if q_m else None,
        "receipt_no": q_m.group(2) if q_m else None,
        "total_payment_inr": float(tot_m.group(1)) if tot_m else None,
        "tds_deducted_inr": float(q_m.group(3)) if q_m else None,
        "tds_deposited_inr": float(q_m.group(4)) if q_m else None,
    }


def parse_coindcx_xlsx(xlsx_path):
    """Parse genuine CoinDCX Trade Report XLSX (Instant, Spot, Futures INR-M, Global Futures, Options)."""
    import openpyxl
    wb = openpyxl.load_workbook(xlsx_path, data_only=True, read_only=True)
    fname = os.path.basename(xlsx_path)
    records = []
    missing_fields_summary = []

    def _sheet_rows(name):
        if name not in wb.sheetnames:
            return []
        return [r for r in wb[name].iter_rows(values_only=True) if any(r)]

    # 1. Instant Orders
    rows = _sheet_rows("Instant Orders")
    if rows:
        period = str(rows[0][0]) if rows[0][0] else None
        h_idx = next((i for i, r in enumerate(rows) if r[0] == "Transaction ID"), None)
        if h_idx is not None:
            for r in rows[h_idx + 1:]:
                if not r[0]:
                    continue
                records.append({
                    "source_file": fname, "sheet": "Instant Orders", "period": period,
                    "market_type": "spot_instant", "tx_id": str(r[0]), "market": str(r[1]),
                    "timestamp": str(r[2]), "side": str(r[3]).upper(),
                    "price": float(r[4]) if r[4] is not None else None,
                    "qty": float(r[5]) if r[5] is not None else None,
                    "gross_pnl_inr": 0.0,
                    "fee_inr": float(r[7] or 0.0), "funding_inr": 0.0,
                    "tds_inr": _parse_inr_num(r[9]), "maker_taker": "UNKNOWN",
                })

    # 2. Spot Orders
    rows = _sheet_rows("Spot Orders")
    if rows:
        period = str(rows[0][0]) if rows[0][0] else None
        h_idx = next((i for i, r in enumerate(rows) if r[0] == "Order ID"), None)
        if h_idx is not None:
            for r in rows[h_idx + 1:]:
                if not r[0]:
                    continue
                records.append({
                    "source_file": fname, "sheet": "Spot Orders", "period": period,
                    "market_type": "spot", "tx_id": f"{r[0]}:{r[1]}", "market": str(r[2]),
                    "timestamp": str(r[4]), "side": str(r[5]).upper(),
                    "price": float(r[6]) if r[6] is not None else None,
                    "qty": float(r[7]) if r[7] is not None else None,
                    "gross_pnl_inr": 0.0,
                    "fee_inr": float(r[9] or 0.0), "funding_inr": 0.0,
                    "tds_inr": _parse_inr_num(r[13]), "maker_taker": "UNKNOWN",
                })

    # 3. Futures Orders (INR-M)
    rows = _sheet_rows("Futures Orders (INR-M)")
    if rows:
        period = str(rows[0][0]) if rows[0][0] else None
        h_idx = next((i for i, r in enumerate(rows) if r[0] == "Transaction ID"), None)
        if h_idx is not None:
            fut_cnt = 0
            for r in rows[h_idx + 1:]:
                if not r[0]:
                    continue
                fut_cnt += 1
                tx_type = str(r[4])
                gross_v = float(r[5] or 0.0)
                fee_v = float(r[7] or 0.0)
                is_funding = "funding" in tx_type.lower()
                # Note: CoinDCX 'By Funding' stores funding credit/debit in Gross P&L / Net P&L with Fees=0
                records.append({
                    "source_file": fname, "sheet": "Futures Orders (INR-M)", "period": period,
                    "market_type": "futures", "tx_id": str(r[0]), "market": str(r[1]),
                    "timestamp": str(r[3]), "side": tx_type.upper(),
                    "price": None, "qty": None,
                    "gross_pnl_inr": 0.0 if is_funding else gross_v,
                    "fee_inr": 0.0 if is_funding else fee_v,
                    "funding_inr": gross_v if is_funding else 0.0,
                    "tds_inr": 0.0, "maker_taker": "UNKNOWN",
                })
            if fut_cnt > 0:
                missing_fields_summary.append(
                    f"{fname} [Futures Orders (INR-M)]: {fut_cnt} rows lack fill price, quantity, and maker/taker classification."
                )

    # 4. Global Futures
    rows = _sheet_rows("Global Futures")
    if rows:
        period = str(rows[0][0]) if rows[0][0] else None
        h_idx = next((i for i, r in enumerate(rows) if r[0] == "Transaction ID"), None)
        if h_idx is not None:
            for r in rows[h_idx + 1:]:
                if not r[0]:
                    continue
                records.append({
                    "source_file": fname, "sheet": "Global Futures", "period": period,
                    "market_type": "global_futures", "tx_id": str(r[0]), "market": str(r[1]),
                    "timestamp": str(r[3]), "side": str(r[4]).upper(),
                    "price": None, "qty": None,
                    "gross_pnl_inr": float(r[5] or 0.0),
                    "fee_inr": float(r[6] or 0.0), "funding_inr": 0.0,
                    "tds_inr": 0.0, "maker_taker": "UNKNOWN",
                })

    # 5. Options Orders (INR-M)
    rows = _sheet_rows("Options Orders (INR-M)")
    if rows:
        period = str(rows[0][0]) if rows[0][0] else None
        h_idx = next((i for i, r in enumerate(rows) if r[0] == "Position ID"), None)
        if h_idx is not None:
            for r in rows[h_idx + 1:]:
                if not r[0]:
                    continue
                records.append({
                    "source_file": fname, "sheet": "Options Orders (INR-M)", "period": period,
                    "market_type": "options", "tx_id": str(r[0]), "market": str(r[1]),
                    "timestamp": str(r[5]), "side": str(r[3] or "SETTLEMENT").upper(),
                    "price": float(r[6]) if r[6] is not None else None,
                    "qty": float(r[4]) if r[4] is not None else None,
                    "gross_pnl_inr": float(r[12] or 0.0),
                    "fee_inr": float(r[10] or 0.0) + float(r[11] or 0.0), "funding_inr": 0.0,
                    "tds_inr": 0.0, "maker_taker": "UNKNOWN",
                })

    wb.close()
    return {"source_file": fname, "records": records, "missing_fields": missing_fields_summary}


def reconcile_coindcx_exports(xlsx_paths, tds_csv_paths, pdf_paths, db_trades=None):
    """Import all genuine CoinDCX XLSX, TDS CSV, and Form 16A PDF reports without double counting."""
    if db_trades is None:
        db_trades = db.get_trades()

    seen_tx = set()
    unique_records = []
    dup_tx = 0
    missing_fields = []
    per_file_counts = {}

    for xp in xlsx_paths:
        parsed = parse_coindcx_xlsx(xp)
        missing_fields.extend(parsed["missing_fields"])
        per_file_counts[parsed["source_file"]] = len(parsed["records"])
        for rec in parsed["records"]:
            key = (rec["sheet"], rec["tx_id"])
            if key in seen_tx:
                dup_tx += 1
                continue
            seen_tx.add(key)
            unique_records.append(rec)

    # Deduplicate TDS CSV rows across Q3, Q4, and Total
    seen_tds = set()
    unique_tds = []
    dup_tds = 0
    for cp in tds_csv_paths:
        parsed = parse_coindcx_tds_csv(cp)
        per_file_counts[os.path.basename(cp)] = len(parsed["records"])
        for r in parsed["records"]:
            key = (r["created_at"], r["order_type"], r["side"], r["pair"], round(r["order_value_inr"], 8))
            if key in seen_tds:
                dup_tds += 1
                continue
            seen_tds.add(key)
            unique_tds.append(r)

    pdf_summaries = [parse_coindcx_tds_pdf(pp) for pp in pdf_paths]

    by_mtype = {}
    for rec in unique_records:
        mt = rec["market_type"]
        by_mtype.setdefault(mt, {"records": 0, "fees_inr": 0.0, "funding_inr": 0.0, "tds_inr": 0.0, "gross_pnl_inr": 0.0})
        by_mtype[mt]["records"] += 1
        by_mtype[mt]["fees_inr"] += rec["fee_inr"]
        by_mtype[mt]["funding_inr"] += rec["funding_inr"]
        by_mtype[mt]["tds_inr"] += rec["tds_inr"]
        by_mtype[mt]["gross_pnl_inr"] += rec["gross_pnl_inr"]

    for mt in by_mtype:
        for k in ("fees_inr", "funding_inr", "tds_inr", "gross_pnl_inr"):
            by_mtype[mt][k] = round(by_mtype[mt][k], 6)

    return {
        "per_file_raw_counts": per_file_counts,
        "unique_trade_records": len(unique_records),
        "duplicate_trade_records_removed": dup_tx,
        "unique_tds_csv_records": len(unique_tds),
        "duplicate_tds_csv_records_removed": dup_tds,
        "deduplicated_tds_csv_total_inr": round(sum(r["tds_inr"] for r in unique_tds), 6),
        "pdf_certificates": pdf_summaries,
        "summary_by_market_type": by_mtype,
        "total_fees_inr": round(sum(r["fee_inr"] for r in unique_records), 6),
        "total_funding_inr": round(sum(r["funding_inr"] for r in unique_records), 6),
        "total_tds_xlsx_inr": round(sum(r["tds_inr"] for r in unique_records), 6),
        "unmatched_exchange_records": len(unique_records),
        "unmatched_db_trades": len(db_trades),
        "missing_fields": missing_fields,
    }
