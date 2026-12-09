# Paid Search Playbook — Google Ads & Microsoft Ads (VergeDocs)

**Brand:** VergeDocs (Operated by **Taurus Silver LLC**) · **Domain:** `https://vergedocs.com` · **Support:** `support@vergedocs.com`  
**Import File:** [GOOGLE-AND-BING-ADS-EDITOR.csv](./GOOGLE-AND-BING-ADS-EDITOR.csv) (validated by `../validate_ads_csvs.py`)  
**Launch Budget:** `$20–$50/day` total across Google Ads + Microsoft Ads (exact-match only; zero Broad Match, zero Display/Audience Network!).

---

## 1. Non-Negotiable Campaign Guardrails

1. **Disable Microsoft Audience Network & Google Search Partners + Display Expansion** on Day 1. Prior MS Ads testing wasted ~17% of spend on Audience Network clicks with zero conversions.
2. **Exact Match ONLY at launch.** Add Phrase Match only after a keyword proves >= 2 verified paid orders.
3. **Exclude all "free / tutorial / crack / jobs" bleed** via the shared campaign-level negative keyword list included in `GOOGLE-AND-BING-ADS-EDITOR.csv`.
4. **Track real realized purchase conversions ONLY** (Stripe Checkout success webhook / Gumroad purchase thank-you) — never optimize automated bidding on pageviews or free preview clicks. Start on **Manual CPC** (or Maximize Clicks with a hard max CPC cap) for the first 14 days until 15+ verified sales accumulate.

---

## 2. Campaign Architecture & Daily Budget Split (`$30/day` Starter vs `$50/day` Scale)

| Campaign | Ad Groups | Target Landing Page (`vergedocs.com`) | Starter (`$30/day`) | Scale (`$50/day`) | Max CPC Cap |
| :--- | :--- | :--- | ---: | ---: | ---: |
| **C1: M365 Scan Relay (Dec 31 Cutoff)** | `M365_535_Error_Fix`, `M365_Copier_OAuth_Relay` | `https://vergedocs.com/tools/scan-to-email-microsoft-365/` | `$12/day` (40%) | `$20/day` (40%) | `$2.50` |
| **C2: IRS FIRE-to-IRIS 1099 (Jan Cutoff)** | `FIRE_Pub1220_to_IRIS`, `IRIS_1099_CSV_Split` | `https://vergedocs.com/tools/fire-to-iris-1099-converter/` | `$10/day` (33%) | `$18/day` (36%) | `$2.00` |
| **C3: Publisher Bulk Rescue (Oct EOL)** | `Bulk_PUB_Folder_Convert`, `Publisher_Retired_Migration` | `https://vergedocs.com/tools/bulk-publisher-converter/` | `$8/day` (27%) | `$12/day` (24%) | `$1.50` |

> **Why Microsoft Ads (Bing) matters here:** Corporate IT admins, CPA firms, churches, and schools disproportionately run Windows + Edge with Bing as default search — CPCs on Microsoft Ads for `535 5.7.139`, `IRS FIRE to IRIS`, and `Microsoft Publisher retired` are typically **35–55% lower** than Google Ads for identical B2B intent. Split budget **60% Google / 40% Microsoft Ads** once verified.

---

## 3. Unit Economics & Breakeven ROAS / CPA Table (`$20–$50/day`)

Assumptions: Stripe fee `2.9% + $0.30` (net ~96.5% on `$99`), Gumroad fee `~10%` (net ~90%). Table uses conservative **92% blended net margin** after payment fees.

