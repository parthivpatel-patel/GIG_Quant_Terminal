# Market flow feasibility

Reviewed 2026-11-05 from pages this environment could retrieve. No options-sweep, dark-pool print, or institutional order-flow feed is connected. No FINRA or SEC transaction file was downloaded.

## SEC insider transaction disclosures

The Data.gov catalog entry [Insider Transactions Data Sets](https://catalog.data.gov/dataset/insider-transactions-data-sets) returned HTTP 200. Its JSON-LD `dateModified` is `2026-07-09T11:17:07Z`. The description says the sets are extracted from the XML portions of Forms 3, 4, and 5, presented without change from the as-filed submissions, and that the Commission does not guarantee accuracy. It says the data is not a substitute for the filings.

The catalog lists 82 quarterly zip resources, including `2023q1` through `2023q4` and a latest file named `2026q2_form345.zip`. The JSON-LD `license` is `https://www.usa.gov/government-copyright`. That page also returned HTTP 200. It says federal website materials may be copyrighted or otherwise restricted, and that a user should check with the agency before using them. It is not a public-domain grant.

`https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/2023q1_form345.zip` and `https://www.sec.gov/files/insider_transactions_readme.pdf` both returned HTTP 403 from this environment. The SEC data-research pages returned HTTP 403 as well. No insider file was parsed, and no insider study was run.

EDGAR itself stays unwired. `docs/integrations/API_REQUIREMENTS.md` already records that a real contact email is required in `EDGAR_USER_AGENT` before any EDGAR request. This pass did not ask for one and did not call EDGAR.

## FINRA aggregate off-exchange statistics

`https://www.finra.org/finra-data/otc-transparency` and `https://www.finra.org/finra-data` returned HTTP 403. `https://otctransparency.finra.org/` returned HTTP 200. The document title is "OTC Transparency Data". The visible footer says the mark is reserved. The application bundle `main-BJMUYDGJ.js` (retrieved with that page, HTTP 200) contains the terms a visitor must accept before the data is shown:

> All the information on this website is published in good faith and for general information purpose only and subject to change without notice. The information is based on data reported to FINRA, and FINRA does not make any warranties about the completeness, timeliness, reliability or accuracy of this information. ... Attribution shall be given to FINRA in all copyrightable works which are created using the information contained on this website. ... OTC Transparency data is provided via http://www.finra.org/industry/OTC-Transparency and is copyrighted by FINRA.

The same bundle says access requires agreeing to those terms. No FINRA file was downloaded, vendored, or drawn. Aggregate off-exchange statistics are not in the terminal.

## Mathematical options pricing

`gig.options.black_scholes` already prices a European contract and returns Greeks labelled `MODEL_ESTIMATE`. Those numbers are a formula. They are not observed option trades, sweeps, or open interest. The existing options workspace uses that kernel on admitted or authored inputs. This pass did not add a second pricer and did not present the formula as flow.

## What was not built

A Market Flow screen needs a file this process can read under terms that allow the use. The SEC zips were blocked, and the FINRA application is copyrighted and gated. Building a chart from either source now would mean inventing the observations. No market-flow route or panel was added.

The Treasury par-yield study in the research organization is a yield-curve question. It is not options flow and not off-exchange volume.

## 2026-11-09 engineering continuation: authored scenario vertical

The preceding provider findings remain historical access evidence dated
2026-11-05, not a claim of a new provider connection or a new licensing review.
No additional SEC, FINRA or congressional file was retrieved in this change.

The initial Market Flow workspace now exposes a machine-readable source
admission register and an explicit authored options scenario laboratory. The
register distinguishes unavailable observed options flow, FINRA terms/access
blockers, SEC access/contact blockers and unknown congressional-data eligibility.
It records official source links, cost conditions, delay/coverage uncertainty and
redistribution limitations without treating public website access as permission.

The laboratory reuses `gig.options.portfolio_exposure` and `scenario_grid`, which
reuse the existing European Black–Scholes kernel. Its only admitted inputs are
explicit `USER_AUTHORED_ASSUMPTIONS`, classified `SYNTHETIC`, in USD for one
underlying and a common expiry. It supports up to 32 signed hypothetical option
legs, 41 spot scenarios, contract multipliers, documented Greek units,
mark-to-model changes, terminal intrinsic payoff minus unfinanced model premium,
and user-specified local risk thresholds. Threshold crossings are **modeled
scenario alerts**, never unusual-options-activity observations. Short hypothetical
legs do not establish funded-accounting support, collateral or borrowing rules.

European cash settlement, ACT/365F, constant authored volatility/rates and omitted
financing/transaction costs are explicit assumptions. Scenario losses cover only
the supplied grid. A passing threshold is not a risk admission or execution
approval. Dealer positioning, observed open interest, aggregate dealer gamma and
observed flow remain unavailable or unknown, never filled with zero.

The response carries canonical input/evidence identities and is exportable as
JSON for deterministic local replay. It is stateless; it does **not** implement a
durable market watchlist, asynchronous market monitoring or provider alerts.
No broker connection, order path, external API or paid resource is introduced.

## 2026-11-10: observed CFTC aggregate positioning

A lawful zero-cost observed vertical is now admitted independently of the
modeled-options laboratory: CFTC TFF Futures Only aggregate Euro FX positioning,
dataset `gpe5-46if`, contract market `099741`, 52 official 2023 reports.
[Source/access and numerical contracts](CFTC_POSITIONING.md) record the verified
CFTC public-domain government-information policy and explicit no-token API FAQ,
actual source acquisition, exact source hash and attribution. The dataset's
license metadata itself is null; no license grant was inferred from that field.

The snapshot displays exact long/short/net contracts, open interest, prior-only
historical ranks and adjacent-report-week changes. It is **HISTORICAL / STALE**,
not current positioning, individual transactions, executable liquidity or actual
fund flows. Report-date labels are not publication timestamps; historical
publication/revision clocks remain UNKNOWN and point-in-time trading admission
is disabled. No provider request occurs when opening the workspace.

This does not change the SEC contact/access blocker, FINRA terms blocker,
options-print/OI entitlement gap or unknown congressional source eligibility.
No options sweeps, dark-pool transactions, institutional prints or dealer gamma
observations were manufactured. The existing authored options model remains
separate, and all brokerage execution remains disabled.

The paired positioning view uses the two pinned CFTC futures-only extracts. It matches observation dates and divides each category’s net contracts by that market’s own open interest. The 13-week change correlation requires at least eight paired consecutive-week changes. The optional knowledge cutoff must cover acquisition of both extracts. In the December 26, 2023 report, leveraged funds’ net shares were −0.60% in Euro FX and −16.47% in E-mini S&P 500. Their 13 paired weekly changes had a correlation of 0.340. These figures describe historical positions. [CFTC source and access terms](CFTC_POSITIONING.md)

### WTI futures positioning

Market Flow includes 52 official weekly NYMEX WTI reports for 2023 from the CFTC Disaggregated Futures Only series, contract 067651. Both sides of each report reconcile to open interest. On December 26 managed money was net long 107,403 contracts, up 20,075 from the prior report, against open interest of 1,554,682. These are aggregate contract counts. The extract supplies neither trade prices nor physical inventories. The saved response records its acquisition time and the CFTC public-domain policy. Original release and revision times remain unknown. [CFTC dataset](https://publicreporting.cftc.gov/api/views/72hh-3qpy.json) · [CFTC reuse policy](https://www.cftc.gov/WebPolicy/index.htm)
