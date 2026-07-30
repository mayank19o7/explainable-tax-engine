"""
Pure tax calculation logic. No Streamlit, no UI - just Python functions.

Keeping this separate means:
- You can test/run it directly, with no browser involved.
- Later, the UI file just calls these functions; it doesn't need to
  know HOW tax is calculated, only WHAT the answer is.
"""

# ---------------------------------------------------------------
# Deduction/exemption limits (all in ₹, annual). Most are FY 2024-25
# rules that haven't changed since (80C, 80D, HRA, etc.) - New Regime
# slabs and its 87A rebate are the exception, updated for FY 2025-26+
# per Budget 2025. See individual constants/docstrings for specifics.
# Kept as named constants (rather than buried inside functions) so
# they're easy to find, reuse, and eventually override per-year.
# ---------------------------------------------------------------
LIMIT_80C = 150000
LIMIT_80CCD_1B = 50000
LIMIT_80D_NORMAL = 25000
LIMIT_80D_SENIOR_CITIZEN = 50000
LIMIT_80TTA = 10000  # non-seniors: savings account interest only
LIMIT_80TTB_SENIOR = 50000  # seniors: ALL interest (savings + FD + post office etc.)

EMPLOYER_NPS_RATE_PRIVATE = 0.10  # 80CCD(2) cap: 10% of Basic (private-sector employer)
EMPLOYER_NPS_RATE_GOVT = (
    0.14  # 80CCD(2) cap: 14% of Basic (Central/State Govt employer)
)

HRA_RENT_THRESHOLD_RATE = 0.10  # rent paid minus 10% of Basic
HRA_METRO_RATE = 0.50
HRA_NON_METRO_RATE = 0.40

# Standard deduction differs by regime (Budget 2024 revision) and,
# for New Regime, by year too - see TAX_RULES_BY_YEAR below for the
# year-specific values actually used in calculations. These flat
# constants are kept for backward compatibility and simply mirror
# the latest supported year.
STANDARD_DEDUCTION_OLD_REGIME = 50000
STANDARD_DEDUCTION_NEW_REGIME = 75000

# ---------------------------------------------------------------
# Year-specific tax rules. New Regime slabs and its 87A rebate have
# changed almost every year via Budget announcements; everything else
# (Old Regime slabs, 80C/80D/HRA limits, etc.) has stayed the same
# across all of these years, so only what actually varies is stored
# per-year here.
# ---------------------------------------------------------------
TAX_RULES_BY_YEAR = {
    "FY 2023-24": {
        "ay_label": "AY 2024-25",
        "new_regime_slabs": [
            (300000, 0.00),
            (600000, 0.05),
            (900000, 0.10),
            (1200000, 0.15),
            (1500000, 0.20),
            (float("inf"), 0.30),
        ],
        "standard_deduction_new": 50000,  # first year New Regime got a standard deduction at all
        "standard_deduction_old": 50000,
        "rebate_new_threshold": 700000,
        "rebate_new_cap": 25000,
        "rebate_old_threshold": 500000,
        "rebate_old_cap": 12500,
    },
    "FY 2024-25": {
        "ay_label": "AY 2025-26",
        "new_regime_slabs": [
            (300000, 0.00),
            (700000, 0.05),
            (1000000, 0.10),
            (1200000, 0.15),
            (1500000, 0.20),
            (float("inf"), 0.30),
        ],
        "standard_deduction_new": 75000,  # Budget 2024 raised it from 50,000
        "standard_deduction_old": 50000,
        "rebate_new_threshold": 700000,
        "rebate_new_cap": 25000,
        "rebate_old_threshold": 500000,
        "rebate_old_cap": 12500,
    },
    "FY 2025-26": {
        "ay_label": "AY 2026-27",
        "new_regime_slabs": [
            (400000, 0.00),
            (800000, 0.05),
            (1200000, 0.10),
            (1600000, 0.15),
            (2000000, 0.20),
            (2400000, 0.25),
            (float("inf"), 0.30),
        ],
        "standard_deduction_new": 75000,
        "standard_deduction_old": 50000,
        "rebate_new_threshold": 1200000,  # Budget 2025 raised this from 700,000
        "rebate_new_cap": 60000,  # ... and this from 25,000
        "rebate_old_threshold": 500000,
        "rebate_old_cap": 12500,
    },
}

# Budget 2026 made no changes to New Regime slabs or rebate - same
# rules as FY 2025-26, just a new year/AY label.
TAX_RULES_BY_YEAR["FY 2026-27"] = {
    **TAX_RULES_BY_YEAR["FY 2025-26"],
    "ay_label": "AY 2027-28",
}

# Dropdown options, oldest to newest.
TAX_YEARS = list(TAX_RULES_BY_YEAR.keys())
DEFAULT_TAX_YEAR = "FY 2025-26"  # current AY


def get_tax_rules(fiscal_year: str) -> dict:
    """
    Looks up the rules dict for a given FY label (e.g. "FY 2025-26").
    Falls back to DEFAULT_TAX_YEAR if the label isn't recognized,
    rather than raising an error - keeps callers simple.
    """
    return TAX_RULES_BY_YEAR.get(fiscal_year, TAX_RULES_BY_YEAR[DEFAULT_TAX_YEAR])


# (upper limit of slab, tax rate for that slab) - New Regime, latest
# year. Kept for backward compatibility; calculate_new_regime_tax()
# actually looks up the year-specific table above via fiscal_year.
NEW_REGIME_SLABS = TAX_RULES_BY_YEAR[DEFAULT_TAX_YEAR]["new_regime_slabs"]

