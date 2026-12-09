"""Stage 12 — Read-Only CoinDCX Account Fee Verification Script.
Reads COINDCX_API_KEY / COINDCX_API_SECRET from environment variables only.
Never prints secrets, never places orders, never writes estimated rates as exact rates.
"""
import json
import os
import requests
import cost_model as cm


def check_public_instrument(pair):
    try:
        r = requests.get(
            "https://api.coindcx.com/exchange/v1/derivatives/futures/data/instrument",
            params={"pair": pair},
            timeout=15,
        )
        r.raise_for_status()
        inst = r.json().get("instrument", {})
        return {
            "pair": pair,
            "source": "public_futures_instrument_api (general, NOT account-specific)",
            "maker_fee_pct": inst.get("maker_fee"),
            "taker_fee_pct": inst.get("taker_fee"),
            "gst_included": True,
            "units": "percent_of_notional",
        }
    except Exception as e:
        return {"pair": pair, "error": str(e)}


def main():
    has_creds = bool(os.environ.get("COINDCX_API_KEY") and os.environ.get("COINDCX_API_SECRET"))
    print("Read-only credentials configured in environment:", has_creds)

    spot_acct = cm.fetch_account_fee_rates("B-BTC_USDT", "spot")
    fut_acct = cm.fetch_account_fee_rates("B-BTC_USDT", "futures")

    print("Account-Specific Spot Result:", json.dumps(spot_acct, indent=2))
    print("Account-Specific Futures Result:", json.dumps(fut_acct, indent=2))

    if not spot_acct["complete"] or not fut_acct["complete"]:
        print(
            "\nLIMITATION: Account-specific Spot/Futures fee rates could not be verified from the API. "
            "Please provide read-only API credentials via environment variables or an official CoinDCX fee statement / trade-history export."
        )

    print("\nPublic General Futures Instrument Info (NOT account-specific):")
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        print(json.dumps(check_public_instrument(pair), indent=2))


if __name__ == "__main__":
    main()
