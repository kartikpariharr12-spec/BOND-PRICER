# corrected_bond_pricer_no_liquidity.py
from math import isclose

# -------------------------
# Input parsing helpers
# -------------------------
def parse_percent(raw, default=None):
    """
    Normalize user input for percentage values.
    Accepts: "6", "6.0", "0.06", "6%", 6
    Returns: value in PERCENT units (e.g., 6.0 for 6%)
    """
    if raw is None:
        return default
    if isinstance(raw, (int, float)):
        v = float(raw)
        if abs(v) < 1.0:
            v = v * 100.0
        return v
    s = str(raw).strip()
    if s == "":
        return default
    percent_flag = s.endswith('%')
    if percent_flag:
        s = s[:-1].strip()
    try:
        v = float(s)
    except:
        return default
    if percent_flag or abs(v) >= 1.0:
        return v
    return v * 100.0

def parse_number(raw, default=None):
    """Parse a float-like input, return float or default."""
    if raw is None:
        return default
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if s == "":
        return default
    try:
        return float(s)
    except:
        return default

# -------------------------
# Rating mapping helper
# -------------------------
def get_rating_from_input(inp):
    """
    Accept either an integer 1..10 or a rating label like 'A', 'BBB-', 'AA+'.
    Only supports ratings up to BBB- (10 items).
    Returns an internal rating_score 1 (best) .. 5 (worst)
    """
    ratings = [
        "AAA", "AA+", "AA", "AA-",
        "A+", "A", "A-",
        "BBB+", "BBB", "BBB-"
    ]
    if inp is None:
        return 3
    # try numeric index (1..10)
    try:
        v = int(float(inp))
        if 1 <= v <= len(ratings):
            idx = v - 1
            i = idx
            if i <= 3:
                return 1
            if 4 <= i <= 6:
                return 2
            if i == 7:
                return 3
            if i == 8:
                return 4
            return 5
    except:
        pass

    try:
        label = str(inp).strip().upper()
        label = label.replace(" ", "").replace("—", "-")
    except:
        return 3

    if label in ratings:
        i = ratings.index(label)
        if i <= 3:
            return 1
        if 4 <= i <= 6:
            return 2
        if i == 7:
            return 3
        if i == 8:
            return 4
        return 5

    try:
        v = int(float(inp))
        if 1 <= v <= 5:
            return v
    except:
        pass

    return 3  # neutral default

# ---------------------------
# Mapping helpers (bps)
# ---------------------------
def credit_rating_to_spread_bps(rating_score):
    """
    rating_score: 1 (best) .. 5 (worst)
    returns spread in basis points (bps) to add to YTM.
    """
    mapping = {1: 25.0, 2: 75.0, 3: 150.0, 4: 225.0, 5: 350.0}
    return mapping.get(rating_score, 150.0)

def inflation_expectation_to_bps(inflation_pct, baseline_inflation=3.0):
    """
    inflation_pct is in percent units (e.g., 6.0 for 6%)
    We'll translate each 1% above baseline to +20 bps.
    """
    diff = inflation_pct - baseline_inflation
    return diff * 20.0

def term_premium_bps(years):
    """5 bps per year (tunable)"""
    return 5.0 * years

# ---------------------------
# Core pricers (same logic)
# ---------------------------
def build_cashflows(face, coupon_rate, freq, years, embedded=None):
    """
    Build list of (period_index, cashflow_amount).
    Rounds freq*years to nearest integer period count.
    """
    periods_raw = freq * years
    periods = int(round(periods_raw))
    if periods <= 0:
        return []
    coupon = face * coupon_rate / freq
    cashflows = [coupon] * (periods - 1) + [coupon + face]
    return list(enumerate(cashflows, start=1))

def price_straight_with_rate(cashflows, per_period_yield):
    if not cashflows:
        return 0.0, None, None, None
    pv_list = [ cf / ((1+per_period_yield)**t) for (t, cf) in cashflows ]
    price = sum(pv_list)
    if isclose(price, 0.0):
        return price, None, None, None
    macaulay = sum([ t * cf / ((1+per_period_yield)**t) for (t, cf) in cashflows ]) / price
    modified = macaulay / (1 + per_period_yield)
    convexity = sum([ cf * t * (t+1) / ((1+per_period_yield)**(t+2)) for (t, cf) in cashflows ]) / price
    return price, macaulay, modified, convexity