# Old Regime slabs vary by the taxpayer's own age - only the basic
# exemption limit changes (rates stay 5%/20%/30%); New Regime slabs
# above are the same for every age group, so there's only one table.
AGE_CATEGORY_BELOW_60 = "below_60"
AGE_CATEGORY_SENIOR = "senior"  # 60 to below 80
AGE_CATEGORY_SUPER_SENIOR = "super_senior"  # 80 and above

OLD_REGIME_SLABS_BELOW_60 = [
    (250000, 0.00),
    (500000, 0.05),
    (1000000, 0.20),
    (float("inf"), 0.30),
]

OLD_REGIME_SLABS_SENIOR = [
    (300000, 0.00),
    (500000, 0.05),
    (1000000, 0.20),
    (float("inf"), 0.30),
]

OLD_REGIME_SLABS_SUPER_SENIOR = [
    (500000, 0.00),
    (1000000, 0.20),
    (float("inf"), 0.30),
]

OLD_REGIME_SLABS_BY_AGE = {
    AGE_CATEGORY_BELOW_60: OLD_REGIME_SLABS_BELOW_60,
    AGE_CATEGORY_SENIOR: OLD_REGIME_SLABS_SENIOR,
    AGE_CATEGORY_SUPER_SENIOR: OLD_REGIME_SLABS_SUPER_SENIOR,
}

# Kept for backward compatibility - the below-60 table, same as before
# age-based slabs were added.
OLD_REGIME_SLABS = OLD_REGIME_SLABS_BELOW_60


HEALTH_EDUCATION_CESS_RATE = 0.04  # 4%, same rate for both regimes


def calculate_cess(
    tax_amount: float, rate: float = HEALTH_EDUCATION_CESS_RATE
) -> float:
    """
    Health & Education Cess: a flat 4% surcharge on top of your
    computed tax (not on your income - on the TAX itself).
    Same rate applies to both Old and New Regime.

    Applied AFTER any rebate (e.g. Section 87A) and any surcharge - so
    the 4% is computed on (tax - rebate + surcharge), not on the raw
    slab tax alone.
    """
    return round(tax_amount * rate, 2)


def calculate_balance_tax_payable(
    net_tax_liability: float, tax_already_paid: float
) -> float:
    """
    What's left to settle at ITR filing time. Positive = additional
    tax payable (e.g. TDS was deducted assuming fewer deductions/less
    income than your final computation shows); negative = refund due.
    """
    return round(net_tax_liability - tax_already_paid, 2)


def round_up_to_10(amount: float) -> float:
    """
    Sections 288A and 288B of the Income Tax Act: taxable income must
    both be rounded up to the ₹10.

    Two steps, matching the law exactly:
      1. Ignore paise - round to the nearest whole rupee first.
         (This also fixes floating-point noise from earlier float
         subtraction, e.g. 2372394.9999996 instead of a clean
         2372395.0 - without this step, checking the tens digit
         on the noisy value gives the WRONG answer.)
      2. Round that whole-rupee amount to the nearest 10, using
         "round up" - if the last digit is not 0, round UP to the next 10;
         otherwise leave it as is. Python's built-in round() won't do
         this correctly for this case, so we compute it manually.
    """
    whole_rupees = round(amount)  # step 1: ignore paise, fix float noise
    remainder = whole_rupees % 10  # step 2: round to nearest 10
    if remainder > 0:
        return float(whole_rupees - remainder + 10)
    return float(whole_rupees)


# Section 87A rebate: below a taxable income threshold, you get a
# rebate that can zero out your tax entirely. Thresholds and rebate
# caps differ by regime. New Regime values below are FY 2025-26+
# (Budget 2025 raised these from the old ₹7L/₹25,000; Budget 2026
# kept them unchanged). Old Regime has never had a Budget revision.
REBATE_87A_INCOME_LIMIT_OLD_REGIME = 500000
REBATE_87A_MAX_AMOUNT_OLD_REGIME = 12500

REBATE_87A_INCOME_LIMIT_NEW_REGIME = 1200000
REBATE_87A_MAX_AMOUNT_NEW_REGIME = 60000


def calculate_87a_rebate(
    taxable_income: float,
    tax: float,
    is_new_regime: bool,
    fiscal_year: str = DEFAULT_TAX_YEAR,
) -> float:
    """
    Section 87A rebate: at/below the threshold, tax is reduced to zero
    (capped at max_rebate). Just above it, marginal relief tapers the
    rebate so net tax never rises by more than the excess income itself
    - avoiding a hard cliff at the threshold. Threshold and cap are
    year-specific for New Regime (see TAX_RULES_BY_YEAR); Old Regime's
    have never changed across supported years.
    """
    rules = get_tax_rules(fiscal_year)
    if is_new_regime:
        income_limit = rules["rebate_new_threshold"]
        max_rebate = rules["rebate_new_cap"]
    else:
        income_limit = rules["rebate_old_threshold"]
        max_rebate = rules["rebate_old_cap"]

    if taxable_income <= income_limit:
        return round(min(tax, max_rebate), 2)

    # Marginal relief zone: income is above the threshold. Cap the
    # rebate so net tax (tax - rebate) never exceeds the excess income.
    excess_income = taxable_income - income_limit
    if tax > excess_income:
        return round(tax - excess_income, 2)
    return 0.0


