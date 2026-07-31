"""
Explainable Tax Engine
--------------------------------
UI layer only. Actual tax math lives in tax_logic.py

Tabs so far: Regime Comparison, HRA Calculator, and a Full
Computation flow combining everything (salary -> exemptions ->
deductions -> tax, per regime, including 80C/80CCD(1B)/80CCD(2)/80D/80G).
"""

import streamlit as st
from tax_logic import (
    calculate_new_regime_tax,
    calculate_old_regime_tax,
    calculate_hra_exemption,
    calculate_80c_deduction,
    calculate_80ccd_1b_deduction,
    calculate_80ccd_2_deduction,
    calculate_80g_deduction,
    calculate_80d_deduction,
    calculate_80tta_ttb_deduction,
    calculate_self_occupied_property_income,
    calculate_let_out_property_income,
    calculate_house_property_income,
    calculate_cess,
    calculate_balance_tax_payable,
    calculate_87a_rebate,
    calculate_surcharge,
    compute_taxable_income,
    TAX_YEARS,
    DEFAULT_TAX_YEAR,
    get_tax_rules,
    LIMIT_80C,
    LIMIT_80CCD_1B,
    LIMIT_80D_NORMAL,
    LIMIT_80D_SENIOR_CITIZEN,
    EMPLOYER_NPS_RATE_PRIVATE,
    EMPLOYER_NPS_RATE_GOVT,
    AGE_CATEGORY_BELOW_60,
    AGE_CATEGORY_SENIOR,
    AGE_CATEGORY_SUPER_SENIOR,
    FISCAL_MONTHS,
    distribute_evenly,
    ADVANCE_TAX_THRESHOLD,
    calculate_234b_interest,
    calculate_234c_interest,
    months_elapsed_since,
)
from datetime import date

st.set_page_config(page_title="Explainable Tax Engine", layout="wide")

st.title("Explainable Tax Engine")

tab1, tab2 = st.tabs(["HRA Calculator", "Full Computation"])