def price_callable(cashflows, per_period_yield, call_schedule):
    if not cashflows:
        return 0.0
    price = 0.0
    call_map = {int(cp_t): float(cp) for (cp_t, cp) in (call_schedule or [])}
    for idx, (t, cf) in enumerate(cashflows):
        if t in call_map:
            call_here = call_map[t]
            remaining = cashflows[idx:]
            pv_remaining_at_t = 0.0
            for k_index, (_, rcf) in enumerate(remaining, start=1):
                pv_remaining_at_t += rcf / ((1 + per_period_yield)**(k_index - 1))
            if pv_remaining_at_t > call_here:
                price += call_here / ((1 + per_period_yield)**t)
                return price
        price += cf / ((1 + per_period_yield)**t)
    return price

def price_puttable(cashflows, per_period_yield, put_schedule):
    if not cashflows:
        return 0.0
    price = 0.0
    put_map = {int(pp_t): float(pp) for (pp_t, pp) in (put_schedule or [])}
    for idx, (t, cf) in enumerate(cashflows):
        if t in put_map:
            put_here = put_map[t]
            remaining = cashflows[idx:]
            pv_remaining_at_t = 0.0
            for k_index, (_, rcf) in enumerate(remaining, start=1):
                pv_remaining_at_t += rcf / ((1 + per_period_yield)**(k_index - 1))
            if pv_remaining_at_t < put_here:
                price += put_here / ((1 + per_period_yield)**t)
                return price
        price += cf / ((1 + per_period_yield)**t)
    return price

def price_convertible(cashflows, per_period_yield, convert_ratio, stock_price):
    straight_price, mac, mod, conv = price_straight_with_rate(cashflows, per_period_yield)
    conversion_value = convert_ratio * stock_price
    return max(straight_price, conversion_value), mac, mod, conv

# ---------------------------
# Wrapper
# ---------------------------
def price_bond(face, coupon_rate, freq, years, market_ytm_percent,
               rating_input=None, inflation_input=None,
               embedded=None, call_schedule=None,
               put_schedule=None, convert_ratio=None, stock_price=None):
    # Normalize inputs
    market_ytm_pct = parse_percent(market_ytm_percent, default=6.0)  # percent units
    inflation_pct = parse_percent(inflation_input, default=4.0)

    # rating -> internal 1..5
    rating_score = get_rating_from_input(rating_input)

    # compute bps contributions (liquidity & supply-demand removed)
    bps_credit = credit_rating_to_spread_bps(rating_score)
    bps_infl = inflation_expectation_to_bps(inflation_pct)
    bps_term = term_premium_bps(years)

    total_bps = bps_credit + bps_infl + bps_term
    total_premium = total_bps / 100.0  # convert to percent
    adjusted_ytm_pct = market_ytm_pct + total_premium  # percent units
    adjusted_ytm = adjusted_ytm_pct / 100.0  # decimal
    per_period_yield = adjusted_ytm / freq

    # cashflows
    cashflows = build_cashflows(face, coupon_rate, freq, years, embedded=embedded)

    # embedded features
    price = None
    macaulay = modified = convexity = None

    if embedded and embedded.get("callable", False) and call_schedule:
        price = price_callable(cashflows, per_period_yield, call_schedule)
        straight_price, macaulay, modified, convexity = price_straight_with_rate(cashflows, per_period_yield)
    elif embedded and embedded.get("puttable", False) and put_schedule:
        price = price_puttable(cashflows, per_period_yield, put_schedule)
        straight_price, macaulay, modified, convexity = price_straight_with_rate(cashflows, per_period_yield)
    elif embedded and embedded.get("convertible", False) and (convert_ratio is not None) and (stock_price is not None):
        price, macaulay, modified, convexity = price_convertible(cashflows, per_period_yield, convert_ratio, stock_price)
    else:
        price, macaulay, modified, convexity = price_straight_with_rate(cashflows, per_period_yield)

    return {
        "inputs": {"face": face, "coupon_rate": coupon_rate, "freq": freq, "years": years,
                   "market_ytm_pct": market_ytm_pct},
        "breakdown_bps": {"credit_bps": bps_credit, "inflation_bps": bps_infl,
                          "term_bps": bps_term, "total_bps": total_bps},
        "adjusted_ytm_pct": adjusted_ytm_pct,
        "per_period_yield": per_period_yield,
        "price": price, "macaulay_duration": macaulay,
        "modified_duration": modified, "convexity": convexity
    }