# Surcharge: extra % on top of the tax itself (not income), for
# taxable income above ₹50L. New Regime caps at 25% (Budget 2023 -
# no 37% slab); Old Regime keeps the 37% slab beyond ₹5Cr.
# Each entry: (income threshold, flat rate applied to the whole tax).
SURCHARGE_BRACKETS_OLD_REGIME = [
    (5000000, 0.10),
    (10000000, 0.15),
    (20000000, 0.25),
    (50000000, 0.37),
]

SURCHARGE_BRACKETS_NEW_REGIME = [
    (5000000, 0.10),
    (10000000, 0.15),
    (20000000, 0.25),
]


def calculate_surcharge(
    taxable_income: float,
    tax_before_surcharge: float,
    is_new_regime: bool,
    tax_calculator,
) -> float:
    """
    Surcharge above ₹50L taxable income: a flat % of the tax itself,
    based on which bracket the income falls in.

    `tax_calculator` recomputes tax at the threshold (e.g.
    calculate_new_regime_tax, or calculate_old_regime_tax bound to
    age_category) - needed for the marginal relief check below.

    Marginal relief: caps (tax + surcharge) so crossing a threshold by
    ₹1 never costs more than ₹1 extra, same idea as 87A above.
    """
    brackets = (
        SURCHARGE_BRACKETS_NEW_REGIME
        if is_new_regime
        else SURCHARGE_BRACKETS_OLD_REGIME
    )

    applicable_rate = 0.0
    applicable_threshold = None
    previous_rate = 0.0
    for threshold, rate in brackets:
        if taxable_income > threshold:
            previous_rate = applicable_rate
            applicable_rate = rate
            applicable_threshold = threshold
        else:
            break

    if applicable_threshold is None:
        return 0.0  # at or below ₹50L - no surcharge at all

    surcharge = round(tax_before_surcharge * applicable_rate, 2)
    total_with_surcharge = tax_before_surcharge + surcharge

    # Marginal relief: cap total (tax + surcharge) at what it would
    # have been at the threshold (using the bracket BELOW - i.e. the
    # rate that applied just before crossing) plus the excess income.
    tax_at_threshold = tax_calculator(applicable_threshold)
    max_total_with_surcharge = tax_at_threshold * (1 + previous_rate) + (
        taxable_income - applicable_threshold
    )

    if total_with_surcharge > max_total_with_surcharge:
        relieved_surcharge = max_total_with_surcharge - tax_before_surcharge
        return round(max(relieved_surcharge, 0.0), 2)

    return surcharge


def calculate_slab_tax(taxable_income: float, slabs: list) -> float:
    """
    Generic progressive slab-tax calculator: walks through `slabs`
    (a list of (upper_limit, rate) tuples, in ascending order) and
    taxes each portion of income at its own bracket's rate.

    Both New Regime and Old Regime use this same logic - only the
    slab table differs, so it lives here once instead of being
    duplicated per regime.
    """
    tax = 0.0
    previous_limit = 0

    for limit, rate in slabs:
        if taxable_income > previous_limit:
            # amount of income that falls INSIDE this slab
            slab_income = min(taxable_income, limit) - previous_limit
            tax += slab_income * rate
            previous_limit = limit
        else:
            break  # no more income to tax, stop looping

    return round(tax, 2)


def calculate_new_regime_tax(
    taxable_income: float, fiscal_year: str = DEFAULT_TAX_YEAR
) -> float:
    """
    Calculates tax using India's New Regime slabs for the given
    fiscal year (e.g. "FY 2025-26") - see TAX_RULES_BY_YEAR for
    supported years. Defaults to the current year if omitted.
    """
    slabs = get_tax_rules(fiscal_year)["new_regime_slabs"]
    return calculate_slab_tax(taxable_income, slabs)


def calculate_old_regime_tax(
    taxable_income: float, age_category: str = AGE_CATEGORY_BELOW_60
) -> float:
    """
    Calculates tax using the Old Regime slabs (FY 2024-25 rules,
    unchanged since - Old Regime hasn't had a Budget revision).
    The basic exemption limit depends on the taxpayer's own age -
    `age_category` must be one of AGE_CATEGORY_BELOW_60 (default),
    AGE_CATEGORY_SENIOR (60 to below 80), or AGE_CATEGORY_SUPER_SENIOR
    (80+). New Regime has no such distinction - every age uses
    NEW_REGIME_SLABS.
    """
    slabs = OLD_REGIME_SLABS_BY_AGE.get(age_category, OLD_REGIME_SLABS_BELOW_60)
    return calculate_slab_tax(taxable_income, slabs)


def calculate_hra_exemption(
    basic: float,
    hra_received: float,
    rent_paid: float,
    is_metro: bool,
) -> float:
    """
    Calculates HRA exemption under Section 10(13A) - Old Regime only.
    (New Regime doesn't allow HRA exemption at all.)

    Exemption = LEAST of:
      1. Actual HRA received
      2. Rent paid minus 10% of basic salary
      3. 50% of basic (metro cities) or 40% of basic (non-metro)

    'is_metro' is a bool (True/False) - a simple on/off switch.
    Metro cities for this rule: Delhi, Mumbai, Kolkata, Chennai.
    """

    option_1 = hra_received
    option_2 = max(
        0, rent_paid - (HRA_RENT_THRESHOLD_RATE * basic)
    )  # can't go negative
    option_3 = basic * (HRA_METRO_RATE if is_metro else HRA_NON_METRO_RATE)

    exemption = min(option_1, option_2, option_3)
    return round(exemption, 2)


