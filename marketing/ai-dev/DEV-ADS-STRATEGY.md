# Paid Search Strategy — VergeDocs Commercial Developer & Enterprise API

**Clean-Room Launch Target:** Google Ads + Microsoft Advertising (Bing)  
**Brand & Legal Entity:** VergeDocs · Operated by **Taurus Silver LLC** · `https://vergedocs.com` · `https://api.vergedocs.com`  
**Import File:** `DEV-PAID-SEARCH-ADS.csv` (validated by `../validate_ads_csvs.py` — 0 placeholders, 100% character-limit compliant)

---

## 1. Why Exact-Match API Keywords Only (No Broad Consumer Spend)
Consumer searches (`"open mpp file free"`, `"pub viewer"`) produce `$5` one-offs with low LTV and high ad-spend burn. Commercial developer searches (`"mpp to json api"`, `"parse access mdb api"`, `"primavera xer python api"`, `"convert pub to pdf api"`) capture engineers and CTOs who:
- Already have a company credit card or PO budget
- Subscribe to `$19/mo` Basic → `$79/mo` Pro → `$199/mo` Ultra → `$499–$2,500/mo` Enterprise / `$12k–$25k/yr` **VergeDocs Airgap** (`docker run vergedocs/airgap`)
- Retain for 12–36+ months once embedded in production pipelines

---

## 2. Campaign Architecture & Starting Budget

| Parameter | Setting | Rationale |
|---|---|---|
| **Networks** | Search Network ONLY (disable Display & Search Partners) | Eliminates low-intent bot/display clicks. |
| **Match Types** | 95% Exact Match, 5% Phrase Match | Prevents Google/Bing from burning budget on "free converter" queries. |
| **Geos** | US, Canada, UK, Australia, Germany, Netherlands, Nordics | Highest B2B API card & enterprise PO conversion rates. |
| **Starting Budget** | `$20/day` Google + `$10/day` Microsoft Ads (`$900/mo` cap) | Microsoft Ads (Bing) captures enterprise Windows/Office IT & developers at ~35–50% lower CPC. |
| **Bidding** | Manual CPC (`$2.00–$3.00` cap) until 30 verified Stripe conversions | Never run Maximize Clicks or automated tCPA with zero conversion history. |

---

## 3. Unit Economics & ROAS Math

| Scenario | Avg CPC | Clicks / $300 Spend | Paid API Conv. Rate | New Recurring Customers | Blended Starter MRR | 12-Month LTV (at 85% retention) | 12-Mo ROAS |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Conservative** | `$2.50` | `120` | `2.5%` | `3` | `$49/mo` avg | `$1,500` | **`5.0×`** |
| **Base Case** | `$2.25` | `133` | `4.0%` | `5` | `$79/mo` avg | `$4,030` | **`13.4×`** |
| **With 1 Airgap VPC Lead / Qtr** | `$2.25` | `400` (`$900`) | `1` Airgap close (`$12k/yr`) | `1` Enterprise + `15` API | — | `$24,000+` | **`26.7×`** |

---

## 4. Mandatory Negative Keyword List (Upload Day 1)
Block all zero-intent consumer & student traffic immediately:
- `free`, `online free`, `no signup`, `crack`, `keygen`, `torrent`, `pirate`
- `tutorial`, `homework`, `course`, `interview`, `jobs`, `salary`, `resume`
- `viewer download`, `open source`, `github`, `reddit`, `wikipedia`, `what is`

---

## 5. Conversion Tracking & Hard Stop-Loss Rules
1. **Track ONLY real money events** as Primary Conversions:
   - Verified Stripe Checkout completion (`api-basic`, `api-pro`, `api-ultra`) with actual dollar value
   - Verified **VergeDocs Airgap** Enterprise VPC inquiry (`POST https://api.vergedocs.com/v1/enterprise-intent` with valid work domain) as Secondary Conversion
   - **Never** optimize bidding on page views or "Copy snippet" clicks.
2. **14-Day Stop-Loss Discipline:**
   - Pause any keyword that spends `>$50` with `0` checkout starts or enterprise leads.
   - Reallocate budget weekly into the top 2 ad groups by verified Stripe revenue per click.
   - Review Search Terms report every 48 hours during Week 1–2 and add irrelevant queries to Negatives immediately.