# ---------------------------
# Interactive runner (user-friendly)
# ---------------------------
if __name__ == "__main__":
    print("Simple bond pricer (friendly inputs).")
    face = parse_number(input("Face value (FV) [default 1000]: ") or "1000")
    coupon_pct_input = input("Coupon rate (annual) e.g., 8 or 8% or 0.08 [default 8]: ").strip() or "8"
    coupon_rate = parse_percent(coupon_pct_input) / 100.0  # convert percent->decimal for coupon math
    freq = int(parse_number(input("Coupons per year (freq) [default 2]: ") or "2"))
    years = float(parse_number(input("Years to maturity [default 5]: ") or "5"))
    market_ytm_input = input("Observed market YTM (annual) e.g., 6 or 6% or 0.06 [default 6]: ").strip() or "6"

    # Optional quick-factor inputs
    print("\nS&P-style ratings (choose 1..10 or type label). Options up to BBB-:")
    print("1: AAA   2: AA+   3: AA   4: AA-   5: A+   6: A   7: A-   8: BBB+   9: BBB   10: BBB-")
    rating_input = input("Enter rating index (1-10) or label (e.g., A, BBB-) [default 9]: ").strip() or "9"

    inflation_input = input("Inflation expectation (% per year) [default 4]: ").strip() or "4"

    # embedded features
    embedded = {}
    call_schedule = None
    put_schedule = None
    convert_ratio = None
    stock_price = None

    if input("Is the bond callable? (y/n) [default n]: ").strip().lower() == 'y':
        embedded["callable"] = True
        s = input("Enter call_schedule as period:price pairs comma-separated (e.g., 4:1010,6:1010) [or blank]: ").strip()
        if s:
            call_schedule = []
            for pair in s.split(","):
                p, pr = pair.split(":")
                call_schedule.append((int(p.strip()), float(pr.strip())))

    if input("Is the bond puttable? (y/n) [default n]: ").strip().lower() == 'y':
        embedded["puttable"] = True
        s = input("Enter put_schedule as period:price pairs (e.g., 4:990) [or blank]: ").strip()
        if s:
            put_schedule = []
            for pair in s.split(","):
                p, pr = pair.split(":")
                put_schedule.append((int(p.strip()), float(pr.strip())))

    if input("Is the bond convertible? (y/n) [default n]: ").strip().lower() == 'y':
        embedded["convertible"] = True
        convert_ratio = float(parse_number(input("Conversion ratio (shares per bond) [e.g., 10]: ") or "10"))
        stock_price = float(parse_number(input("Current stock price (per share): ") or "50"))

    result = price_bond(face, coupon_rate, freq, years, market_ytm_input,
                        rating_input=rating_input, inflation_input=inflation_input,
                        embedded=embedded if embedded else None, call_schedule=call_schedule,
                        put_schedule=put_schedule, convert_ratio=convert_ratio, stock_price=stock_price)

    print("\n--- Results ---")
    print(f"Market YTM (input): {result['inputs']['market_ytm_pct']:.6f}%")
    print("Spread breakdown (bps):")
    for k, v in result["breakdown_bps"].items():
        print(f"  {k}: {v:.2f}")
    print(f"Adjusted YTM (annual): {result['adjusted_ytm_pct']:.6f}%")
    print(f"Per-period yield: {result['per_period_yield']*100:.9f}% (per coupon period)")
    print(f"Price: {result['price']:.6f}")
    print(f"Macaulay duration: {result['macaulay_duration']}")
    print(f"Modified duration: {result['modified_duration']}")
    print(f"Convexity: {result['convexity']}")