def distribute_evenly(total: float, num_parts: int) -> list:
    """
    Splits `total` into `num_parts` whole-rupee amounts that sum EXACTLY
    back to round(total) - avoids the classic rounding-drift bug where
    independently rounding each part (e.g. round(total/12) applied 12
    times) can under- or over-count the true total by a few rupees.
    ₹2,500 / 12 = ₹208.33 -> naive rounding gives 208x12 = ₹2,496, a
    ₹4 shortfall. This instead gives most months the base amount and
    the leftover rupees to the first few months, so it sums exactly -
    which also happens to mirror how real payroll systems often show
    Professional Tax as e.g. ₹200 for 11 months and ₹300 for 1 month.
    """
    total = round(total)
    base = total // num_parts
    remainder = total - base * num_parts
    return [base + 1 if i < remainder else base for i in range(num_parts)]


# Indian financial year runs April to March, not January to December.
FISCAL_MONTHS = [
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
    "Jan",
    "Feb",
    "Mar",
]


def calculate_80c_deduction(invested_amount: float) -> float:
    """
    Section 80C: PF, LIC, ELSS, etc. Old Regime only.
    Capped at ₹1,50,000 regardless of how much you actually invest.
    """
    return round(min(invested_amount, LIMIT_80C), 2)


def calculate_80ccd_1b_deduction(nps_invested_amount: float) -> float:
    """
    Section 80CCD(1B): additional NPS investment, ON TOP OF 80C's
    ₹1,50,000 - a separate ₹50,000 bucket. Old Regime only.
    """
    return round(min(nps_invested_amount, LIMIT_80CCD_1B), 2)


def compute_taxable_income(
    gross_salary: float,
    standard_deduction: float,
    allowances_u_s_11: float = 0,
    other_source_income: float = 0,
    house_property_income: float = 0,
    professional_tax: float = 0,
    hra_exemption: float = 0,
    deduction_80c: float = 0,
    deduction_80ccd_1b: float = 0,
    deduction_80ccd_2: float = 0,
    deduction_80g: float = 0,
    deduction_80d: float = 0,
    deduction_80tta_ttb: float = 0,
) -> float:
    """
    Combines everything we've built so far into one taxable income number.

    This is a plain aggregator - it doesn't decide WHAT numbers go in
    (that's the caller's job, e.g. passing hra_exemption=0 for New Regime
    since HRA isn't allowed there). It just adds/subtracts what it's given.

    `other_source_income` (e.g. savings/FD interest under "Income from
    Other Sources") is ADDED to gross salary - it's taxable in BOTH
    regimes. `deduction_80tta_ttb` is the deduction claimed against that
    interest income - Old Regime only, so callers should pass 0 for
    New Regime.

    `house_property_income` can be POSITIVE (net rental income after
    deductions) or NEGATIVE (a loss, e.g. from self-occupied home loan
    interest) - adding it handles both directions. Callers are
    responsible for applying the regime-specific set-off cap first
    (see calculate_house_property_income()) - this function just adds
    whatever final figure it's given.

    All default to 0 so you can call this for New Regime with just
    gross_salary, standard_deduction, other_source_income (still
    taxable), and deduction_80ccd_2 (the one deduction New Regime
    does allow).
    """
    taxable = (
        gross_salary
        + other_source_income
        + house_property_income
        - standard_deduction
        - professional_tax
        - hra_exemption
        - allowances_u_s_11
        - deduction_80c
        - deduction_80ccd_1b
        - deduction_80ccd_2
        - deduction_80g
        - deduction_80d
        - deduction_80tta_ttb
    )
    taxable = max(0, taxable)  # taxable income can't go negative
    return round_up_to_10(round(taxable, 2))  # Section 288A rounding


def calculate_80ccd_2_deduction(
    employer_nps_contribution: float,
    basic_salary: float,
    is_government_employee: bool = False,
    is_new_regime: bool = False,
) -> float:
    """
    Section 80CCD(2): EMPLOYER's contribution to NPS (not your own).
    Unlike every other deduction so far, this is allowed in BOTH
    Old and New Regime - see the plan doc's Regime Rule Engine section.

    Capped at the LOWER of the actual employer contribution or a
    percentage of Basic Salary:
    - Old Regime: 14% for Central/State Government employers,
      10% for every other (private-sector) employer.
    - New Regime: 14% for EVERYONE, government or private
      (this is the one case where the New Regime cap is more
      generous than the Old Regime cap for private-sector employees).
    """
    if is_new_regime or is_government_employee:
        rate = EMPLOYER_NPS_RATE_GOVT
    else:
        rate = EMPLOYER_NPS_RATE_PRIVATE
    limit = rate * basic_salary
    return round(min(employer_nps_contribution, limit), 2)


def calculate_80d_deduction(
    premium_self_family: float,
    premium_parents: float = 0,
    self_senior_citizen: bool = False,
    parents_senior_citizen: bool = False,
) -> float:
    """
    Section 80D: health insurance premiums. Old Regime only.

    Two separate buckets, each capped on its own (not combined):
      - Self + family: ₹25,000 normally, ₹50,000 if self is a senior citizen (60+).
      - Parents: ₹25,000 normally, ₹50,000 if parents are senior citizens (60+).

    So a taxpayer with senior citizen parents could claim up to
    ₹25,000 (self) + ₹50,000 (senior parents) = ₹75,000 total.
    """
    limit_self = LIMIT_80D_SENIOR_CITIZEN if self_senior_citizen else LIMIT_80D_NORMAL
    limit_parents = (
        LIMIT_80D_SENIOR_CITIZEN if parents_senior_citizen else LIMIT_80D_NORMAL
    )

    deduction_self = min(premium_self_family, limit_self)
    deduction_parents = min(premium_parents, limit_parents)

    return round(deduction_self + deduction_parents, 2)