# -----------------------------------------------------------
# Tab 1: HRA Calculator
# -----------------------------------------------------------
with tab1:
    st.subheader("📊 Multi-Period Salary Structure (mid-year appraisals)")
    st.caption(
        "If your salary structure changed mid-year (e.g. Apr-Dec at one "
        "rate, Jan-Mar after an appraisal), fill in the form below for "
        "one period, click Add, then change just the fields that differ "
        "and Add again for the next period. Each period becomes a row "
        "in the table - this matches the 'Total Allowance' + monthly "
        "grid layout from a typical salary Excel sheet."
    )

    EARNINGS_FIELDS = [
        ("basic_annual", "Basic Pay"),
        ("hra_annual", "House Rent Allowance"),
        ("special_allowance_annual", "Special Allowance"),
        ("internet_allowance_annual", "Internet Allowance"),
        ("nps_annual", "NPS (Employer)"),
    ]
    DEDUCTION_FIELDS = [
        ("pf_annual", "Provident Fund"),
        ("prof_tax_annual", "Professional Tax"),
        ("mediclaim_annual", "Mediclaim"),
        ("csr_annual", "CSR Contribution"),
        ("share_adv_annual", "Share Adv. Received"),
    ]
    # Lump-sum, one-time payments - NOT a recurring monthly rate. The
    # figure entered is the TOTAL actually received during this period,
    # so it must be spread across THIS period's own months (num_months),
    # not always dumped into a fixed month like March - a period that
    # doesn't span March at all would otherwise silently lose this value.
    MISC_FIELDS = [
        ("misc_annual", "Misc"),
        ("leave_encash_annual", "Leave Encashment"),
        ("gifts_annual", "Gifts"),
    ]
    ALL_FIELD_KEYS = (
        [k for k, _ in EARNINGS_FIELDS]
        + [k for k, _ in DEDUCTION_FIELDS]
        + [k for k, _ in MISC_FIELDS]
    )

    if "hra_periods" not in st.session_state:
        st.session_state.hra_periods = []

    for key in ALL_FIELD_KEYS:
        if f"hraform_{key}" not in st.session_state:
            st.session_state[f"hraform_{key}"] = 0
    if "hraform_start_month" not in st.session_state:
        st.session_state["hraform_start_month"] = "Apr"
    if "hraform_num_months" not in st.session_state:
        st.session_state["hraform_num_months"] = 12

    with st.container(border=True):
        st.markdown("**➕ Add / Edit a Period**")

        dc1, dc2 = st.columns(2)
        dc1.selectbox("Start month", FISCAL_MONTHS, key="hraform_start_month")
        dc2.number_input(
            "Number of months", min_value=1, max_value=12, key="hraform_num_months"
        )

        with st.expander("💰 Earnings (annual ₹)", expanded=True):
            cols = st.columns(3)
            for i, (key, label) in enumerate(EARNINGS_FIELDS):
                cols[i % 3].number_input(
                    label, min_value=0, key=f"hraform_{key}", step=1000
                )

        with st.expander("➖ Deductions (annual ₹)", expanded=False):
            cols = st.columns(3)
            for i, (key, label) in enumerate(DEDUCTION_FIELDS):
                cols[i % 3].number_input(
                    label, min_value=0, key=f"hraform_{key}", step=500
                )

        with st.expander(
            "🎁 One-time payments (total ₹ for THIS period)", expanded=False
        ):
            st.caption(
                "Lump sums actually received during this period's months, "
                "not a monthly rate - we'll spread each evenly across "
                "this period's own duration."
            )
            cols = st.columns(3)
            for i, (key, label) in enumerate(MISC_FIELDS):
                cols[i % 3].number_input(
                    label, min_value=0, key=f"hraform_{key}", step=500
                )

        def add_period_callback():
            """
            Runs BEFORE the script reruns and widgets are re-instantiated
            (Streamlit callback semantics), which is why it's safe to
            write to hraform_* session-state keys here - doing the same
            writes directly in the st.button(...) branch below (after
            the widgets have already rendered once this run) raises
            StreamlitAPIException: "cannot be modified after the widget
            ... is instantiated."
            """
            new_period = {
                "start_month": st.session_state["hraform_start_month"],
                "num_months": st.session_state["hraform_num_months"],
            }
            for key in ALL_FIELD_KEYS:
                new_period[key] = st.session_state[f"hraform_{key}"]
            st.session_state.hra_periods.append(new_period)

            # Reset the form for the next period, instead of leaving
            # this period's values sitting in the fields - without
            # this, adding a 2nd/3rd period means manually zeroing out
            # every field first. Start month auto-advances to right
            # after this period ends (a convenience for the common
            # case of entering consecutive periods); Number of months
            # resets to 1 since it rarely repeats period-to-period.
            end_idx = (
                FISCAL_MONTHS.index(new_period["start_month"])
                + new_period["num_months"]
            ) % 12
            st.session_state["hraform_start_month"] = FISCAL_MONTHS[end_idx]
            st.session_state["hraform_num_months"] = 1
            for key in ALL_FIELD_KEYS:
                st.session_state[f"hraform_{key}"] = 0

        st.button("➕ Add Period", type="primary", on_click=add_period_callback)

    if not st.session_state.hra_periods:
        st.info("No periods added yet - fill in the form above and click 'Add Period'.")
    else:
        is_metro_multi = st.checkbox(
            "Metro city (Delhi/Mumbai/Kolkata/Chennai)",
            value=False,
            key="hra_multi_metro",
        )

        st.markdown("**Periods Added**")
        period_table_rows = []
        for i, p in enumerate(st.session_state.hra_periods):
            start_idx = FISCAL_MONTHS.index(p["start_month"])
            end_month = FISCAL_MONTHS[(start_idx + p["num_months"] - 1) % 12]
            gross = round(sum(p[k] for k, _ in EARNINGS_FIELDS + MISC_FIELDS))
            deductions = round(sum(p[k] for k, _ in DEDUCTION_FIELDS))
            row = {
                "#": i,
                "Period": f"{p['start_month']} → {end_month}",
                "Months": p["num_months"],
            }
            for k, label in EARNINGS_FIELDS + MISC_FIELDS:
                row[label] = round(p[k])
            row["Gross Earnings"] = gross
            for k, label in DEDUCTION_FIELDS:
                row[label] = round(p[k])
            row["Total Deductions"] = deductions
            row["Net Pay"] = gross - deductions
            period_table_rows.append(row)

        st.dataframe(
            period_table_rows,
            column_config={
                col: st.column_config.NumberColumn(format="₹%d")
                for col in list(period_table_rows[0].keys())
                if col not in ("#", "Period", "Months")
            },
            hide_index=True,
            width="stretch",
        )

        remove_idx = st.selectbox(
            "Remove a period",
            options=list(range(len(st.session_state.hra_periods))),
            format_func=lambda i: period_table_rows[i]["Period"]
            + f" ({period_table_rows[i]['Months']} months)",
            key="hra_remove_select",
        )
        if st.button("🗑 Remove Selected Period"):
            st.session_state.hra_periods.pop(remove_idx)
            st.rerun()

        total_months = sum(p["num_months"] for p in st.session_state.hra_periods)
        if total_months != 12:
            st.warning(
                f"Periods add up to {total_months} months, not 12 - adjust "
                f"'Number of months' on each period so they total 12 for a "
                f"full financial year."
            )

        st.markdown("**Monthly Breakdown - Earnings** (validate against your payslip)")
        earn_month_rows = []
        for p in st.session_state.hra_periods:
            start_idx = FISCAL_MONTHS.index(p["start_month"])
            n = p["num_months"]

            # Recurring fields: annual figure is a rate (x12) - this
            # period's true contribution is rate/12*n, split across its
            # own n months without drift.
            field_month_values = {}
            for k, label in EARNINGS_FIELDS:
                period_total = p[k] / 12 * n
                field_month_values[label] = distribute_evenly(period_total, n)
            # Lump sums: figure IS the period total already - split
            # directly across this period's own n months.
            for k, label in MISC_FIELDS:
                field_month_values[label] = distribute_evenly(p[k], n)

            for m in range(n):
                month_idx = (start_idx + m) % 12
                row = {"Month": FISCAL_MONTHS[month_idx]}
                for _, label in EARNINGS_FIELDS + MISC_FIELDS:
                    row[label] = field_month_values[label][m]
                row["Gross Earnings"] = sum(
                    row[label] for _, label in EARNINGS_FIELDS + MISC_FIELDS
                )
                earn_month_rows.append(row)
        if earn_month_rows:
            totals = {"Month": "Total"}
            for _, label in EARNINGS_FIELDS + MISC_FIELDS:
                totals[label] = sum(r[label] for r in earn_month_rows)
            totals["Gross Earnings"] = sum(r["Gross Earnings"] for r in earn_month_rows)
            total_gross_earnings = totals["Gross Earnings"]
            st.dataframe(
                earn_month_rows + [totals],
                column_config={
                    label: st.column_config.NumberColumn(format="₹%d")
                    for _, label in EARNINGS_FIELDS + MISC_FIELDS
                }
                | {"Gross Earnings": st.column_config.NumberColumn(format="₹%d")},
                hide_index=True,
                width="stretch",
            )

        st.markdown("**Monthly Breakdown - Deductions**")
        ded_month_rows = []
        for p in st.session_state.hra_periods:
            start_idx = FISCAL_MONTHS.index(p["start_month"])
            n = p["num_months"]

            field_month_values = {}
            for k, label in DEDUCTION_FIELDS:
                period_total = p[k] / 12 * n
                field_month_values[label] = distribute_evenly(period_total, n)

            for m in range(n):
                month_idx = (start_idx + m) % 12
                row = {"Month": FISCAL_MONTHS[month_idx]}
                for _, label in DEDUCTION_FIELDS:
                    row[label] = field_month_values[label][m]
                row["Total Deductions"] = sum(
                    row[label] for _, label in DEDUCTION_FIELDS
                )
                ded_month_rows.append(row)
        if ded_month_rows:
            totals = {"Month": "Total"}
            for _, label in DEDUCTION_FIELDS:
                totals[label] = sum(r[label] for r in ded_month_rows)
            totals["Total Deductions"] = sum(
                r["Total Deductions"] for r in ded_month_rows
            )
            st.dataframe(
                ded_month_rows + [totals],
                column_config={
                    label: st.column_config.NumberColumn(format="₹%d")
                    for _, label in DEDUCTION_FIELDS
                }
                | {"Total Deductions": st.column_config.NumberColumn(format="₹%d")},
                hide_index=True,
                width="stretch",
            )

        # HRA exemption: computed ONCE from the summed annual totals across
        # all periods (the "annual aggregate" method), not itemized per
        # period - simpler to read. Rent is asked once here since it
        # doesn't come from the salary structure and typically doesn't
        # change with an appraisal.
        st.divider()
        st.subheader("🏠 HRA Exemption (using totals above)")
        st.caption(
            "Uses Total Basic and Total HRA Received from the Periods "
            "table, plus the rent you enter below."
        )

        # NOTE: basic_annual/hra_annual are ANNUALIZED rates (monthly x 12),
        # not each period's actual earned amount - summing them raw would
        # double-count. Actual earned = rate/12 * that period's own months.
        total_basic = round(
            sum(
                p["basic_annual"] / 12 * p["num_months"]
                for p in st.session_state.hra_periods
            )
        )
        total_hra_received = round(
            sum(
                p["hra_annual"] / 12 * p["num_months"]
                for p in st.session_state.hra_periods
            )
        )

        hc1, hc2 = st.columns(2)
        # Key includes the computed value itself, so whenever periods
        # change (and the computed total changes), Streamlit treats this
        # as a fresh widget and shows the new total - rather than getting
        # stuck on a stale value from before, which is what would happen
        # with a fixed key (widgets only use `value` on first creation).
        # You can still edit it for this specific total if you want to
        # override the current calculation.
        total_basic = hc1.number_input(
            "Total Basic (annual ₹)",
            min_value=0,
            value=total_basic,
            key=f"hra_total_basic_{total_basic}",
        )
        total_hra_received = hc2.number_input(
            "Total HRA Received (annual ₹)",
            min_value=0,
            value=total_hra_received,
            key=f"hra_total_hra_{total_hra_received}",
        )

        total_rent = st.number_input(
            "Total Rent Paid (annual ₹)",
            min_value=0,
            value=300000,
            key="hra_multi_total_rent",
        )

        agg_exemption = calculate_hra_exemption(
            total_basic, total_hra_received, total_rent, is_metro_multi
        )

        st.write("**Why this number?** It's the least of:")
        opt1 = total_hra_received
        opt2 = max(0, total_rent - 0.10 * total_basic)
        opt3 = total_basic * (0.50 if is_metro_multi else 0.40)
        agg_options = {
            "Total HRA Received": opt1,
            "Total Rent Paid − 10% of Total Basic": opt2,
            f"{'50' if is_metro_multi else '40'}% of Total Basic": opt3,
        }
        for label, value in agg_options.items():
            won = (
                " ← lowest (this wins)" if round(value) == round(agg_exemption) else ""
            )
            st.write(f"- {label}: ₹{value:,.0f}{won}")

        st.markdown(
            f"<div style='background-color:rgba(34,197,94,0.12); border-radius:8px; "
            f"padding:16px; text-align:center; margin-top:8px;'>"
            f"<div style='font-size:0.85rem; color:gray;'>Total Annual HRA Exemption</div>"
            f"<div style='font-size:1.8rem; font-weight:700; color:#4ade80;'>"
            f"₹{agg_exemption:,.0f}</div></div>",
            unsafe_allow_html=True,
        )
        # Professional Tax and Employer NPS both have a dedicated 1:1
        # field on the Full Computation tab (full_pt / 80CCD(2)'s
        # manual input) - unlike PF/Mediclaim/CSR/Share Adv., which
        # have no destination there yet, so only these two are worth
        # carrying across alongside the original 5 fields.
        total_professional_tax = round(
            sum(
                p["prof_tax_annual"] / 12 * p["num_months"]
                for p in st.session_state.hra_periods
            )
        )
        total_employer_nps = round(
            sum(
                p["nps_annual"] / 12 * p["num_months"]
                for p in st.session_state.hra_periods
            )
        )
        st.session_state["hra_tab_computed"] = {
            "gross_salary": total_gross_earnings,
            "basic": total_basic,
            "hra_received": total_hra_received,
            "rent": total_rent,
            "is_metro": is_metro_multi,
            "professional_tax": total_professional_tax,
            "employer_nps": total_employer_nps,
        }
        st.caption(
            "✅ These totals are now available in the Full Computation tab - "
            "look for the 'Pull totals from HRA Calculator tab' button there."
        )


