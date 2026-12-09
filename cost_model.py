"""CoinDCX Exact Transaction-Cost System.

- No hardcoded 0.05% default fallback.
- Retrieves account-specific Spot/Futures maker & taker fees when authenticated
  CoinDCX credentials (COINDCX_API_KEY / COINDCX_API_SECRET) are present.
- Uses actual execution-fill fee records whenever available.
- Applies 18% GST only when not already included (never double-counts).
- Calculates entry and exit fees separately; never assumes maker/taker without evidence.
- Keeps slippage, funding, and TDS strictly separate from trading fees.
"""
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
import requests

GST_MULTIPLIER = 1.18


class FeeDataUnavailableError(ValueError):
    """Raised when exact CoinDCX fee rates or execution-type evidence are unavailable."""


@dataclass(frozen=True)
class CostScenario:
    name: str
    market_type: str
    entry_execution: str    # "maker" or "taker"
    exit_execution: str     # "maker" or "taker"
    maker_fee_pct: float
    taker_fee_pct: float
    gst_included: bool      # True if maker/taker rates already include 18% GST
    slippage_pct: float
    funding_rate_pct: float
    tds_pct: float = 0.0    # Separate statutory TDS (e.g., 1% on Spot C2C sell legs)

    def _with_gst(self, rate_pct: float) -> float:
        return apply_gst(rate_pct, gst_included=self.gst_included)

    def entry_fee_pct(self) -> float:
        if self.entry_execution not in ("maker", "taker"):
            raise FeeDataUnavailableError("Entry execution type (maker/taker) is required.")
        base = self.maker_fee_pct if self.entry_execution == "maker" else self.taker_fee_pct
        return self._with_gst(base)

    def exit_fee_pct(self) -> float:
        if self.exit_execution not in ("maker", "taker"):
            raise FeeDataUnavailableError("Exit execution type (maker/taker) is required.")
        base = self.maker_fee_pct if self.exit_execution == "maker" else self.taker_fee_pct
        return self._with_gst(base)

    def entry_slip_pct(self) -> float:
        return 0.0 if self.entry_execution == "maker" else self.slippage_pct

    def exit_slip_pct(self) -> float:
        return 0.0 if self.exit_execution == "maker" else self.slippage_pct


def apply_gst(rate_pct: float, gst_included: bool) -> float:
    """Apply 18% GST only when not already included in the exchange rate."""
    rate = float(rate_pct)
    return rate if gst_included else rate * GST_MULTIPLIER


def fetch_account_fee_rates(pair: str, market_type: str, api_key=None, api_secret=None):
    """Attempt to retrieve account-specific Spot/Futures maker & taker rates from CoinDCX.
    Never silently falls back to hardcoded defaults; marks incomplete when unavailable.
    """
    key = api_key or os.environ.get("COINDCX_API_KEY")
    secret = api_secret or os.environ.get("COINDCX_API_SECRET")
    mtype = str(market_type).lower()

    if not key or not secret:
        return {
            "complete": False,
            "source": "unavailable",
            "maker_fee_pct": None,
            "taker_fee_pct": None,
            "gst_included": None,
            "reason": (
                f"Account-specific CoinDCX {mtype.upper()} fee tier requires authenticated "
                "account credentials (not configured in paper-only mode)."
            ),
        }

    # Read-only authenticated CoinDCX user info / fee-tier query
    try:
        body = {"timestamp": int(time.time() * 1000)}
        payload = json.dumps(body, separators=(",", ":"))
        sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        headers = {"Content-Type": "application/json", "X-AUTH-APIKEY": key, "X-AUTH-SIGNATURE": sig}
        r = requests.post("https://api.coindcx.com/exchange/v1/users/info", data=payload, headers=headers, timeout=15)
        r.raise_for_status()
        data = r.json()
        # Extract fee tier if present on user profile
        if mtype == "futures":
            mk = data.get("futures_maker_fee")
            tk = data.get("futures_taker_fee")
        else:
            mk = data.get("spot_maker_fee")
            tk = data.get("spot_taker_fee")
        if mk is None or tk is None:
            return {
                "complete": False,
                "source": "coindcx_users_info",
                "maker_fee_pct": None,
                "taker_fee_pct": None,
                "gst_included": None,
                "reason": f"CoinDCX account info did not include {mtype.upper()} maker/taker fee fields.",
            }
        return {
            "complete": True,
            "source": "coindcx_account_api",
            "maker_fee_pct": float(mk),
            "taker_fee_pct": float(tk),
            "gst_included": bool(data.get("gst_included", True)),
            "reason": None,
        }
    except Exception as e:
        return {
            "complete": False,
            "source": "coindcx_account_api_error",
            "maker_fee_pct": None,
            "taker_fee_pct": None,
            "gst_included": None,
            "reason": f"Failed to retrieve CoinDCX account fee rates: {e}",
        }