| Campaign / SKU | Gross Price | Net Margin (92%) | Max Breakeven CPA | Target CPA (3× ROAS) | Est. Avg CPC | Breakeven Click-to-Paid CVR | Target Click-to-Paid CVR (3× ROAS) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Scan Relay — 1 Office** | `$99` | `$91.08` | `$91.08` | `$30.36` | `$2.25` | `2.47%` (1 in 40 clicks) | `7.41%` (1 in 14 clicks) |
| **Scan Relay — 10-Office MSP** | `$290` | `$266.80` | `$266.80` | `$88.93` | `$2.25` | `0.84%` (1 in 119 clicks) | `2.53%` (1 in 40 clicks) |
| **Scan Relay — 25-Office MSP** | `$625` | `$575.00` | `$575.00` | `$191.67` | `$2.25` | `0.39%` (1 in 256 clicks) | `1.17%` (1 in 85 clicks) |
| **FIRE-to-IRIS — 1 Payer** | `$49` | `$45.08` | `$45.08` | `$15.03` | `$1.60` | `3.55%` (1 in 28 clicks) | `10.65%` (1 in 9 clicks) |
| **FIRE-to-IRIS — Firm (Unlimited)** | `$149` | `$137.08` | `$137.08` | `$45.69` | `$1.60` | `1.17%` (1 in 86 clicks) | `3.50%` (1 in 29 clicks) |
| **Publisher Rescue — Personal** | `$49` | `$45.08` | `$45.08` | `$15.03` | `$1.25` | `2.77%` (1 in 36 clicks) | `8.32%` (1 in 12 clicks) |
| **Publisher Rescue — Org** | `$149` | `$137.08` | `$137.08` | `$45.69` | `$1.25` | `0.91%` (1 in 110 clicks) | `2.74%` (1 in 37 clicks) |
| **Publisher Rescue — 5-Tech IT** | `$299` | `$275.08` | `$275.08` | `$91.69` | `$1.25` | `0.45%` (1 in 220 clicks) | `1.36%` (1 in 73 clicks) |

### Blended Portfolio Math at `$35/day` (`$1,050/mo` Spend)
- **Scan Relay (`$14/day` = `$420/mo`):** ~187 clicks/mo. Just **3 single-office (`$99`) + 1 MSP 10-pack (`$290`)** = `$587` gross (**1.4× ROAS**); at a realistic 4% B2B conversion rate (7 orders, `$145` blended AOV) = **`$1,015/mo` (2.4× ROAS)**.
- **FIRE-to-IRIS (`$12/day` = `$360/mo`):** ~225 clicks/mo in peak Dec/Jan. At 4% CVR (9 orders, `$85` blended AOV across `$49`/`$149`) = **`$765/mo` (2.1× ROAS)**.
- **Publisher Rescue (`$9/day` = `$270/mo`):** ~216 clicks/mo. At 4% CVR (8–9 orders, `$85` blended AOV across `$49`/`$149`/`$299`) = **`$720/mo` (2.7× ROAS)**.

---

## 4. Negative Keyword Shield (Included in CSV)

Apply across **all 3 campaigns** on Day 1:
- **Freebie / Piracy:** `free`, `gratis`, `crack`, `keygen`, `pirate`, `torrent`, `open source`, `github`, `reddit`
- **Informational / Career:** `jobs`, `salary`, `career`, `resume`, `course`, `training`, `certification`, `meaning`, `definition`, `wikipedia`, `youtube`
- **Wrong Product / Support:** `customer service`, `phone number`, `login`, `sign in`, `password reset`, `driver download`, `ink`, `toner`, `paper jam`
- **Consumer / Unrelated:** `template free`, `google docs free`, `libreoffice`, `scribus`, `canva free`, `irs phone number`, `where is my refund`, `w-2 free`

---

## 5. Launch Day Import & 7-Day Optimization Checklist

1. **Pre-Flight Validation:** Run `python ../validate_ads_csvs.py` to confirm 0 placeholders, 100% headline/description char compliance, and 0 legacy brand terms.
2. **Import into Google Ads Editor** (`Account -> Import -> From file...`) and **Microsoft Advertising Editor** (identical columns; verify Search Network = Google/Bing Search ONLY, Audience Network = OFF).
3. **Verify Final URLs** on `https://vergedocs.com` return `HTTP 200` with Stripe & Gumroad (Card/PayPal) purchase conversion tags firing.
4. **Day 3 Check:** Inspect Search Terms report; add any non-buying query as an Exact Negative immediately.
5. **Day 7 Kill/Scale Rule:** Pause any ad group with `>= 40 clicks` and `0` checkout starts; shift budget to the ad group with the lowest Cost-per-Checkout-Start and highest AOV (`$149` / `$290` / `$299` buyers).
