# Explainable Tax Engine

A Python-based tax computation, reconciliation, and explainability
platform. Goal: not just "how much tax," but "why is my tax this
amount" — full traceability from source to final number.

## Status

🚧 Learning project, in progress. Currently built:

- [x] New Regime slab calculator
- [x] Old Regime slab calculator + side-by-side comparison
- [x] HRA exemption calculator (Section 10(13A))
- [x] 80C deduction (capped)
- [x] 80CCD(1B) NPS deduction (capped)
- [x] Combined taxable income flow (salary → exemptions → deductions → tax)
- [x] 80CCD(2) employer NPS deduction (allowed in both regimes; Old Regime 10% private/14% govt, New Regime 14% for everyone)
- [x] 80G donations (simplified, 100% category)
- [x] 80D (health insurance, self + parents, senior citizen limits)
- [x] Health & Education Cess (4% on tax)
- [x] Section 288A/288B rounding (nearest ₹10, taxable income)
- [x] Section 87A rebate (year-dependent - New Regime up to ₹12L / cap ₹60,000 as of FY 2025-26+, was ₹7L / ₹25,000 pre-FY 2025-26; Old Regime up to ₹5L / cap ₹12,500, unchanged across years - zero tax below threshold)
- [x] Section 87A marginal relief (just above the threshold)
- [x] Senior Citizen (60-79) / Super Senior Citizen (80+) Old Regime slabs
- [x] Surcharge for high incomes (>₹50L, with marginal relief; Old Regime 10/15/25/37%, New Regime capped at 25%)
- [x] Income from Other Sources - Savings Bank interest, Deposit (FD/PO/NSC) interest, Dividend, Others - all taxed in both regimes
- [x] 80TTA/80TTB deduction on Savings Bank + Deposit interest only (₹10,000 non-senior savings-only / ₹50,000 senior both-interest, Old Regime only)
- [x] Full Computation tab redesigned as a single Old vs New Regime comparison table (section by section, with "Not Applicable" for regime-restricted items) + hover (ⓘ) tooltips on each input section
- [x] ITR Settlement: enter Tax Already Paid (TDS/Advance Tax) and see Balance Payable / Refund per regime - handles the "employer deducted TDS under one regime/declaration, but final filing differs" scenario
- [x] Tax Year dropdown (FY 2023-24 through FY 2026-27) - New Regime slabs and 87A rebate threshold/cap are looked up per year via `TAX_RULES_BY_YEAR`; Old Regime and all deduction limits stay constant across years since they haven't changed
- [x] Allowances u/s 11 (Earlier Section 10) - other exempt salary allowances (LTA, Transport, Children Education, etc.) beyond HRA, subtracted before taxable income in both regimes
- [x] House Property income + Section 24(b) home loan interest - self-occupied (interest-only loss, capped ₹2L/₹30K, **fully disallowed under New Regime**) and let-out (rent − municipal tax − 30% standard deduction − uncapped interest, same formula both regimes). Regime-specific loss set-off: Old Regime caps usable loss at ₹2L/year with 8-year carry-forward (Section 71(3A)); New Regime loss is fully quarantined - can't offset other income and doesn't carry forward at all
- [x] Multi-Period Salary Structure (HRA Calculator tab) - handles mid-year appraisals (e.g. Apr-Dec at one rate, Jan-Mar after a raise). One reusable form (Start Month, Duration, Earnings, Deductions, one-time payments) → Add → grows a Periods table; monthly breakdown tables validate against a real payslip line-by-line; a `distribute_evenly()` helper ensures monthly splits sum back to the input exactly (no rounding drift); final HRA exemption computed via the annual-aggregate method from the summed totals. **Now linked to the Full Computation tab** via a "Pull totals from HRA Calculator tab" button - populates Gross Salary/Basic/HRA Received/Rent/Metro/**Professional Tax**/**Employer NPS** from the computed totals (still editable after pulling) instead of requiring manual re-entry. Pulling Employer NPS also switches the 80CCD(2) input to manual entry (off the 10%/14%-of-Basic auto-calc), since the employer NPS figure entered in the HRA Calculator periods is already folded into Gross Salary - leaving auto-calc on after a pull would let the 80CCD(2) deduction silently drift from the amount that's actually sitting inside Gross Salary
- [x] Section 234B/234C Advance Tax Interest - Section 208 threshold (₹10,000) and Section 207 senior-citizen exemption, evaluated **independently per regime** (a regime can be exempt on its own even if the other regime is above the threshold); 234B (< 90% of assessed tax paid → 1%/month on shortfall) and 234C (quarterly instalment shortfalls, with the 12%/36% trigger-tolerance vs. 15%/45% target-for-shortfall distinction). **Verified to the exact rupee against a real Income Tax e-Filing portal computation** (not just a secondary source) - this caught and fixed an incorrect "round down to nearest ₹100" assumption; the actual rule rounds only the final interest per instalment, to the nearest rupee
- [x] Comparison table redesign - Gross Salary shown at top, running-total checkpoints after each section, Tax Already Paid input moved into the comparison column itself (ITR Settlement), Advance Tax Interest merged into the same column (computed for both regimes side by side, not a regime picker) ending in a "Total Tax, Fee and Interest" + Final Balance row mirroring the e-Filing portal's own D11 summary structure; rarely-used input sections (House Property, Other Sources, Allowances u/s 11, 80G) collapsed into expanders by default to reduce page length
- [x] HRA Calculator "Add Period" form now resets after each add (all Earnings/Deductions/Misc fields back to 0, Number of Months back to 1, Start Month auto-advanced to right after the period just added) instead of leaving the previous period's values sitting in the fields - removes the need to manually clear every field before entering the next period
- [x] Regime Comparison verdict promoted out of the bottom of a long page: a quick-verdict banner (based on Net Tax Payable, before Advance Tax Interest) now sits at the top of the comparison card, and the final verdict at the bottom is restyled as a matching prominent card instead of a plain success/info line - both states are explicit about whether Advance Tax Interest is included, since that figure depends on widgets (Tax Already Paid, payment date, etc.) rendered further down the page and can't be known at the top
- [ ] 80EE / 80EEA (additional home loan interest, on top of 24(b))
- [ ] 80E, 80GG, 80U, 80DD, 80DDB, broader 80G/80GGA/80GGC categories
- [ ] Capital Gains module
- [ ] Rebate u/s 89(1) (Form 10E, arrears relief)
- [ ] Family pension standard deduction (Sec 57(iia))
- [ ] Form16 / AIS / ITR import
- [ ] Reconciliation engine
- [ ] Explainability report (PDF export)

See `PLAN.md` for the full original design doc and roadmap.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate   # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```bash
streamlit run app.py
```

## Run logic without the UI

```bash
python3 tax_logic.py
```

## Project structure

```
explainable-tax-engine/
├── app.py            # Streamlit UI - imports functions from tax_logic.py
├── tax_logic.py       # Pure tax calculation logic, no UI code
├── requirements.txt
├── .gitignore
├── README.md
├── PLAN.md            # Original design/vision doc
└── data/
    └── sample/        # Fake/redacted example data only - never real documents
```

## A note on data privacy

This repo intentionally never contains real payslips, Form16, AIS, or
ITR files. Any real personal documents used for local testing/reference
should be kept under a folder matched by `.gitignore` (e.g. `dist/`,
already ignored for Python packaging purposes) so they're never staged
or committed. If you want sample data for testing, create fake or
redacted numbers under `data/sample/`.

Input widgets in `app.py` should always default to `0` or generic
round placeholder values - never a real figure copied from an actual
payslip/Form16/ITR, even temporarily during development, since that
figure would otherwise ship inside tracked source code rather than
staying confined to the git-ignored `dist/` folder above.