# -----------------------------------------------------------
# Tab 2: Full Computation (everything combined)
# -----------------------------------------------------------
with tab2:
    st.caption(
        "One flow: gross salary → exemptions/deductions → taxable income "
        "→ tax, computed separately per regime, since each regime allows "
        "different things."
    )

    left_col, right_col = st.columns([1, 1])

    with left_col:
        with st.container(border=True):
            column1, column2 = st.columns(2)
            with column1:
                st.subheader(
                    "📅 Tax Year",
                    help=(
                        "Which year's rules to calculate under. New Regime slabs "
                        "and its 87A rebate threshold change almost every Budget - "
                        "Old Regime slabs and all deduction limits (80C, 80D, etc.) "
                        "haven't changed across these years."
                    ),
                )
                full_fiscal_year = st.selectbox(
                    "Financial Year",
                    TAX_YEARS,
                    index=TAX_YEARS.index(DEFAULT_TAX_YEAR),
                    key="full_fiscal_year",
                    format_func=lambda fy: f"{fy} ({get_tax_rules(fy)['ay_label']})",
                )
                full_tax_rules = get_tax_rules(full_fiscal_year)
            with column2:
                st.subheader(
                    "🎂 Age Category",
                    help=(
                        "Sets your Old Regime basic exemption (₹2.5L below 60 / "
                        "₹3L senior 60-79 / ₹5L super senior 80+) and your 80D senior-citizen status."
                        "New Regime slabs don't vary by age."
                    ),
                )
                full_age_label_to_category = {
                    "Below 60": AGE_CATEGORY_BELOW_60,
                    "Senior Citizen (60-79)": AGE_CATEGORY_SENIOR,
                    "Super Senior Citizen (80+)": AGE_CATEGORY_SUPER_SENIOR,
                }
                full_age_label = st.selectbox(
                    "Your age category",
                    list(full_age_label_to_category.keys()),
                    key="full_age",
                )
                full_age_category = full_age_label_to_category[full_age_label]

        hra_tab_data = st.session_state.get("hra_tab_computed")
        if hra_tab_data:
            if st.button(
                "⬇️ Pull totals from HRA Calculator tab",
                key="pull_hra_totals",
                help="Fills Gross Salary, Basic, HRA Received, Rent, Metro "
                "flag, Professional Tax, and Employer NPS (switching "
                "80CCD(2) to manual entry, since Employer NPS is already "
                "included in Gross Salary above) from the totals computed "
                "in the HRA Calculator tab. You can still edit any of "
                "them afterward.",
            ):
                st.session_state["full_gross"] = hra_tab_data["gross_salary"]
                st.session_state["full_basic"] = hra_tab_data["basic"]
                st.session_state["full_hra"] = hra_tab_data["hra_received"]
                st.session_state["full_rent"] = hra_tab_data["rent"]
                st.session_state["full_metro"] = hra_tab_data["is_metro"]
                st.session_state["full_pt"] = hra_tab_data["professional_tax"]
                # nps_annual (Employer NPS) is already folded into
                # gross_salary above as part of EARNINGS_FIELDS, so the
                # 80CCD(2) deduction claimed here must match that same
                # figure, not the 10%/14%-of-Basic auto-calc estimate -
                # otherwise the deduction silently drifts from what's
                # actually sitting inside Gross Salary. Force manual
                # entry mode so the pulled value sticks.
                st.session_state["full_employer_nps_manual"] = hra_tab_data[
                    "employer_nps"
                ]
                st.session_state["full_nps_auto"] = False
                st.rerun()

        with st.container(border=True):
            st.subheader(
                "💰 Gross Salary", help="Total salary before any exemptions/deductions."
            )
            gross_salary = st.number_input(
                "Gross Salary (₹, annual)", min_value=0, value=0, key="full_gross"
            )

        with st.container(border=True):
            st.subheader(
                "🏠 HRA (Old Regime only)",
                help="Sec 10(13A). Exemption = least of HRA received, rent − 10% of Basic, or 40%/50% of Basic.",
            )
            fc1, fc2 = st.columns(2)
            with fc1:
                full_basic = st.number_input(
                    "Basic Salary (₹, annual)",
                    min_value=0,
                    value=0,
                    key="full_basic",
                    help="Should not be zero if you want to deduct 80CCD(2) Employer NPS contribution, which is a % of Basic.",
                )
                full_hra_received = st.number_input(
                    "HRA Received (₹, annual)",
                    min_value=0,
                    value=0,
                    key="full_hra",
                )
            with fc2:
                full_rent_paid = st.number_input(
                    "Rent Paid (₹, annual)", min_value=0, value=0, key="full_rent"
                )
                full_is_metro = st.checkbox("Metro city", value=False, key="full_metro")

        with st.expander("💳 Allowances u/s 11 (Earlier 10)", expanded=False):
            st.caption(
                "Total of other eligible exempt allowances under Section 11. "
                "Do not include HRA. Like LTA, Transport, Children Education, etc."
            )
            allowances_u_s_11 = st.number_input(
                "Allowances u/s 11 (₹, annual)",
                min_value=0,
                value=0,
                key="full_allowances_u_s_11",
            )

        with st.container(border=True):
            st.subheader(
                "🏛️ Professional Tax",
                help="State-level payroll tax, Old Regime only. Typically capped ~₹2,500/year.",
            )
            professional_tax = st.number_input(
                "Professional Tax paid (₹, annual)",
                min_value=0,
                value=2400,
                key="full_pt",
            )

        with st.expander("🏦 Income from Other Sources", expanded=False):
            st.caption(
                "Taxable in BOTH regimes. 80TTA/80TTB below (Old Regime "
                "only) covers Savings + Deposit interest only: non-seniors "
                "get 80TTA (savings only, ₹10,000 cap); seniors get 80TTB "
                "(savings + deposit, ₹50,000 cap) instead."
            )
            os1, os2 = st.columns(2)
            with os1:
                full_savings_interest = st.number_input(
                    "Interest from Savings Bank (₹, annual)",
                    min_value=0,
                    value=0,
                    key="full_savings_interest",
                )
            with os2:
                full_deposit_interest = st.number_input(
                    "Interest from Deposits - FD/Post Office/NSC etc. (₹, annual)",
                    min_value=0,
                    value=0,
                    key="full_deposit_interest",
                )

            os3, os4 = st.columns(2)
            with os3:
                full_dividend_income = st.number_input(
                    "Dividend - shares & mutual fund units (₹, annual)",
                    min_value=0,
                    value=0,
                    key="full_dividend_income",
                )
            with os4:
                full_other_income_misc = st.number_input(
                    "Others - refund interest, family pension, etc. (₹, annual)",
                    min_value=0,
                    value=0,
                    key="full_other_income_misc",
                )

            other_source_income = (
                full_savings_interest
                + full_deposit_interest
                + full_dividend_income
                + full_other_income_misc
            )

            full_is_senior_for_tta_ttb = full_age_category != AGE_CATEGORY_BELOW_60
            deduction_80tta_ttb = calculate_80tta_ttb_deduction(
                savings_interest=full_savings_interest,
                fd_interest=full_deposit_interest,
                is_senior_citizen=full_is_senior_for_tta_ttb,
            )
            if other_source_income > 0:
                st.metric("Total Other Source Income", f"₹{other_source_income:,.0f}")
                section_used = (
                    "80TTB (senior)"
                    if full_is_senior_for_tta_ttb
                    else "80TTA (non-senior)"
                )
                st.metric(
                    f"Deduction claimed - {section_used}",
                    f"₹{deduction_80tta_ttb:,.0f}",
                )
                if not full_is_senior_for_tta_ttb and full_deposit_interest > 0:
                    st.caption(
                        f"Deposit interest (₹{full_deposit_interest:,.0f}) doesn't "
                        "qualify under 80TTA - only savings bank interest does."
                    )
                if full_dividend_income + full_other_income_misc > 0:
                    st.caption(
                        f"Dividend + Others (₹{full_dividend_income + full_other_income_misc:,.0f}) "
                        "get no 80TTA/80TTB deduction - only savings/deposit interest is eligible."
                    )

        with st.expander("🏠 House Property Income", expanded=False):
            st.caption(
                "Self-occupied: no rent, but home loan interest gives "
                "you a deductible loss. Let-out: rental income minus "
                "municipal taxes, a flat 30% maintenance allowance, "
                "and full interest - taxable in both regimes, but "
                "loss set-off against your other income is Old "
                "Regime only (capped at ₹2L/year)."
            )
            st.caption(
                "Simplified: uses actual rent received (not 'expected "
                "rent' comparisons), doesn't auto-detect a 3rd+ "
                "self-occupied property as deemed let-out, and doesn't "
                "split pre-construction interest into 5 instalments."
            )

            if "house_properties" not in st.session_state:
                st.session_state.house_properties = []

            with st.container(border=True):
                st.markdown("**➕ Add a Property**")
                hp_type = st.radio(
                    "Type",
                    ["Self-Occupied", "Let-Out"],
                    key="hp_form_type",
                    horizontal=True,
                )
                if hp_type == "Self-Occupied":
                    hp_interest = st.number_input(
                        "Home Loan Interest Paid (₹, annual)",
                        min_value=0,
                        key="hp_form_interest",
                    )
                    hp_completed_5yr = st.checkbox(
                        "Construction completed within 5 years of taking the loan",
                        value=True,
                        key="hp_form_completed",
                        help="If unchecked (or a pre-1999 loan, or a repair/renovation "
                        "loan), the deduction cap drops from ₹2,00,000 to ₹30,000.",
                    )
                    if st.button("➕ Add Property", key="hp_add_sop"):
                        st.session_state.house_properties.append(
                            {
                                "type": "self_occupied",
                                "interest_paid": hp_interest,
                                "construction_completed_within_5_years": hp_completed_5yr,
                            }
                        )
                        st.rerun()
                else:
                    hpc1, hpc2, hpc3 = st.columns(3)
                    hp_rent = hpc1.number_input(
                        "Annual Rent Received (₹)", min_value=0, key="hp_form_rent"
                    )
                    hp_muni_tax = hpc2.number_input(
                        "Municipal Taxes Paid (₹, annual)",
                        min_value=0,
                        key="hp_form_muni",
                    )
                    hp_interest_lop = hpc3.number_input(
                        "Home Loan Interest Paid (₹, annual)",
                        min_value=0,
                        key="hp_form_interest_lop",
                    )
                    if st.button("➕ Add Property", key="hp_add_lop"):
                        st.session_state.house_properties.append(
                            {
                                "type": "let_out",
                                "annual_rent_received": hp_rent,
                                "municipal_taxes_paid": hp_muni_tax,
                                "interest_paid": hp_interest_lop,
                            }
                        )
                        st.rerun()

            if st.session_state.house_properties:
                hp_rows = []
                for i, p in enumerate(st.session_state.house_properties):
                    if p["type"] == "self_occupied":
                        income_old = calculate_self_occupied_property_income(
                            p["interest_paid"],
                            p["construction_completed_within_5_years"],
                            is_new_regime=False,
                        )
                        income_new = calculate_self_occupied_property_income(
                            p["interest_paid"],
                            p["construction_completed_within_5_years"],
                            is_new_regime=True,
                        )
                        hp_rows.append(
                            {
                                "#": i,
                                "Type": "Self-Occupied",
                                "Interest": p["interest_paid"],
                                "Income (Old)": income_old,
                                "Income (New)": income_new,
                            }
                        )
                    else:
                        income = calculate_let_out_property_income(
                            p["annual_rent_received"],
                            p["municipal_taxes_paid"],
                            p["interest_paid"],
                        )
                        hp_rows.append(
                            {
                                "#": i,
                                "Type": "Let-Out",
                                "Interest": p["interest_paid"],
                                "Income (Old)": income,
                                "Income (New)": income,
                            }
                        )

                st.dataframe(
                    hp_rows,
                    column_config={
                        "Interest": st.column_config.NumberColumn(format="₹%d"),
                        "Income (Old)": st.column_config.NumberColumn(format="₹%d"),
                        "Income (New)": st.column_config.NumberColumn(format="₹%d"),
                    },
                    hide_index=True,
                    width="stretch",
                )

                hp_remove_idx = st.selectbox(
                    "Remove a property",
                    options=list(range(len(st.session_state.house_properties))),
                    format_func=lambda i: f"#{i} - {hp_rows[i]['Type']}",
                    key="hp_remove_select",
                )
                if st.button("🗑 Remove Selected Property"):
                    st.session_state.house_properties.pop(hp_remove_idx)
                    st.rerun()

                hp_result_old = calculate_house_property_income(
                    st.session_state.house_properties, is_new_regime=False
                )
                hp_result_new = calculate_house_property_income(
                    st.session_state.house_properties, is_new_regime=True
                )

                hpr1, hpr2 = st.columns(2)
                with hpr1:
                    st.metric(
                        "Old Regime - Set off against other income",
                        f"₹{hp_result_old['set_off_against_other_income']:,.0f}",
                    )
                    if hp_result_old["carried_forward_loss"] < 0:
                        st.caption(
                            f"₹{-hp_result_old['carried_forward_loss']:,.0f} carried forward "
                            f"(exceeds the ₹2L/year set-off limit)"
                        )
                with hpr2:
                    st.metric(
                        "New Regime - Set off against other income",
                        f"₹{hp_result_new['set_off_against_other_income']:,.0f}",
                    )
                    if hp_result_new["total_house_property_income"] < 0:
                        st.caption(
                            f"₹{-hp_result_new['total_house_property_income']:,.0f} loss - "
                            f"quarantined, not usable against other income, no carry-forward"
                        )
            else:
                hp_result_old = {"set_off_against_other_income": 0}
                hp_result_new = {"set_off_against_other_income": 0}

        with st.container(border=True):
            st.subheader(
                "📈 Section 80C / 80CCD(1B) - Investments (Old Regime only)",
                help=(
                    "80C: EPF/VPF, PPF, ELSS, life insurance, tuition fees, home "
                    "loan principal, NSC, SCSS, Sukanya Samriddhi, tax-saving FD/"
                    "bonds - combined cap ₹1,50,000. 80CCD(1B): extra NPS, cap ₹50,000."
                ),
            )
            fc3, fc4 = st.columns(2)
            with fc3:
                full_80c = st.number_input(
                    "80C investments (₹, annual)",
                    min_value=0,
                    value=150000,
                    key="full_80c",
                )
                if full_80c > LIMIT_80C:
                    st.caption(
                        f"Only ₹{LIMIT_80C:,.0f} allowed - the extra "
                        f"₹{full_80c - LIMIT_80C:,.0f} gets no benefit."
                    )
            with fc4:
                full_nps = st.number_input(
                    "80CCD(1B) NPS (₹, annual)",
                    min_value=0,
                    value=50000,
                    key="full_nps",
                )
                if full_nps > LIMIT_80CCD_1B:
                    st.caption(
                        f"Only ₹{LIMIT_80CCD_1B:,.0f} allowed - the extra "
                        f"₹{full_nps - LIMIT_80CCD_1B:,.0f} gets no benefit."
                    )

        with st.container(border=True):
            st.subheader(
                "🏢 Section 80CCD(2) - Employer NPS (allowed in BOTH regimes)",
                help=(
                    "Employer's NPS contribution. Old Regime: 14% (Govt) / 10% "
                    "(private) of Basic. New Regime: 14% for everyone. Some "
                    "employers cap this against Basic+DA instead of Basic "
                    "alone, which can cause a small gap vs your Form16."
                ),
            )
            full_is_govt_employee = st.checkbox(
                "I am a Central/State Government employee",
                value=False,
                key="full_is_govt",
            )
            old_regime_nps_rate = (
                EMPLOYER_NPS_RATE_GOVT
                if full_is_govt_employee
                else EMPLOYER_NPS_RATE_PRIVATE
            )
            suggested_employer_nps = round(old_regime_nps_rate * full_basic, 2)
            auto_calc_nps = st.checkbox(
                f"Auto-calculate as {old_regime_nps_rate:.0%} of Basic Salary (recommended)",
                value=False,
                key="full_nps_auto",
            )
            if auto_calc_nps:
                full_employer_nps = suggested_employer_nps
                st.info(
                    f"Auto-set to {old_regime_nps_rate:.0%} of Basic (₹{full_basic:,.0f}) = ₹{full_employer_nps:,.0f}"
                )
            else:
                full_employer_nps = st.number_input(
                    "Employer's NPS contribution (₹, annual)",
                    min_value=0,
                    value=int(suggested_employer_nps),
                    key="full_employer_nps_manual",
                )

        with st.expander(
            "🎗️ Section 80G - Donations (Old Regime only)", expanded=False
        ):
            st.caption(
                "Donations to eligible charities. No cap in this simplified 100%-deductible category."
            )
            full_donation = st.number_input(
                "Donation amount (₹, annual)",
                min_value=0,
                value=600,
                key="full_donation",
            )

        with st.container(border=True):
            st.subheader(
                "🏥 Section 80D - Health Insurance (Old Regime only)",
                help="Self+family cap ₹25,000 (₹50,000 senior). Parents cap ₹25,000 (₹50,000 senior).",
            )
            d1, d2 = st.columns(2)
            with d1:
                full_premium_self = st.number_input(
                    "Self + family premium (₹, annual)",
                    min_value=0,
                    value=0,
                    key="full_premium_self",
                )
                full_self_senior = full_age_category != AGE_CATEGORY_BELOW_60
                st.caption(
                    "Senior citizen limit applies (from Age Category above)."
                    if full_self_senior
                    else "Non-senior limit applies (from Age Category above)."
                )
                limit_self = (
                    LIMIT_80D_SENIOR_CITIZEN if full_self_senior else LIMIT_80D_NORMAL
                )
                if full_premium_self > limit_self:
                    st.caption(
                        f"Only ₹{limit_self:,.0f} allowed - the extra "
                        f"₹{full_premium_self - limit_self:,.0f} gets no benefit."
                    )
            with d2:
                full_premium_parents = st.number_input(
                    "Parents' premium (₹, annual)",
                    min_value=0,
                    value=0,
                    key="full_premium_parents",
                )
                full_parents_senior = st.checkbox(
                    "Parents are senior citizens (60+)",
                    value=False,
                    key="full_parents_senior",
                )
                limit_parents = (
                    LIMIT_80D_SENIOR_CITIZEN
                    if full_parents_senior
                    else LIMIT_80D_NORMAL
                )
                if full_premium_parents > limit_parents:
                    st.caption(
                        f"Only ₹{limit_parents:,.0f} allowed - the extra "
                        f"₹{full_premium_parents - limit_parents:,.0f} gets no benefit."
                    )

    # Old Regime: everything applies
    hra_exemption = calculate_hra_exemption(
        full_basic, full_hra_received, full_rent_paid, full_is_metro
    )
    deduction_80c = calculate_80c_deduction(full_80c)
    deduction_80ccd_1b = calculate_80ccd_1b_deduction(full_nps)
    deduction_80ccd_2_old = calculate_80ccd_2_deduction(
        full_employer_nps, full_basic, full_is_govt_employee, is_new_regime=False
    )
    deduction_80ccd_2_new = calculate_80ccd_2_deduction(
        full_employer_nps, full_basic, full_is_govt_employee, is_new_regime=True
    )
    deduction_80g = calculate_80g_deduction(full_donation, fully_exempt=True)
    deduction_80d = calculate_80d_deduction(
        full_premium_self, full_premium_parents, full_self_senior, full_parents_senior
    )

    taxable_income_old = compute_taxable_income(
        gross_salary=gross_salary,
        standard_deduction=full_tax_rules["standard_deduction_old"],
        allowances_u_s_11=allowances_u_s_11,
        other_source_income=other_source_income,
        house_property_income=hp_result_old["set_off_against_other_income"],
        professional_tax=professional_tax,
        hra_exemption=hra_exemption,
        deduction_80c=deduction_80c,
        deduction_80ccd_1b=deduction_80ccd_1b,
        deduction_80ccd_2=deduction_80ccd_2_old,
        deduction_80g=deduction_80g,
        deduction_80d=deduction_80d,
        deduction_80tta_ttb=deduction_80tta_ttb,
    )
    tax_old = calculate_old_regime_tax(
        taxable_income_old, age_category=full_age_category
    )

    # New Regime: only 80CCD(2) applies; other source income is still
    # taxable but gets no 80TTA/80TTB deduction.
    taxable_income_new = compute_taxable_income(
        gross_salary=gross_salary,
        allowances_u_s_11=allowances_u_s_11,
        standard_deduction=full_tax_rules["standard_deduction_new"],
        other_source_income=other_source_income,
        house_property_income=hp_result_new["set_off_against_other_income"],
        deduction_80ccd_2=deduction_80ccd_2_new,
    )
    tax_new = calculate_new_regime_tax(taxable_income_new, fiscal_year=full_fiscal_year)

    rebate_old = calculate_87a_rebate(
        taxable_income_old, tax_old, is_new_regime=False, fiscal_year=full_fiscal_year
    )
    tax_after_rebate_old = tax_old - rebate_old
    rebate_new = calculate_87a_rebate(
        taxable_income_new, tax_new, is_new_regime=True, fiscal_year=full_fiscal_year
    )
    tax_after_rebate_new = tax_new - rebate_new

    surcharge_old = calculate_surcharge(
        taxable_income_old,
        tax_after_rebate_old,
        is_new_regime=False,
        tax_calculator=lambda income: calculate_old_regime_tax(
            income, age_category=full_age_category
        ),
    )
    surcharge_new = calculate_surcharge(
        taxable_income_new,
        tax_after_rebate_new,
        is_new_regime=True,
        tax_calculator=lambda income: calculate_new_regime_tax(
            income, fiscal_year=full_fiscal_year
        ),
    )

    tax_plus_surcharge_old = tax_after_rebate_old + surcharge_old
    tax_plus_surcharge_new = tax_after_rebate_new + surcharge_new
    cess_old = calculate_cess(tax_plus_surcharge_old)
    net_tax_old = tax_plus_surcharge_old + cess_old
    cess_new = calculate_cess(tax_plus_surcharge_new)
    net_tax_new = tax_plus_surcharge_new + cess_new

    NOT_APPLICABLE = "⛔ Not Applicable"

    def comparison_row(
        label, old_val, new_val, old_ok=True, new_ok=True, emphasize=False
    ):
        """
        One line item, Old Regime vs New Regime, side by side.

        Every row - whether it's a small deduction line or a big total
        like Net Tax Payable - goes through this SAME function, so
        everything uses identical column widths, fonts, and padding.
        `emphasize=True` just bumps size/weight for key totals; it
        never switches to a different widget type (e.g. st.metric),
        which is what caused the misalignment before - metric cards
        have their own built-in padding/font that doesn't match plain
        text rows, so mixing the two made rows drift out of line.
        """
        label_col, old_col, new_col = st.columns([2, 1, 1])

        font_size = "1.05rem" if emphasize else "0.9rem"
        weight = "700" if emphasize else "400"
        bg = (
            "background-color:rgba(120,120,120,0.08); border-radius:4px;"
            if emphasize
            else ""
        )

        label_col.markdown(
            f"<div style='font-size:{font_size}; font-weight:{weight}; "
            f"padding:6px 4px; {bg}'>{label}</div>",
            unsafe_allow_html=True,
        )
        for col, val, ok in ((old_col, old_val, old_ok), (new_col, new_val, new_ok)):
            text = f"₹{val:,.0f}" if ok else NOT_APPLICABLE
            col.markdown(
                f"<div style='text-align:center; font-size:{font_size}; "
                f"font-weight:{weight}; padding:6px 4px; {bg}'>{text}</div>",
                unsafe_allow_html=True,
            )

    def section_header(text):
        """
        Small-caps section label with an underline, used to visually
        group rows without needing a heavy st.divider() between every
        single section - dividers are reserved for the few places that
        mark a genuine phase change (inputs done -> now computing tax;
        tax done -> here's the final number).
        """
        st.markdown(
            f"<div style='font-size:0.8rem; font-weight:700; text-transform:uppercase; "
            f"letter-spacing:0.05em; color:rgba(120,120,120,0.9); margin-top:16px; "
            f"margin-bottom:4px; border-bottom:1px solid rgba(120,120,120,0.25); "
            f"padding-bottom:4px;'>{text}</div>",
            unsafe_allow_html=True,
        )

    with right_col:
        st.subheader("🧾 Regime Comparison")

        def running_total_row(label, old_val, new_val):
            """
            A 'subtotal so far' row - visually distinct (italic, blue
            tint, → prefix) from regular line items, so it reads as a
            checkpoint in the cascade (Gross Salary -> after Income ->
            Taxable Income) rather than another deduction to scan.
            """
            label_col, old_col, new_col = st.columns([1.5, 1, 1])
            style = (
                "font-size:0.88rem; font-style:italic; text-align:center; "
                "color:#60a5fa; padding:4px; background-color:rgba(59,130,246,0.08); "
                "border-radius:4px;"
            )
            label_col.markdown(
                f"<div style='font-size:0.88rem; font-style:italic; padding:4px; "
                f"color:#60a5fa;'>→ {label}</div>",
                unsafe_allow_html=True,
            )
            old_col.markdown(
                f"<div style='{style}'>₹{old_val:,.0f}</div>", unsafe_allow_html=True
            )
            new_col.markdown(
                f"<div style='{style}'>₹{new_val:,.0f}</div>", unsafe_allow_html=True
            )

        with st.container(border=True):
            header_label, header_old, header_new = st.columns([1.5, 1, 1])
            header_old.markdown(
                "<div style='text-align:center;'><h4>Old Regime</h4></div>",
                unsafe_allow_html=True,
            )
            header_new.markdown(
                "<div style='text-align:center;'><h4>New Regime</h4></div>",
                unsafe_allow_html=True,
            )

            running_total_row("Gross Salary", gross_salary, gross_salary)

            section_header("💰 Income")
            comparison_row(
                "Standard Deduction",
                full_tax_rules["standard_deduction_old"],
                full_tax_rules["standard_deduction_new"],
            )
            if other_source_income > 0:
                comparison_row(
                    "Other Source Income", other_source_income, other_source_income
                )
            if (
                hp_result_old["set_off_against_other_income"] != 0
                or hp_result_new["set_off_against_other_income"] != 0
            ):
                comparison_row(
                    "House Property Income",
                    hp_result_old["set_off_against_other_income"],
                    hp_result_new["set_off_against_other_income"],
                )

            income_after_std_deduction_old = (
                gross_salary
                + other_source_income
                + hp_result_old["set_off_against_other_income"]
                - full_tax_rules["standard_deduction_old"]
            )
            income_after_std_deduction_new = (
                gross_salary
                + other_source_income
                + hp_result_new["set_off_against_other_income"]
                - full_tax_rules["standard_deduction_new"]
            )
            running_total_row(
                "Income after Standard Deduction",
                income_after_std_deduction_old,
                income_after_std_deduction_new,
            )

            section_header("📉 Exemptions & Deductions")
            comparison_row("Professional Tax", professional_tax, 0, new_ok=False)
            comparison_row("HRA Exemption", hra_exemption, 0, new_ok=False)
            comparison_row("Allowances u/s 11", allowances_u_s_11, allowances_u_s_11)
            comparison_row("80C Deduction", deduction_80c, 0, new_ok=False)
            comparison_row("80CCD(1B) Deduction", deduction_80ccd_1b, 0, new_ok=False)
            comparison_row(
                "80CCD(2) Deduction", deduction_80ccd_2_old, deduction_80ccd_2_new
            )
            comparison_row("80G Deduction", deduction_80g, 0, new_ok=False)
            comparison_row("80D Deduction", deduction_80d, 0, new_ok=False)
            if other_source_income > 0:
                comparison_row(
                    "80TTA/80TTB Deduction", deduction_80tta_ttb, 0, new_ok=False
                )

            section_header("🧮 Taxable Income & Tax")
            comparison_row(
                "Taxable Income", taxable_income_old, taxable_income_new, emphasize=True
            )
            comparison_row("Tax Liability", tax_old, tax_new, emphasize=True)

            if (
                rebate_old > 0
                or rebate_new > 0
                or surcharge_old > 0
                or surcharge_new > 0
            ):
                section_header("➖ Rebate, Surcharge & Cess")
            else:
                section_header("➖ Cess")
            if rebate_old > 0 or rebate_new > 0:
                comparison_row("Section 87A Rebate", rebate_old, rebate_new)
            if surcharge_old > 0 or surcharge_new > 0:
                comparison_row("Surcharge", surcharge_old, surcharge_new)
            comparison_row("Cess (4%)", cess_old, cess_new)

            comparison_row("Net Tax Payable", net_tax_old, net_tax_new, emphasize=True)

            section_header("💵 ITR Settlement")
            st.caption(
                "Tax already deducted by your employer (Form16) or paid as "
                "advance tax - typically based on whichever regime/declarations "
                "you told your employer, which may not match your final "
                "numbers here (e.g. undeclared Other Source income)."
            )
            tax_already_paid = st.number_input(
                "Tax Already Paid (₹, annual)",
                min_value=0,
                value=0,
                key="full_tax_paid",
            )
            balance_old = calculate_balance_tax_payable(net_tax_old, tax_already_paid)
            balance_new = calculate_balance_tax_payable(net_tax_new, tax_already_paid)

            balance_label_col, bc1, bc2 = st.columns([2, 1, 1])

            def balance_box(balance):
                rounded = round(
                    balance
                )  # avoid float noise (-0.2) misreading as Refund
                if rounded > 0:
                    status, amount = "Payable", rounded
                    bg, fg = "rgba(239,68,68,0.15)", "#f87171"
                elif rounded < 0:
                    status, amount = "Refund", -rounded
                    bg, fg = "rgba(34,197,94,0.15)", "#4ade80"
                else:
                    status, amount = "Settled", 0
                    bg, fg = "rgba(59,130,246,0.15)", "#60a5fa"
                return (
                    f"<div style='background-color:{bg}; color:{fg}; "
                    f"border-radius:8px; padding:8px 6px; text-align:center; "
                    f"line-height:1.3;'>"
                    f"<div style='font-size:0.75rem; opacity:0.85;'>{status}</div>"
                    f"<div style='font-size:1rem; font-weight:700;'>₹{amount:,.0f}</div>"
                    f"</div>"
                )

            balance_label_col.markdown(
                "<div style='padding-top:8px;'><b>Balance</b></div>",
                unsafe_allow_html=True,
            )
            bc1.markdown(balance_box(balance_old), unsafe_allow_html=True)
            bc2.markdown(balance_box(balance_new), unsafe_allow_html=True)

            section_header("⏰ Advance Tax Interest")
            st.caption("Mandatory if tax after TDS is ₹10,000+ (Section 208).")

            adv_is_senior_exempt = st.checkbox(
                "Senior citizen (60+), no business income - exempt",
                value=(full_age_category != AGE_CATEGORY_BELOW_60),
                key="adv_senior_exempt",
                help="Section 207: fully exempt from advance tax regardless of amount.",
            )

            assessed_tax_old = max(0, round(net_tax_old - tax_already_paid))
            assessed_tax_new = max(0, round(net_tax_new - tax_already_paid))

            exempt_old = assessed_tax_old < ADVANCE_TAX_THRESHOLD
            exempt_new = assessed_tax_new < ADVANCE_TAX_THRESHOLD

            if adv_is_senior_exempt:
                st.info("Exempt under Section 207 - no interest applies.")
                interest_old = interest_new = 0
            elif exempt_old and exempt_new:
                st.success("Below ₹10,000 threshold - no obligation.")
                interest_old = interest_new = 0
            else:
                if exempt_old or exempt_new:
                    exempt_label = "Old Regime" if exempt_old else "New Regime"
                    st.caption(
                        f"{exempt_label} is below the ₹10,000 threshold (Section 208) "
                        "and is exempt in that column only."
                    )
                st.caption("Cumulative advance tax paid by each date:")
                qc1, qc2, qc3, qc4 = st.columns(4)
                paid_jun = qc1.number_input(
                    "15 Jun", min_value=0, value=0, key="adv_jun"
                )
                paid_sep = qc2.number_input(
                    "15 Sep",
                    min_value=0,
                    value=0,
                    key="adv_sep",
                    help="Cumulative total paid by this date, not just this quarter's payment.",
                )
                paid_dec = qc3.number_input(
                    "15 Dec",
                    min_value=0,
                    value=0,
                    key="adv_dec",
                    help="Cumulative total paid by this date.",
                )
                paid_mar = qc4.number_input(
                    "15 Mar",
                    min_value=0,
                    value=0,
                    key="adv_mar",
                    help="Cumulative total paid by this date.",
                )
                cumulative_paid = {
                    "15 Jun": paid_jun,
                    "15 Sep": paid_sep,
                    "15 Dec": paid_dec,
                    "15 Mar": paid_mar,
                }

                fy_start_year = int(full_fiscal_year.split(" ")[1].split("-")[0])
                assessment_year_start = date(fy_start_year + 1, 4, 1)
                payment_date = st.date_input(
                    "Return filed / balance tax paid on",
                    value=date(fy_start_year + 1, 7, 31),
                    min_value=assessment_year_start,
                    key="adv_payment_date",
                    help="Section 234B interest accrues monthly from 1 April "
                    "of the assessment year until this date.",
                )
                months_elapsed = months_elapsed_since(
                    assessment_year_start, payment_date
                )

                if exempt_old:
                    result_234b_old = {
                        "applicable": False,
                        "shortfall": 0,
                        "interest": 0,
                    }
                    result_234c_old = {"breakdown": [], "total_interest": 0}
                else:
                    result_234b_old = calculate_234b_interest(
                        assessed_tax_old, paid_mar, months_elapsed
                    )
                    result_234c_old = calculate_234c_interest(
                        assessed_tax_old, cumulative_paid
                    )

                if exempt_new:
                    result_234b_new = {
                        "applicable": False,
                        "shortfall": 0,
                        "interest": 0,
                    }
                    result_234c_new = {"breakdown": [], "total_interest": 0}
                else:
                    result_234b_new = calculate_234b_interest(
                        assessed_tax_new, paid_mar, months_elapsed
                    )
                    result_234c_new = calculate_234c_interest(
                        assessed_tax_new, cumulative_paid
                    )

                interest_old = (
                    result_234b_old["interest"] + result_234c_old["total_interest"]
                )
                interest_new = (
                    result_234b_new["interest"] + result_234c_new["total_interest"]
                )

                comparison_row(
                    "234B Interest",
                    result_234b_old["interest"],
                    result_234b_new["interest"],
                )
                comparison_row(
                    "234C Interest",
                    result_234c_old["total_interest"],
                    result_234c_new["total_interest"],
                )

            comparison_row("Total Interest", interest_old, interest_new)

            st.divider()
            comparison_row(
                "Total Tax + Interest",
                net_tax_old + interest_old,
                net_tax_new + interest_new,
                emphasize=True,
            )

            st.markdown("<div style='padding-top:8px;'></div>", unsafe_allow_html=True)
            final_balance_old = (net_tax_old + interest_old) - tax_already_paid
            final_balance_new = (net_tax_new + interest_new) - tax_already_paid
            final_balance_label_col, fbc1, fbc2 = st.columns([2, 1, 1])
            final_balance_label_col.markdown(
                "<div style='padding-top:8px;'><b>Final Balance</b></div>",
                unsafe_allow_html=True,
            )
            fbc1.markdown(balance_box(final_balance_old), unsafe_allow_html=True)
            fbc2.markdown(balance_box(final_balance_new), unsafe_allow_html=True)

            section_header("")
            if final_balance_old < final_balance_new:
                final_winner = "Old Regime"
                final_saving = final_balance_new - final_balance_old
            elif final_balance_new < final_balance_old:
                final_winner = "New Regime"
                final_saving = final_balance_old - final_balance_new
            else:
                final_winner = None
                final_saving = 0

            final_verdict_text = (
                f"✅ Choose {final_winner} — total saving = ₹{final_saving:,.0f}"
                if final_winner
                else "✅ Both regimes result in the same tax"
            )
            st.markdown(
                f"<div style='background-color:rgba(34,197,94,0.15); "
                f"color:#4ade80; border-radius:10px; padding:16px; "
                f"text-align:center; margin-top:8px;margin-bottom:16px;'>"
                f"<div style='font-size:1.3rem; font-weight:700;'>{final_verdict_text}</div>"
                f"<div style='font-size:0.75rem; opacity:0.8; margin-top:4px;'>"
                f"Final figure - includes Advance Tax Interest and everything above</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