def compute_exact_trade_costs(
    side: str,
    market_type: str,
    entry: float,
    exit_price: float,
    qty: float,
    hold_hours: float = 0.0,
    entry_fill_fee: float = None,
    exit_fill_fee: float = None,
    entry_execution: str = None,
    exit_execution: str = None,
    maker_fee_pct: float = None,
    taker_fee_pct: float = None,
    gst_included: bool = True,
    slippage_pct: float = 0.0,
    funding_rate_pct: float = 0.0,
    tds_pct: float = 0.0,
):
    """Calculate entry/exit fees separately using fill records or verified execution-type rates.
    Raises FeeDataUnavailableError if fee inputs or maker/taker evidence are missing.
    """
    entry_notional = float(entry) * float(qty)
    exit_notional = float(exit_price) * float(qty)
    mtype = str(market_type).lower()

    if entry_fill_fee is not None:
        entry_fee = float(entry_fill_fee)
        entry_source = "execution_fill"
    else:
        if entry_execution not in ("maker", "taker"):
            raise FeeDataUnavailableError("Missing entry execution evidence (maker/taker) and no entry fill fee.")
        raw_rate = maker_fee_pct if entry_execution == "maker" else taker_fee_pct
        if raw_rate is None:
            raise FeeDataUnavailableError(f"Missing verified {entry_execution} fee rate for entry.")
        entry_fee = entry_notional * apply_gst(raw_rate, gst_included) / 100.0
        entry_source = f"verified_{entry_execution}"

    if exit_fill_fee is not None:
        exit_fee = float(exit_fill_fee)
        exit_source = "execution_fill"
    else:
        if exit_execution not in ("maker", "taker"):
            raise FeeDataUnavailableError("Missing exit execution evidence (maker/taker) and no exit fill fee.")
        raw_rate = maker_fee_pct if exit_execution == "maker" else taker_fee_pct
        if raw_rate is None:
            raise FeeDataUnavailableError(f"Missing verified {exit_execution} fee rate for exit.")
        exit_fee = exit_notional * apply_gst(raw_rate, gst_included) / 100.0
        exit_source = f"verified_{exit_execution}"

    entry_slip = 0.0 if entry_execution == "maker" else entry_notional * float(slippage_pct) / 100.0
    exit_slip = 0.0 if exit_execution == "maker" else exit_notional * float(slippage_pct) / 100.0

    funding = 0.0
    if mtype == "futures" and hold_hours > 0:
        periods = float(hold_hours) / 8.0
        sign = 1.0 if side == "LONG" else -1.0
        funding = entry_notional * (float(funding_rate_pct) / 100.0) * periods * sign

    # Statutory TDS kept strictly separate from trading fees (applies on Spot sell leg if configured)
    tds = 0.0
    if mtype == "spot" and float(tds_pct) > 0:
        tds = exit_notional * float(tds_pct) / 100.0

    return {
        "entry_fee": entry_fee,
        "exit_fee": exit_fee,
        "total_fees": entry_fee + exit_fee,
        "entry_fee_source": entry_source,
        "exit_fee_source": exit_source,
        "entry_slippage": entry_slip,
        "exit_slippage": exit_slip,
        "total_slippage": entry_slip + exit_slip,
        "funding": funding,
        "tds": tds,
        "total_cost": entry_fee + exit_fee + entry_slip + exit_slip + funding + tds,
    }


COINDCX_SCENARIOS = {
    "spot_regular_taker_gst": CostScenario(
        name="Spot Regular Taker (incl. 18% GST)",
        market_type="spot",
        entry_execution="taker",
        exit_execution="taker",
        maker_fee_pct=0.17,
        taker_fee_pct=0.17,
        gst_included=False,
        slippage_pct=0.05,
        funding_rate_pct=0.0,
    ),
    "futures_regular_taker_gst": CostScenario(
        name="Futures Regular Taker (incl. 18% GST)",
        market_type="futures",
        entry_execution="taker",
        exit_execution="taker",
        maker_fee_pct=0.02,
        taker_fee_pct=0.05,
        gst_included=False,
        slippage_pct=0.05,
        funding_rate_pct=0.01,
    ),
    "futures_regular_maker_entry_taker_exit_gst": CostScenario(
        name="Futures Regular Maker Entry / Taker Exit (incl. 18% GST)",
        market_type="futures",
        entry_execution="maker",
        exit_execution="taker",
        maker_fee_pct=0.02,
        taker_fee_pct=0.05,
        gst_included=False,
        slippage_pct=0.05,
        funding_rate_pct=0.01,
    ),
}


def compute_trade_costs(scenario: CostScenario, side: str, entry: float, exit_price: float, qty: float, hold_hours: float):
    return compute_exact_trade_costs(
        side=side,
        market_type=scenario.market_type,
        entry=entry,
        exit_price=exit_price,
        qty=qty,
        hold_hours=hold_hours,
        entry_execution=scenario.entry_execution,
        exit_execution=scenario.exit_execution,
        maker_fee_pct=scenario.maker_fee_pct,
        taker_fee_pct=scenario.taker_fee_pct,
        gst_included=scenario.gst_included,
        slippage_pct=scenario.slippage_pct,
        funding_rate_pct=scenario.funding_rate_pct,
        tds_pct=scenario.tds_pct,
    )