def calculate_80g_deduction(donation_amount: float, fully_exempt: bool = True) -> float:
    """
    Section 80G: donations. Old Regime only.

    SIMPLIFIED for now: real 80G has multiple categories (50% or 100%
    exempt, with or without a "qualifying limit" based on adjusted
    gross income). We're only handling the simple 100%-exempt,
    no-qualifying-limit case (e.g. PM CARES-style funds) for now.
    `fully_exempt=False` gives a rough 50% category as a placeholder.
    """
    if fully_exempt:
        return round(donation_amount, 2)
    return round(donation_amount * 0.5, 2)


def calculate_80tta_ttb_deduction(
    savings_interest: float,
    fd_interest: float = 0,
    other_interest: float = 0,
    is_senior_citizen: bool = False,
) -> float:
    """
    Sections 80TTA / 80TTB: deduction on interest income from a
    savings/FD account. Old Regime only - New Regime allows neither.

    The two sections are mutually exclusive per taxpayer, based on age:
      - 80TTA (non-seniors): ONLY savings account interest is eligible
        (FD/post office interest is NOT), capped at ₹10,000.
      - 80TTB (seniors, 60+): ALL interest income is eligible - savings,
        FD, post office, etc. - capped at ₹50,000 (and since this is
        more generous, it replaces 80TTA for seniors rather than
        stacking with it).
    """
    if is_senior_citizen:
        total_interest = savings_interest + fd_interest + other_interest
        return round(min(total_interest, LIMIT_80TTB_SENIOR), 2)
    return round(min(savings_interest, LIMIT_80TTA), 2)


# ---------------------------------------------------------------
# House Property income - Section 24(b) home loan interest
# ---------------------------------------------------------------
# Self-Occupied Property (SOP): Annual Value is NIL (you don't pay
# yourself rent), so the only thing that happens is an interest
# deduction, which turns into a LOSS since there's no income to net
# it against. The cap depends on whether construction finished within
# 5 years of taking the loan.
LIMIT_24B_SOP_FULL = 200000  # construction completed within 5 years
LIMIT_24B_SOP_DELAYED = (
    30000  # not completed within 5 years, pre-1999 loan, or a repair/renovation loan
)

# Section 71(3A): a house property LOSS (from any combination of
# properties) can only offset up to this much of your OTHER income
# (salary, other sources, etc.) in a single year - Old Regime only.
# Any loss beyond this carries forward up to 8 assessment years,
# settable only against future house property income.
LIMIT_HOUSE_PROPERTY_LOSS_SETOFF = 200000

# Let-Out Property (LOP): flat maintenance allowance regardless of
# actual expenses, applied to Net Annual Value (rent minus municipal
# taxes) before interest is deducted.
LET_OUT_STANDARD_DEDUCTION_RATE = 0.30


def calculate_self_occupied_property_income(
    interest_paid: float,
    construction_completed_within_5_years: bool,
    is_new_regime: bool,
) -> float:
    """
    Self-occupied property: Annual Value is NIL, so income = -(interest
    deduction claimed). Always <= 0 (a loss or zero, never positive).

    New Regime disallows this deduction ENTIRELY - not capped lower,
    just not available at all. Old Regime caps at ₹2,00,000 if
    construction finished within 5 years of the loan, else ₹30,000.
    """
    if is_new_regime:
        return 0.0
    cap = (
        LIMIT_24B_SOP_FULL
        if construction_completed_within_5_years
        else LIMIT_24B_SOP_DELAYED
    )
    return -round(min(interest_paid, cap), 2)


def calculate_let_out_property_income(
    annual_rent_received: float,
    municipal_taxes_paid: float,
    interest_paid: float,
) -> float:
    """
    Let-out property: Gross Annual Value (simplified here to actual
    rent received/receivable - real law technically compares this
    against "expected rent" based on municipal/fair/standard rent in
    some cases, which we're not modeling) minus municipal taxes gives
    Net Annual Value; minus a flat 30% standard deduction (regardless
    of actual maintenance spend); minus the FULL interest paid, with
    NO cap - unlike self-occupied property, this applies identically
    in both regimes, since it's an expense against rental income, not
    a personal deduction. Can be negative (a loss).
    """
    gross_annual_value = annual_rent_received
    net_annual_value = gross_annual_value - municipal_taxes_paid
    standard_deduction = LET_OUT_STANDARD_DEDUCTION_RATE * net_annual_value
    income = net_annual_value - standard_deduction - interest_paid
    return round(income, 2)


def calculate_house_property_income(properties: list, is_new_regime: bool) -> dict:
    """
    Aggregates income/loss across all house properties, then applies
    the regime-specific rule for how much of a NET LOSS can actually
    reduce your other income this year.

    `properties`: list of dicts, each either
      {"type": "self_occupied", "interest_paid": ..., "construction_completed_within_5_years": bool}
      or
      {"type": "let_out", "annual_rent_received": ..., "municipal_taxes_paid": ..., "interest_paid": ...}

    Returns a dict with:
      - total_house_property_income: the raw aggregate (can be negative)
      - set_off_against_other_income: what actually flows into taxable
        income (may be capped/zeroed depending on regime - THIS is
        what callers should pass to compute_taxable_income())
      - carried_forward_loss: the portion NOT usable this year
        (Old Regime only - New Regime loss is simply forfeited, not
        carried forward, per Section 115BAC restrictions)
    """
    total_income = 0.0
    for p in properties:
        if p["type"] == "self_occupied":
            total_income += calculate_self_occupied_property_income(
                p["interest_paid"],
                p["construction_completed_within_5_years"],
                is_new_regime,
            )
        else:
            total_income += calculate_let_out_property_income(
                p["annual_rent_received"], p["municipal_taxes_paid"], p["interest_paid"]
            )
    total_income = round(total_income, 2)

    if total_income >= 0:
        return {
            "total_house_property_income": total_income,
            "set_off_against_other_income": total_income,
            "carried_forward_loss": 0.0,
        }

    if is_new_regime:
        # New Regime: a house property loss cannot reduce other income
        # AND does not carry forward - it's simply not usable.
        return {
            "total_house_property_income": total_income,
            "set_off_against_other_income": 0.0,
            "carried_forward_loss": 0.0,
        }

    # Old Regime: up to ₹2,00,000 of loss offsets other income this
    # year; anything beyond that carries forward (not further modeled
    # here - just reported so it isn't silently lost from view).
    set_off = max(total_income, -LIMIT_HOUSE_PROPERTY_LOSS_SETOFF)
    carried_forward = total_income - set_off
    return {
        "total_house_property_income": total_income,
        "set_off_against_other_income": round(set_off, 2),
        "carried_forward_loss": round(carried_forward, 2),
    }


# ---------------------------------------------------------------
# Advance Tax interest - Sections 234B and 234C
# ---------------------------------------------------------------
# Section 208: advance tax is mandatory only if total tax liability
# for the year, after TDS/TCS, is ₹10,000 or more.
ADVANCE_TAX_THRESHOLD = 10000

# (label, trigger_pct, target_pct, interest_months)
# trigger_pct: cumulative advance tax paid below this % by the due date
#   is what TRIGGERS interest for that installment (has statutory
#   tolerance for Jun/Sep - 12%/36% instead of the "target" 15%/45%).
# target_pct: once triggered, the SHORTFALL for interest purposes is
#   measured against this % (the original, un-relaxed target) - NOT
#   the trigger_pct. This distinction matters: paying exactly 12% by
#   June avoids interest entirely, but paying only 10% still owes
#   interest on the gap to 15%, not just to 12%.
# interest_months: 3 months for the first three installments, 1 for
#   the final one (Rule: 1% per month, simple interest).
INSTALLMENT_SCHEDULE_234C = [
    ("15 Jun", 0.12, 0.15, 3),
    ("15 Sep", 0.36, 0.45, 3),
    ("15 Dec", 0.75, 0.75, 3),
    ("15 Mar", 1.00, 1.00, 1),
]


def months_elapsed_since(start_date, end_date) -> int:
    """
    Number of months from start_date to end_date, where ANY part of a
    month counts as a full month (e.g. April 1 to April 5 = 1 month;
    April 1 to May 2 = 2 months). Returns 0 if end_date is before
    start_date.
    """
    if end_date < start_date:
        return 0
    return (
        (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month) + 1
    )


def calculate_234b_interest(
    assessed_tax: float, advance_tax_paid: float, months_elapsed: int
) -> dict:
    """
    Section 234B: interest for not paying enough advance tax overall.

    Triggers if advance_tax_paid < 90% of assessed_tax (assessed_tax =
    total tax liability for the year, AFTER TDS/TCS - i.e. what you
    still owed at the start of the year that should have been paid
    as advance tax). Interest = 1% per month (simple) on the shortfall,
    from 1 April of the assessment year until the date of payment.

    NOTE: the shortfall itself is NOT rounded down to the nearest ₹100
    (an earlier version of this function incorrectly did this, based
    on a misapplied reading of Rule 119A). Verified against the actual
    Income Tax e-Filing portal's own computation on a real return: only
    the FINAL interest amount is rounded, to the nearest rupee - the
    shortfall is used exactly as computed.
    """
    if advance_tax_paid >= 0.90 * assessed_tax:
        return {"applicable": False, "shortfall": 0, "interest": 0}

    shortfall = assessed_tax - advance_tax_paid
    interest = round(shortfall * 0.01 * months_elapsed)
    return {"applicable": True, "shortfall": round(shortfall, 2), "interest": interest}


def calculate_234c_interest(tax_due: float, cumulative_paid: dict) -> dict:
    """
    Section 234C: interest for missing quarterly installment targets,
    even if the full year's tax was eventually paid on time overall.

    `cumulative_paid` is a dict like {"15 Jun": X, "15 Sep": Y,
    "15 Dec": Z, "15 Mar": W} - each value is the TOTAL advance tax
    paid so far AS OF that date (cumulative, not just that quarter's
    payment).

    Returns a breakdown per installment plus the total interest.

    NOTE: like 234B, the shortfall for each installment is NOT rounded
    down to the nearest ₹100 - only each installment's INTEREST is
    rounded, individually, to the nearest rupee, before summing.
    Verified against a real e-Filing portal computation: summing first
    and rounding once at the end gives a total ₹1 off from the
    portal's actual figure - rounding per-installment is what matches.
    """
    breakdown = []
    total_interest = 0

    for label, trigger_pct, target_pct, months in INSTALLMENT_SCHEDULE_234C:
        paid_so_far = cumulative_paid.get(label, 0)
        trigger_amount = trigger_pct * tax_due
        target_amount = target_pct * tax_due

        if paid_so_far < trigger_amount:
            shortfall = max(0, target_amount - paid_so_far)
            interest = round(shortfall * 0.01 * months)  # rounded HERE, per installment
            total_interest += interest
            breakdown.append(
                {
                    "installment": label,
                    "shortfall": round(shortfall, 2),
                    "months": months,
                    "interest": interest,
                }
            )
        else:
            breakdown.append(
                {"installment": label, "shortfall": 0, "months": months, "interest": 0}
            )

    return {"breakdown": breakdown, "total_interest": round(total_interest, 2)}


# This block only runs when you execute THIS file directly
# (e.g. `python3 tax_logic.py`). It will NOT run when this file
# is imported by app.py or by another script.
if __name__ == "__main__":
    test_salaries = [250000, 700000, 1000000, 1600000, 2804760]
    print("New Regime:")
    for salary in test_salaries:
        tax = calculate_new_regime_tax(salary)
        print(f"  Salary: ₹{salary:,} -> Tax: ₹{tax:,.0f}")

    print("Old Regime:")
    for salary in [2372400]:  # known figure from payslip: expect ₹5,24,220
        tax = calculate_old_regime_tax(salary)
        print(f"  Salary: ₹{salary:,} -> Tax: ₹{tax:,.0f}")

    print("HRA Exemption (Jun-2024 from payslip, expect ₹13,390):")
    exemption = calculate_hra_exemption(
        basic=116097,
        hra_received=58049,
        rent_paid=25000,
        is_metro=False,  # Pune is non-metro for this rule
    )
    print(f"  Exemption: ₹{exemption:,.0f}")

    print("80C Deduction (expect capped at ₹1,50,000):")
    print(f"  Invested ₹1,50,000 -> ₹{calculate_80c_deduction(150000):,.0f}")
    print(
        f"  Invested ₹2,00,000 -> ₹{calculate_80c_deduction(200000):,.0f}  (over cap)"
    )
    print(
        f"  Invested ₹1,00,000 -> ₹{calculate_80c_deduction(100000):,.0f}  (under cap)"
    )

    print("80CCD(1B) Deduction (expect capped at ₹50,000):")
    print(f"  Invested ₹50,000 -> ₹{calculate_80ccd_1b_deduction(50000):,.0f}")
    print(
        f"  Invested ₹80,000 -> ₹{calculate_80ccd_1b_deduction(80000):,.0f}  (over cap)"
    )

    print("Combined Taxable Income (Old Regime, annual figures from payslip):")
    hra_exempt_annual = calculate_hra_exemption(
        basic=1187094, hra_received=593549, rent_paid=250000, is_metro=False
    )
    taxable_old = compute_taxable_income(
        gross_salary=2910444,
        standard_deduction=STANDARD_DEDUCTION_OLD_REGIME,
        professional_tax=2500,
        hra_exemption=hra_exempt_annual,
        deduction_80c=calculate_80c_deduction(150000),
        deduction_80ccd_1b=calculate_80ccd_1b_deduction(50000),
    )
    print(f"  HRA exemption (annual, monthly-summed method): ₹{hra_exempt_annual:,.0f}")
    print(f"  Taxable Income (Old Regime): ₹{taxable_old:,.0f}")
    print(f"  NOTE: payslip's own figure is ₹23,72,400 - it differs because")
    print(f"  the payslip also applies 80G + 80CCD(2), which we haven't built yet,")
    print(f"  and uses the annual-aggregate HRA method, not the monthly-sum method.")

    print("Now WITH 80CCD(2) and 80G added:")
    deduction_80ccd_2 = calculate_80ccd_2_deduction(
        employer_nps_contribution=141928, basic_salary=1187094
    )
    deduction_80g = calculate_80g_deduction(donation_amount=550, fully_exempt=True)
    taxable_old_v2 = compute_taxable_income(
        gross_salary=2910444,
        standard_deduction=STANDARD_DEDUCTION_OLD_REGIME,
        professional_tax=2500,
        hra_exemption=hra_exempt_annual,
        deduction_80c=calculate_80c_deduction(150000),
        deduction_80ccd_1b=calculate_80ccd_1b_deduction(50000),
        deduction_80ccd_2=deduction_80ccd_2,
        deduction_80g=deduction_80g,
    )
    print(f"  80CCD(2) deduction (capped at 10% of Basic): ₹{deduction_80ccd_2:,.0f}")
    print(f"    (payslip's own figure is ₹1,41,928 - higher than our 10% cap;")
    print(f"    likely computed on a different base, e.g. Basic+DA, or a")
    print(f"    different cap %. Good target for the reconciliation engine.)")
    print(f"  80G deduction: ₹{deduction_80g:,.0f}")
    print(f"  Taxable Income (Old Regime, v2): ₹{taxable_old_v2:,.0f}")
    print(f"  Remaining gap vs payslip's ₹23,72,400: ₹{taxable_old_v2 - 2372400:,.0f}")

    print(
        "80D Deduction (health insurance, expect self=25,000 capped, parents=50,000 senior-capped):"
    )
    deduction_80d = calculate_80d_deduction(
        premium_self_family=30000,
        premium_parents=60000,
        self_senior_citizen=False,
        parents_senior_citizen=True,
    )
    print(
        f"  Self+family premium ₹30,000 (cap ₹25,000) + Parents premium ₹60,000, "
        f"senior citizens (cap ₹50,000) -> Deduction: ₹{deduction_80d:,.0f}"
    )

    print("Health & Education Cess (expect ₹20,969 on ₹5,24,220 tax, from payslip):")
    cess = calculate_cess(524220)
    print(f"  Cess: ₹{cess:,.0f}")
    print(f"  Net Tax (Tax + Cess): ₹{524220 + cess:,.0f}  (payslip: ₹5,45,189)")

    print("Section 288A Rounding (round taxable income to nearest ₹10):")
    for amount in [2372394, 2372395, 2372396]:
        print(f"  ₹{amount:,} -> ₹{round_up_to_10(amount):,}")

    print("Section 87A Rebate (expect zero tax at the threshold):")
    income_new = 1200000
    tax_new_87a = calculate_new_regime_tax(income_new)
    rebate_new = calculate_87a_rebate(income_new, tax_new_87a, is_new_regime=True)
    print(
        f"  New Regime, ₹{income_new:,} taxable: tax=₹{tax_new_87a:,.0f}, "
        f"rebate=₹{rebate_new:,.0f}, net=₹{tax_new_87a - rebate_new:,.0f}"
    )

    income_old = 500000
    tax_old_87a = calculate_old_regime_tax(income_old)
    rebate_old = calculate_87a_rebate(income_old, tax_old_87a, is_new_regime=False)
    print(
        f"  Old Regime, ₹{income_old:,} taxable: tax=₹{tax_old_87a:,.0f}, "
        f"rebate=₹{rebate_old:,.0f}, net=₹{tax_old_87a - rebate_old:,.0f}"
    )

    print(
        "Section 87A Marginal Relief (expect net tax to rise gently just above the threshold):"
    )
    for income_new_mr in [1200100, 1210000]:
        tax_new_mr = calculate_new_regime_tax(income_new_mr)
        rebate_new_mr = calculate_87a_rebate(
            income_new_mr, tax_new_mr, is_new_regime=True
        )
        print(
            f"  New Regime, ₹{income_new_mr:,} taxable: tax=₹{tax_new_mr:,.0f}, "
            f"rebate=₹{rebate_new_mr:,.0f}, net=₹{tax_new_mr - rebate_new_mr:,.0f}"
        )

    for income_old_mr in [500100, 510000]:
        tax_old_mr = calculate_old_regime_tax(income_old_mr)
        rebate_old_mr = calculate_87a_rebate(
            income_old_mr, tax_old_mr, is_new_regime=False
        )
        print(
            f"  Old Regime, ₹{income_old_mr:,} taxable: tax=₹{tax_old_mr:,.0f}, "
            f"rebate=₹{rebate_old_mr:,.0f}, net=₹{tax_old_mr - rebate_old_mr:,.0f}"
        )

    print(
        "Senior Citizen / Super Senior Citizen Old Regime slabs (expect lower tax for higher age, same income):"
    )
    income_age_test = 900000
    for label, category in [
        ("Below 60", AGE_CATEGORY_BELOW_60),
        ("Senior (60-79)", AGE_CATEGORY_SENIOR),
        ("Super Senior (80+)", AGE_CATEGORY_SUPER_SENIOR),
    ]:
        tax_age = calculate_old_regime_tax(income_age_test, age_category=category)
        print(f"  {label}, ₹{income_age_test:,} taxable: tax=₹{tax_age:,.0f}")

    print(
        "Surcharge (expect surcharge to kick in above ₹50L, capped at 25% for New Regime beyond ₹2Cr):"
    )
    for income_sur, label in [
        (4900000, "Just below ₹50L"),
        (5100000, "Just above ₹50L"),
        (10100000, "Just above ₹1Cr"),
        (30000000, "₹3Cr (Old: 25%, New: 25%)"),
        (60000000, "₹6Cr (Old: 37% top slab, New: still capped 25%)"),
    ]:
        tax_new_sur = calculate_new_regime_tax(income_sur)
        surcharge_new = calculate_surcharge(
            income_sur,
            tax_new_sur,
            is_new_regime=True,
            tax_calculator=calculate_new_regime_tax,
        )
        tax_old_sur = calculate_old_regime_tax(income_sur)
        surcharge_old = calculate_surcharge(
            income_sur,
            tax_old_sur,
            is_new_regime=False,
            tax_calculator=calculate_old_regime_tax,
        )
        print(
            f"  {label} (₹{income_sur:,}): "
            f"New Regime tax=₹{tax_new_sur:,.0f}+surcharge=₹{surcharge_new:,.0f}, "
            f"Old Regime tax=₹{tax_old_sur:,.0f}+surcharge=₹{surcharge_old:,.0f}"
        )

    print(
        "Section 80TTA/80TTB Deduction (expect non-senior capped at ₹10,000 savings-only, senior capped at ₹50,000 all-interest):"
    )
    non_senior_deduction = calculate_80tta_ttb_deduction(
        savings_interest=15000, fd_interest=40000, is_senior_citizen=False
    )
    print(
        f"  Non-senior, savings=₹15,000 + FD=₹40,000 -> Deduction (80TTA, savings-only): ₹{non_senior_deduction:,.0f}"
    )

    senior_deduction = calculate_80tta_ttb_deduction(
        savings_interest=15000, fd_interest=40000, is_senior_citizen=True
    )
    print(
        f"  Senior, savings=₹15,000 + FD=₹40,000 -> Deduction (80TTB, capped ₹50,000): ₹{senior_deduction:,.0f}"
    )
