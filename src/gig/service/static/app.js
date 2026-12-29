/* GIG local research terminal. Backend truth states and source evidence are retained. */
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const sections = [
    { id: "command-center", label: "Command Center", icon: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z", description: "Portfolio intelligence, research, and operational controls." },
    { id: "markets", label: "Markets", icon: "M3 17l5-5 4 3 8-10M15 5h5v5M3 21h18", description: "Market observations, instrument identity, freshness, and source provenance." },
    { id: "signals", label: "Signals", icon: "M3 12h4l3-8 4 16 3-8h4", description: "Factor research and model scores. Research outputs require trading approval." },
    { id: "portfolio", label: "Portfolio", icon: "M3 7h18v13H3zM8 7V3h8v4M3 12h18M10 12v3h4v-3", description: "Portfolio construction, constraints, allocation, and exposure evidence." },
    { id: "risk", label: "Risk", icon: "M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6zM12 8v5M12 16h.01", description: "Risk estimates, stress scenarios, and valuation assumptions." },
    { id: "models", label: "Models", icon: "M5 5h4v4H5zM15 5h4v4h-4zM10 16h4v4h-4zM7 9v4h10V9M12 13v3", description: "Model capability, versions, diagnostics, and reproducible CPU research." },
    { id: "news", label: "NLP / News", icon: "M4 4h13v16H4zM17 8h3v12h-3M7 7h7M7 11h7M7 15h4", description: "Attributed financial text, entity links, and sentiment evidence." },
    { id: "stat-arb", label: "Statistical Arbitrage", icon: "M3 6c6 0 6 12 12 12h6M3 18c6 0 6-12 12-12h6", description: "Spread research, hedge ratios, mean reversion, and uncertainty." },
    { id: "options", label: "Options", icon: "M3 20h18M4 16c4-13 12-13 16 0M12 3v17", description: "European option estimates, volatility structures, and numerical diagnostics." },
    { id: "execution", label: "Execution", icon: "M4 7h15M15 3l4 4-4 4M20 17H5M9 13l-4 4 4 4", description: "Offline order lifecycle and reconciliation. Broker connectivity is disabled by default." },
    { id: "research", label: "Research", icon: "M9 3h6M10 3v6L4 19c-.5 1 .5 2 2 2h12c1.5 0 2.5-1 2-2L14 9V3M7 15h10", description: "Reproducible experiments, research artifacts, and evidence-backed analysis." },
    { id: "operations", label: "Operations", icon: "M3 12h4l3-7 4 14 3-7h4M4 3h16M4 21h16", description: "Dependency readiness, safe configuration, restart recovery, and operating status." },
    { id: "global-intelligence", label: "Global Intelligence", icon: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18", description: "Hazards, geopolitical and delayed defense research with source, clocks, uncertainty and verification. Not a live or tactical feed." },
    { id: "observatory", label: "Research Observatory", icon: "M12 3v3M12 18v3M3 12h3M18 12h3M6 6l2 2M16 16l2 2M18 6l-2 2M8 16l-2 2M12 8a4 4 0 1 0 0 8a4 4 0 0 0 0-8", description: "Scheduler, backlog, and skeptic verdicts. Synthetic jobs stay labelled synthetic. The Treasury study uses the official 2023 par-yield file." },
    { id: "charts", label: "Market Charts", icon: "M5 3v18M12 3v18M19 3v18M3 7h4v9H3zM10 5h4v6h-4zM17 9h4v8h-4z", description: "Candlestick, OHLC, line and area charts with volume and backend-computed indicators, on admitted bars or the labelled synthetic demo." },
    { id: "market-flow", label: "Market Flow Intelligence", icon: "M3 17l4-8 5 6 4-10 5 6M3 21h18", description: "Source-access evidence and authored options scenarios. Observed options prints, sweeps and off-exchange activity are unavailable." },
  ];
  const validStates = new Set(["AVAILABLE", "UNAVAILABLE", "UNKNOWN", "ERROR", "STALE"]);
  const workspaceActions = { "workspace-bars": "bars", "workspace-news": "news", "workspace-research": "research", "workspace-simulate": "simulate", "workspace-ingest": "ingest", "workspace-treasury": "ingest", "workspace-universe": "universe", "workspace-train-sequence": "train-sequence", "workspace-predict-sequence": "predict-sequence", "workspace-finbert": "finbert", "workspace-execution-engine": "execution-engine" };
  Object.assign(workspaceActions, { "workspace-pipeline-bars": "bars", "workspace-pipeline-universe": "universe", "workspace-research-dataset": "research-dataset", "workspace-research-model": "research-model", "workspace-research-gpr": "research-model", "workspace-research-rf": "research-model", "workspace-research-xt": "research-model", "workspace-research-svr": "research-model", "workspace-research-knn": "research-model", "workspace-research-bayes": "research-model", "workspace-research-gam": "research-model", "workspace-research-glm": "research-model", "workspace-research-predict": "research-predict", "workspace-research-allocate": "research-allocate", "workspace-research-prepare": "research-prepare", "workspace-portfolio-accounting": "portfolio-accounting", "workspace-offline-dispatch": "execution-engine", "workspace-offline-fill": "execution-engine", "workspace-schedule-twap": "execution-engine", "workspace-advance-clock": "execution-engine" });
  Object.assign(workspaceActions, { "workspace-pairs-research": "pairs-research", "workspace-pairs-replay": "pairs-replay", "workspace-options-admit": "options-admit", "workspace-options-research": "options-research", "workspace-options-replay": "options-replay", "workspace-research-signals": "research-signals", "workspace-research-signals-pairs": "research-signals", "workspace-signals-replay": "signals-replay", "workspace-research-screen": "research-screen", "workspace-research-discover": "research-screen", "workspace-research-factor": "research-screen", "workspace-research-pairs": "research-screen", "workspace-research-options": "research-screen", "workspace-research-options-scan": "research-screen", "workspace-research-options-structures": "research-screen", "workspace-research-monitor": "research-screen", "workspace-research-enrich": "research-screen", "workspace-research-fi-findings": "research-screen", "workspace-fi-findings-replay": "research-screen", "workspace-monitor-replay": "research-screen", "workspace-enrich-replay": "research-screen", "workspace-options-scan-replay": "research-screen", "workspace-options-structures-replay": "research-screen", "workspace-options-link-replay": "research-screen", "workspace-screen-replay": "screen-replay", "workspace-allocate-signals": "research-allocate", "workspace-allocate-screen": "research-allocate", "workspace-allocate-pairs": "research-allocate", "workspace-research-strategy": "research-strategy", "workspace-research-size": "research-strategy", "workspace-size-from-rebalance": "research-strategy", "workspace-research-cycle": "research-strategy", "workspace-research-watch": "research-strategy", "workspace-research-exit-eval": "research-strategy", "workspace-research-feedback": "research-strategy", "workspace-research-invalidate": "research-strategy", "workspace-research-schedule": "research-strategy", "workspace-research-schedule-tick": "research-strategy", "workspace-research-due-schedules": "research-strategy", "workspace-research-tick-due": "research-strategy", "workspace-research-estimate-cost": "research-strategy", "workspace-research-cost-rebalance": "research-strategy", "workspace-cost-rebalance-replay": "research-strategy", "workspace-research-factor-exposure": "research-strategy", "workspace-factor-exposure-replay": "research-strategy", "workspace-research-factor-rebalance": "research-strategy", "workspace-factor-rebalance-replay": "research-strategy", "workspace-research-factor-attribution": "research-strategy", "workspace-factor-attribution-replay": "research-strategy", "workspace-estimate-cost-replay": "research-strategy", "workspace-strategy-replay": "research-strategy", "workspace-size-replay": "research-strategy", "workspace-cycle-replay": "research-strategy", "workspace-watch-replay": "research-strategy", "workspace-exit-eval-replay": "research-strategy", "workspace-feedback-replay": "research-strategy", "workspace-invalidate-replay": "research-strategy" });
  Object.assign(workspaceActions, { "workspace-financial-reference": "financial-intelligence", "workspace-financial-wti": "financial-intelligence", "workspace-financial-search": "financial-intelligence", "workspace-financial-answer": "financial-intelligence", "workspace-financial-replay": "financial-intelligence", "workspace-financial-verify": "financial-intelligence", "workspace-financial-latent": "financial-intelligence", "workspace-financial-hybrid": "financial-intelligence", "workspace-financial-facts": "financial-intelligence", "workspace-financial-entity-protocol": "financial-intelligence", "workspace-financial-entities": "financial-intelligence" });
  const financialResearchKinds = ["workspace-financial-peer-admit", "workspace-financial-peers", "workspace-financial-brief", "workspace-financial-guidance-history", "workspace-financial-xbrl-margin", "workspace-financial-ttm-admit", "workspace-financial-xbrl-ttm", "workspace-financial-quarter-admit", "workspace-financial-xbrl-quarter", "workspace-financial-call-revision", "workspace-financial-guidance", "workspace-financial-dependency-stress", "workspace-financial-dependency-changes", "workspace-financial-paths", "workspace-financial-supply-document", "workspace-financial-supply-claims", "workspace-financial-ocr", "workspace-financial-pdf", "workspace-financial-bridge-admit", "workspace-financial-xbrl-bridge", "workspace-financial-xbrl-period", "workspace-financial-html", "workspace-financial-statements", "workspace-financial-digest", "workspace-financial-watch", "workspace-financial-watch-check", "workspace-financial-watch-history", "workspace-financial-investigate", "workspace-financial-call", "workspace-financial-transcript", "workspace-financial-compare", "workspace-financial-mention-diff", "workspace-financial-entity-graph", "workspace-financial-record-replay", "workspace-financial-source-review", "workspace-financial-xbrl-admit", "workspace-financial-xbrl", "workspace-financial-xbrl-compare"];
  const calculatorJournalKinds = ["workspace-calculator-save", "workspace-calculator-replay", "workspace-calculator-dataset", "workspace-calculator-covariance", "workspace-calculator-factor-neutral", "workspace-calculator-panel-beta", "workspace-calculator-size", "workspace-calculator-screen", "workspace-calculator-options", "workspace-calculator-size-record", "workspace-calculator-local-vol", "workspace-calculator-market-neutral", "workspace-calculator-multi-period", "workspace-calculator-robust", "workspace-calculator-reverse-stress", "workspace-calculator-hedge", "workspace-calculator-model-weights", "workspace-calculator-surface", "workspace-calculator-volatility", "workspace-calculator-factors", "workspace-calculator-events", "workspace-calculator-event-drift", "workspace-calculator-basket", "workspace-calculator-dispersion", "workspace-calculator-tuning", "workspace-calculator-contribution", "workspace-calculator-retraining", "workspace-calculator-drift"];
  for (const kind of financialResearchKinds) workspaceActions[kind] = "financial-intelligence";
  workspaceActions["workspace-engine-book-comparison"] = "calculator-journal";
  const alphaTeam = {
    study: ["Run the research team", "Seven fixed roles search stored bars for factors, challenge the winners and size a dollar-neutral book. Repeated studies of the same dates need stronger evidence. The result waits for your approval. Nothing is traded."],
    list: ["List studies", "Every saved study, its state and the current promoted signal in each universe."],
    approve: ["Approve tracking", "Start scoring this proposal on dates after its decision. This does not trade or promote it."],
    reject: ["Reject proposal", "Close this proposal. It stays in the ledger and its later dates stay counted."],
    review: ["Review later results", "Score a tracked study on outcomes after its decision date. A failed review rolls it back at once. Reviewing often does not raise the chance of a false confirmation."],
    "review-all": ["Review all tracked studies", "Review every tracked, confirmed or promoted study up to the cutoff. Studies that cannot be reviewed are listed with the reason."],
    promote: ["Promote signal", "Make a confirmed study the current research signal for its universe. This does not trade it."],
    rollback: ["Roll back signal", "Withdraw this study. The promoted study it replaced becomes current again."],
    book: ["Size current book", "Apply the saved factors to the latest stored bars. Nothing is refitted, saved or traded."],
    simulate: ["Simulate trading", "Trade a tracked study in whole shares from its decision date to the latest stored bar, with cash, volume limits, spread, impact, fees and borrow. It shows what each cost took. A study whose latest simulation hit its loss limit or lost its profit to costs cannot be promoted. No order is sent."],
    replay: ["Replay study", "Run a saved study again from its pinned bars, and its latest simulation from the bars known at its cutoff. Any difference is an integrity failure."],
  };
  for (const step of Object.keys(alphaTeam)) workspaceActions["workspace-alpha-team-" + step] = "alpha-team";
  for (const kind of calculatorJournalKinds) workspaceActions[kind] = "calculator-journal";
  workspaceActions["workspace-options-overlay"] = "options-overlay";
  // BEGIN GENERATED BOUNDED FAMILIES
  const boundedFamilies = [
    ["huber", "Huber robust regression · saved dataset", "Bounded CPU Huber regression (epsilon 1.35, fixed L2 1e-4) on admitted saved data: 20–256 training rows, 16 features, 16 fits. Outlier down-weighting uses training residuals only; no hindsight filtering. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["ransac", "RANSAC consensus regression · saved dataset", "Bounded CPU RANSAC least squares on admitted saved data: 64 seeded trials, majority consensus set, training-MAD threshold, 20–256 training rows and 16 fits. Excluded training rows are recorded, not deleted from evidence. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["quantile", "Linear quantile regression · 10/50/90", "Bounded CPU linear quantile regression at fixed 10%, 50% and 90% levels (HiGHS linear programs, no penalty): 20–256 training rows, 16 features, 16 folds. The estimate is a conditional median; the 10–90 band is NOT calibrated and quantiles may cross. Pinball loss, crossing and coverage are reported. Allocation, promotion and trading remain unapproved.", 40],
    ["adaboost", "AdaBoost.R2 regression · saved dataset", "Bounded CPU AdaBoost.R2 on admitted saved data: 16 depth-2 trees, learning rate 0.5, linear loss, seeded training-only reweighting, 20–256 training rows and 16 fits. The weighted-median estimate has no predictive distribution. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["mlp", "Multilayer perceptron · saved dataset", "Bounded CPU multilayer perceptron on admitted saved data: one 8-unit tanh layer, fixed L2 0.01, at most 256 L-BFGS iterations, seeded initialization, 20–256 training rows and 16 fits. An exhausted iteration budget is recorded, not hidden. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["xgboost", "XGBoost exact trees · saved dataset", "Bounded CPU XGBoost on admitted saved data: 32 depth-2 trees by the exact greedy method, learning rate 0.1, L2 1, minimum child weight 3, squared error, one thread, 20–256 training rows and 16 fits. Trees are exported to JSON and replayed without the library; the CPU-only package is used, never a GPU build. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["catboost", "CatBoost ordered boosting · saved dataset", "Bounded CPU CatBoost on admitted saved data: 32 depth-2 oblivious trees with ordered boosting, learning rate 0.1, L2 3, 32 borders, no bootstrap, one thread, 20–256 training rows and 16 fits. Only numeric features are admitted, so no categorical target statistics are computed. Trees are exported to JSON and replayed without the library. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["ngboost", "NGBoost algorithm · Normal distribution", "Bounded CPU natural-gradient boosting of a Normal distribution on admitted saved data: at most 32 stages of depth-2 trees for location and log scale, learning rate 0.05, full batches, NGBoost line search, 20–256 training rows and 16 fits. The published algorithm is implemented here on scikit-learn trees; the ngboost package is not a dependency. The standard deviation is a model output, NOT a calibrated interval; Gaussian log score, CRPS and 90% coverage are reported against the unconditional training Normal. Allocation, promotion and trading remain unapproved.", 40],
    ["ebm", "Explainable boosting machine · saved dataset", "Bounded CPU explainable boosting machine on admitted saved data: additive per-feature shape functions on at most 32 bins plus at most two pair terms chosen on the training fold only, one bag, at most 200 rounds with a seeded 15% training-fold stopping split, 20–256 training rows and 16 fits. Bins and scores are exported to JSON and replayed without the library; shape functions describe the fit, not causes. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["gmm", "Gaussian mixture regimes · saved dataset", "Bounded CPU two-component diagonal Gaussian mixture on admitted features: 20–256 training rows, 16 features, 512 EM iterations, seeded, 16 fits. Reports holdout log-density against a single-Gaussian baseline; component labels are statistical clusters, not validated market regimes. Labels are never read. Outputs are descriptive diagnostics, not return forecasts; uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["kmeans", "K-means clustering · saved dataset", "Bounded CPU K-means with three clusters on admitted features: 4 seeded starts, Lloyd iterations to exact convergence, 20–256 training rows, 16 fits. Reports holdout distance to the nearest center against the one-cluster baseline. Spectral clustering is the separate spectral family. Labels are never read. Outputs are descriptive diagnostics, not return forecasts; uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["pca", "Principal components · saved dataset", "Bounded CPU two-component PCA on admitted features (3–16 varying features): training-only directions with a fixed sign convention, 20–256 training rows, 16 fits. Reports holdout reconstruction error against the training-mean baseline. Labels are never read. Outputs are descriptive diagnostics, not return forecasts; uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["ica", "Independent components · saved dataset", "Bounded CPU FastICA with two sources on admitted features: log-cosh contrast, 512 iterations, seeded; a fit that exhausts its iterations is reported as unconverged and its sources are only a whitening rotation. Sources are ordered by training excess kurtosis with a fixed sign convention. Statistical independence is not tested. Labels are never read. Outputs are descriptive diagnostics, not return forecasts; uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["nmf", "Nonnegative factorization · nonnegative features", "Bounded CPU two-part nonnegative matrix factorization for datasets whose every feature is nonnegative; signed features are refused, never shifted. Training-maximum scaling, NNDSVDa start, 2000 coordinate-descent iterations, 16 fits. Reports holdout reconstruction error against the training-mean profile. Labels are never read. Outputs are descriptive diagnostics, not return forecasts; uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["autoencoder", "Autoencoder anomaly score · saved dataset", "Bounded CPU autoencoder on admitted features (3–16 varying features): one two-unit tanh bottleneck, 300 full-batch Adam steps, seeded, one thread, 16 fits. Reports holdout reconstruction error against the training-mean baseline; a high error is an unvalidated anomaly score. Variational models are unavailable. Labels are never read. Outputs are descriptive diagnostics, not return forecasts; uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["ard", "Automatic relevance determination · saved dataset", "Bounded CPU ARD regression on admitted features: evidence iteration with fixed priors, coefficients pruned at precision 10,000, at most 300 iterations, 20–256 training rows, 16 fits. A fit that keeps no coefficient is refused. The posterior mean is not a calibrated predictive interval. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["sarima", "Seasonal ARIMA · return history", "Bounded CPU SARIMA(1,0,0)(1,0,0,4) with intercept by Gaussian state-space maximum likelihood on each instrument's admitted return history: 48–256 training rows, 200 iterations, 16 fits. Differencing and moving-average terms are unavailable. The seasonal period is fixed at 4, not estimated. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 48],
    ["vecm", "VECM one-step forecast · cross-instrument series", "Bounded CPU VECM with one lag difference, one cointegrating relation and a constant inside that relation, on the balanced admitted panel after training-only standardization: 2–8 series, 40–256 rows, 16 fits. The rank is fixed, not tested. The first forecast, before a difference exists, is the no-change value. This is not a price-level cointegration claim unless the admitted series are levels. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["spectral", "Spectral clustering · saved dataset", "Bounded CPU spectral clustering on admitted features: fixed RBF affinity, three clusters, discretized normalized-Laplacian labels, 20–256 training rows, 16 fits. Saved centers are the training-cluster means. A new row receives the nearest saved center and does not rebuild the graph. Cluster labels are not market regimes. Labels are never read. Outputs are descriptive diagnostics, not return forecasts; uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["arima", "AR(2) ARIMA forecast · return history", "Bounded CPU ARIMA(2,0,0) with mean by exact Gaussian maximum likelihood on each instrument's admitted return history: 30–256 training rows, 16 fits. Differencing, MA and seasonal terms are unavailable. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["ets", "Exponential smoothing ETS(A,N,N) · return history", "Bounded CPU additive-error simple exponential smoothing (no trend, no seasonality) fitted by maximum likelihood on each instrument's admitted return history: 30–256 training rows, 16 fits. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["var", "VAR(1) forecast · cross-instrument returns", "Bounded CPU VAR(1) with intercept by least squares on the balanced cross-instrument return panel: 2–8 instruments on identical decision times, 30–256 training dates, 16 fits. One cointegrating relation is the separate VECM family. Higher lags are unavailable. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["dynamic_factor", "Dynamic factor forecast · cross-instrument returns", "Bounded CPU one-factor AR(1) dynamic factor model by state-space maximum likelihood on the balanced cross-instrument return panel: 2–8 instruments, 30–256 training dates, 200 optimizer iterations, 16 fits. Forecasts use filtered (never smoothed) factor states; optimizer non-convergence is reported. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["tcn", "Temporal convolution network · return history", "Bounded CPU temporal convolution network on each instrument's admitted return history: three causal dilated layers (kernel 2, dilations 1/2/4, 4 channels, 8-row receptive field), 200 full-batch Adam steps, seeded, one thread, 40–256 training rows, 16 fits. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["nbeats", "N-BEATS generic blocks · return history", "Bounded CPU N-BEATS with two generic doubly-residual blocks (8-row lookback, two 8-unit ReLU layers each, one-step forecast): 200 full-batch Adam steps, seeded, one thread, 40–256 training rows, 16 fits. Trend/seasonality basis stacks are unavailable. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["attention", "Single-head attention · return history", "Bounded CPU single-head self-attention over the last eight returns (4-dimensional embeddings, learned positions, newest observation as query): 200 full-batch Adam steps, seeded, one thread, 40–256 training rows, 16 fits. This is one attention layer, not a pretrained or multi-layer transformer. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["esn", "Echo state network · return history", "Bounded CPU echo state network on each instrument's admitted return history: fixed seeded 32-unit tanh reservoir at spectral radius 0.9, 10-row washout, ridge readout (0.01) solved in closed form, 40–256 training rows, 16 fits. Only the readout is trained. Row t forecasts observation t+1 from observations up to t only; requires a one-observation horizon and an unchanged training history at replay. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.", 40],
    ["gaussian_copula", "Gaussian copula dependence · cross-instrument returns", "Bounded CPU Gaussian copula on the balanced cross-instrument return panel: training empirical margins, normal-score correlation, 2–8 instruments, 30–256 training dates, 16 fits. Reports holdout copula log-density against independence. A Gaussian copula has zero tail dependence; Student-t and vine copulas are unavailable. Requires a one-observation horizon and an unchanged training history at replay. Allocation, promotion and trading remain unapproved.", 40],
    ["evt_pot", "Extreme-value tail (POT) · return history", "Bounded CPU peaks-over-threshold on each instrument's admitted return history: generalized Pareto maximum likelihood (shape bounded to [-0.5, 0.95]) on losses above the training 90% threshold, at least 100 training rows and 10 exceedances, 16 fits. Emits an unconditional 1% return quantile and expected shortfall; holdout violations and quantile loss are compared with the training empirical quantile. Not a calibrated risk limit. Requires a one-observation horizon and an unchanged training history at replay. Allocation, promotion and trading remain unapproved.", 100],
    ["bocpd", "Bayesian online change point · return history", "Bounded CPU Bayesian online change-point detection (Adams–MacKay) on each instrument's admitted return history: Normal-Inverse-Gamma prior on training-standardized returns, constant hazard 1/50, run length truncated at 256, 20–256 training rows, 16 fits. Emits the filtered next-return mean, the posterior probability of a change within five observations and the expected run length; posterior probabilities are not calibrated. Requires a one-observation horizon and an unchanged training history at replay. Allocation, promotion and trading remain unapproved.", 40],
  ];
  // END GENERATED BOUNDED FAMILIES
  // BEGIN GENERATED QUANT ANALYTICS
  const quantAnalytics = [
    ["ledoit-wolf", "Covariance shrinkage (Ledoit-Wolf)", "Shrink a sample covariance toward a scaled identity. 2-2,000 rows of 2-64 assets. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [[0.012, 0.008, -0.004, 0.001], [-0.02, -0.031, 0.006, 0.002], [0.007, 0.011, 0.002, -0.001], [0.015, 0.02, -0.003, 0.0], [-0.009, -0.012, 0.008, 0.003], [0.003, 0.001, 0.001, 0.002], [-0.026, -0.04, 0.011, 0.001], [0.018, 0.022, -0.006, -0.002], [0.004, 0.009, 0.0, 0.001], [-0.011, -0.006, 0.004, 0.002], [0.021, 0.027, -0.008, 0.0], [-0.005, -0.013, 0.003, 0.001], [0.009, 0.004, 0.002, -0.001], [-0.016, -0.022, 0.007, 0.003], [0.011, 0.017, -0.002, 0.0], [0.002, -0.003, 0.001, 0.001], [-0.03, -0.045, 0.012, 0.002], [0.014, 0.019, -0.005, -0.001], [0.006, 0.01, -0.001, 0.001], [-0.008, -0.004, 0.005, 0.002]]}],
    ["hierarchical-risk-parity", "Hierarchical risk parity", "Cluster assets by correlation and split risk down the tree without inverting the covariance. 2-64 assets, positive definite covariance. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]]}],
    ["minimum-cvar", "Minimum-CVaR allocation", "Long-only fully invested weights minimizing expected tail loss over your return scenarios. In-sample scenarios only; no out-of-sample claim. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"scenarios": [[0.012, 0.008, -0.004, 0.001], [-0.02, -0.031, 0.006, 0.002], [0.007, 0.011, 0.002, -0.001], [0.015, 0.02, -0.003, 0.0], [-0.009, -0.012, 0.008, 0.003], [0.003, 0.001, 0.001, 0.002], [-0.026, -0.04, 0.011, 0.001], [0.018, 0.022, -0.006, -0.002], [0.004, 0.009, 0.0, 0.001], [-0.011, -0.006, 0.004, 0.002], [0.021, 0.027, -0.008, 0.0], [-0.005, -0.013, 0.003, 0.001], [0.009, 0.004, 0.002, -0.001], [-0.016, -0.022, 0.007, 0.003], [0.011, 0.017, -0.002, 0.0], [0.002, -0.003, 0.001, 0.001], [-0.03, -0.045, 0.012, 0.002], [0.014, 0.019, -0.005, -0.001], [0.006, 0.01, -0.001, 0.001], [-0.008, -0.004, 0.005, 0.002]], "confidence": 0.9, "max_weight": 0.6}],
    ["efficient-frontier", "Efficient frontier (long-only)", "Minimum-variance portfolios across attainable returns under a weight cap. Expected returns are your assumptions, not forecast evidence. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"expected_returns": [0.08, 0.1, 0.05, 0.03], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "points": 6, "max_weight": 0.7}],
    ["factor-neutral", "Factor-neutral allocation", "Long-only minimum variance under exact caller-supplied factor targets. Infeasible targets are refused, not relaxed or replaced with a guessed target. The example is authored synthetic input, not market data. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"covariance": [[0.01, 0.0, 0.0], [0.0, 0.04, 0.0], [0.0, 0.0, 0.09]], "factor_exposures": [[1.0], [-1.0], [0.0]]}],
    ["parametric-var", "Parametric VaR and components", "Normal value at risk and expected shortfall with per-asset components that sum to the total. Losses are positive. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"weights": [400000, 300000, 200000, 100000], "covariance": [[0.00015873015873015873, 7.142857142857142e-05, 2.380952380952381e-05, 7.936507936507936e-06], [7.142857142857142e-05, 0.000248015873015873, 3.968253968253968e-05, 1.5873015873015872e-05], [2.380952380952381e-05, 3.968253968253968e-05, 8.928571428571429e-05, 1.1904761904761905e-05], [7.936507936507936e-06, 1.5873015873015872e-05, 1.1904761904761905e-05, 3.968253968253968e-05]], "confidence": 0.99, "horizon": 10}],
    ["cornish-fisher-var", "Cornish-Fisher VaR", "Adjust the normal quantile for skewness and kurtosis of one return series (30-5,000 values). The result states whether the expansion is still a valid quantile function. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [0.012, -0.02, 0.007, 0.015, -0.009, 0.003, -0.026, 0.018, 0.004, -0.011, 0.021, -0.005, 0.009, -0.016, 0.011, 0.002, -0.03, 0.014, 0.006, -0.008, 0.005, -0.013, 0.008, -0.021, 0.01, 0.003, -0.007, 0.016, -0.002, 0.004, -0.035, 0.012], "confidence": 0.95}],
    ["historical-var-components", "Scenario VaR and tail contributions", "Scenario value at risk and expected shortfall with each asset's exact share of the tail loss. 20-5,000 scenarios. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"asset_returns": [[0.012, 0.008, -0.004, 0.001], [-0.02, -0.031, 0.006, 0.002], [0.007, 0.011, 0.002, -0.001], [0.015, 0.02, -0.003, 0.0], [-0.009, -0.012, 0.008, 0.003], [0.003, 0.001, 0.001, 0.002], [-0.026, -0.04, 0.011, 0.001], [0.018, 0.022, -0.006, -0.002], [0.004, 0.009, 0.0, 0.001], [-0.011, -0.006, 0.004, 0.002], [0.021, 0.027, -0.008, 0.0], [-0.005, -0.013, 0.003, 0.001], [0.009, 0.004, 0.002, -0.001], [-0.016, -0.022, 0.007, 0.003], [0.011, 0.017, -0.002, 0.0], [0.002, -0.003, 0.001, 0.001], [-0.03, -0.045, 0.012, 0.002], [0.014, 0.019, -0.005, -0.001], [0.006, 0.01, -0.001, 0.001], [-0.008, -0.004, 0.005, 0.002]], "weights": [0.4, 0.3, 0.2, 0.1], "confidence": 0.9}],
    ["monte-carlo-var", "Monte Carlo VaR", "Seeded Gaussian or covariance-matched Student-t simulation. Sampling error is not estimated; rerun with other seeds. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"weights": [0.4, 0.3, 0.2, 0.1], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "confidence": 0.99, "paths": 20000, "seed": 7, "degrees_of_freedom": 5}],
    ["var-backtest", "VaR exception backtest", "Kupiec coverage, Christoffersen independence and a Basel-style zone for forecasts made before each return. Asymptotic tests with low power in short samples. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [0.012, -0.02, 0.007, 0.015, -0.009, 0.003, -0.026, 0.018, 0.004, -0.011, 0.021, -0.005, 0.009, -0.016, 0.011, 0.002, -0.03, 0.014, 0.006, -0.008, 0.005, -0.013, 0.008, -0.021, 0.01, 0.003, -0.007, 0.016, -0.002, 0.004, -0.035, 0.012], "var_forecasts": [0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.025], "confidence": 0.95}],
    ["almgren-chriss", "Optimal execution schedule (Almgren-Chriss)", "Mean-variance optimal liquidation under linear impact and an arithmetic price. Impact and volatility are your assumptions; fills are assumed certain. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"shares": 1000000, "horizon": 5, "intervals": 5, "volatility": 0.95, "temporary_impact": 2.5e-06, "permanent_impact": 2.5e-07, "fixed_cost": 0.0625, "risk_aversion": 2e-06, "frontier": [0, 1e-06, 1e-05]}],
    ["participation-schedule", "Volume participation schedule", "Whole-share slices proportional to your volume forecast, capped at a participation rate. Shares the cap cannot place are reported unfilled. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"shares": 50000, "volumes": [120000, 80000, 60000, 70000, 150000], "max_participation": 0.1}],
    ["shortfall-simulation", "Implementation shortfall simulation", "Seeded simulation of any schedule under the Almgren-Chriss price model, beside its analytic moments. Simulated, not observed execution. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"trades": [300000, 250000, 200000, 150000, 100000], "interval": 1, "volatility": 0.95, "temporary_impact": 2.5e-06, "permanent_impact": 2.5e-07, "fixed_cost": 0.0625, "paths": 10000, "seed": 7}],
    ["american-option", "American option (binomial tree)", "American and European values on one Cox-Ross-Rubinstein tree with the exercise boundary. Continuous dividend yield only. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"spot": 100, "strike": 105, "rate": 0.05, "div": 0.02, "vol": 0.25, "ttm": 0.75, "call": false, "steps": 400}],
    ["option-greeks-advanced", "Second-order option Greeks", "Closed-form vanna, volga, charm, speed and zomma in raw units (per 1.00 volatility, per year). Research estimate on the inputs you supply; no order, allocation or trading approval.", {"spot": 100, "strike": 110, "rate": 0.03, "div": 0.01, "vol": 0.22, "ttm": 0.5, "call": true}],
    ["svi-smile", "SVI smile fit and arbitrage checks", "Fit one expiry's total implied variance with raw SVI, then check the butterfly condition, wing slopes and implied density. A local fit; not an arbitrage-constrained calibration. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"log_moneyness": [-0.4, -0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.4], "total_variance": [0.0854, 0.0721, 0.0592, 0.0472, 0.0378, 0.0338, 0.0352, 0.0392, 0.0441]}],
    ["dupire-local-vol", "Dupire local volatility", "Derive local volatility on a supplied total-variance grid using second-order nonuniform differences. Calendar-decreasing or butterfly-negative interiors are refused; no interpolation. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"expiries": [0.25, 0.5, 1.0], "log_moneyness": [-0.4, -0.2, 0.0, 0.2, 0.4], "total_variance": [[0.01, 0.01, 0.01, 0.01, 0.01], [0.02, 0.02, 0.02, 0.02, 0.02], [0.04, 0.04, 0.04, 0.04, 0.04]]}],
    ["sabr-smile", "SABR smile calibration", "Fit Hagan lognormal SABR alpha/rho/nu to one caller-supplied volatility slice with beta fixed. Deterministic bounded local least squares; no market quotes or allocation approval. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"forward": 100.0, "strikes": [75.0, 85.0, 90.0, 95.0, 100.0, 105.0, 110.0, 120.0, 130.0], "implied_volatilities": [0.08285466391622676, 0.06210181870307818, 0.052183554059475605, 0.042808216276399635, 0.03537961901289974, 0.033741892061686395, 0.037439733297025844, 0.047935864430108506, 0.057930054941382085], "ttm": 0.75, "beta": 0.6}],
    ["variance-swap", "Variance swap replication", "Fair variance from an out-of-the-money option strip. Edge-strike shares show how much the truncated wings matter. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"strikes": [60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160], "put_prices": [0.0057, 0.094, 0.644, 2.4509, 6.2715, 12.2609, 19.9803, 28.7972, 38.1977, 47.8689, 57.6531], "call_prices": [40.8989, 31.1362, 21.8351, 13.7908, 7.7603, 3.8986, 1.7669, 0.7326, 0.282, 0.1021, 0.0352], "forward": 101.5113, "rate": 0.03, "ttm": 0.5}],
    ["backtest-overfitting", "Probability of backtest overfitting", "How often the best in-sample trial lands in the bottom half out of sample, across all balanced splits. Measures selection risk among the trials you supply, not profitability. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"performance": [[0.012, 0.008, -0.004, 0.001], [-0.02, -0.031, 0.006, 0.002], [0.007, 0.011, 0.002, -0.001], [0.015, 0.02, -0.003, 0.0], [-0.009, -0.012, 0.008, 0.003], [0.003, 0.001, 0.001, 0.002], [-0.026, -0.04, 0.011, 0.001], [0.018, 0.022, -0.006, -0.002], [0.004, 0.009, 0.0, 0.001], [-0.011, -0.006, 0.004, 0.002], [0.021, 0.027, -0.008, 0.0], [-0.005, -0.013, 0.003, 0.001], [0.009, 0.004, 0.002, -0.001], [-0.016, -0.022, 0.007, 0.003], [0.011, 0.017, -0.002, 0.0], [0.002, -0.003, 0.001, 0.001], [-0.03, -0.045, 0.012, 0.002], [0.014, 0.019, -0.005, -0.001], [0.006, 0.01, -0.001, 0.001], [-0.008, -0.004, 0.005, 0.002]], "partitions": 4}],
    ["track-record-length", "Minimum track record length", "Observations needed before a per-period Sharpe ratio exceeds a benchmark at a confidence. Assumes one unselected trial and stationary returns. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"sharpe": 0.1, "benchmark": 0, "skew": -0.5, "kurtosis": 5, "confidence": 0.95}],
    ["fama-macbeth", "Fama-MacBeth regression", "Period-by-period regression of returns on exposures with Newey-West standard errors on the average slopes. Balanced panel; exposures must predate each return. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [[0.012, 0.008, -0.004, 0.001], [-0.02, -0.031, 0.006, 0.002], [0.007, 0.011, 0.002, -0.001], [0.015, 0.02, -0.003, 0.0], [-0.009, -0.012, 0.008, 0.003], [0.003, 0.001, 0.001, 0.002], [-0.026, -0.04, 0.011, 0.001], [0.018, 0.022, -0.006, -0.002]], "exposures": [[[-0.4], [0.0], [0.4], [-0.2]], [[0.19999999999999996], [-0.4], [0.0], [0.4]], [[-0.2], [0.19999999999999996], [-0.4], [0.0]], [[0.4], [-0.2], [0.19999999999999996], [-0.4]], [[0.0], [0.4], [-0.2], [0.19999999999999996]], [[-0.4], [0.0], [0.4], [-0.2]], [[0.19999999999999996], [-0.4], [0.0], [0.4]], [[-0.2], [0.19999999999999996], [-0.4], [0.0]]], "lags": 1}],
    ["trade-bars", "Bars from trade prints", "Build time, tick, volume or dollar bars from ordered prints. Prints are never split or reordered; the last bar is marked incomplete. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"trades": [{"timestamp_ns": 1000000000, "price": 100.0, "size": 200}, {"timestamp_ns": 2000000000, "price": 100.02, "size": 100}, {"timestamp_ns": 4000000000, "price": 99.98, "size": 300}, {"timestamp_ns": 61000000000, "price": 100.05, "size": 150}, {"timestamp_ns": 63000000000, "price": 100.1, "size": 250}, {"timestamp_ns": 118000000000, "price": 100.08, "size": 100}, {"timestamp_ns": 125000000000, "price": 100.2, "size": 400}, {"timestamp_ns": 190000000000, "price": 100.15, "size": 200}], "kind": "TIME", "threshold": 60000000000}],
    ["bar-quality", "Bar data quality report", "Flag impossible prices, inconsistent highs and lows, duplicate or out-of-order timestamps, gaps, stale closes and return outliers. Calendar-unaware; nothing is repaired. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"bars": [{"timestamp_ns": 86400000000000, "open": 100, "high": 101, "low": 99.5, "close": 100.5, "volume": 1000}, {"timestamp_ns": 172800000000000, "open": 100.5, "high": 102, "low": 100, "close": 101.5, "volume": 1200}, {"timestamp_ns": 259200000000000, "open": 101.5, "high": 101.8, "low": 100.9, "close": 101, "volume": 900}, {"timestamp_ns": 345600000000000, "open": 101, "high": 103, "low": 100.8, "close": 102.6, "volume": 1500}, {"timestamp_ns": 432000000000000, "open": 102.6, "high": 102.9, "low": 99, "close": 99.4, "volume": 0}, {"timestamp_ns": 691200000000000, "open": 99.4, "high": 100.2, "low": 104, "close": 100, "volume": 1100}]}],
    ["heston-option", "Heston option", "European value under Heston (1993) dynamics by one Fourier integral, plus the Black-Scholes volatility that matches it. Parameters are yours; nothing is calibrated to a quote. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"spot": 100, "strike": 100, "rate": 0.03, "div": 0.01, "ttm": 0.5, "call": true, "initial_variance": 0.04, "mean_reversion": 2, "long_run_variance": 0.04, "vol_of_variance": 0.3, "correlation": -0.5}],
    ["heston-calibration", "Heston parameter calibration", "Bounded five-parameter Heston price fit to one caller-supplied underlying strip spanning at least five strikes and three maturities. Pricing-work diagnostics include finite-difference Jacobian work. Example prices are synthetic model outputs, not market observations. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"include_work_diagnostics": true, "spot": 100, "rate": 0.02, "div": 0.01, "quotes": [{"strike": 80, "ttm": 0.25, "call": true, "price": 20.337075036806695}, {"strike": 90, "ttm": 0.25, "call": true, "price": 11.213590385630718}, {"strike": 100, "ttm": 0.25, "call": true, "price": 4.138000569448723}, {"strike": 110, "ttm": 0.25, "call": true, "price": 0.7574228081659198}, {"strike": 80, "ttm": 0.75, "call": true, "price": 21.84514592162691}, {"strike": 90, "ttm": 0.75, "call": true, "price": 13.863001986296998}, {"strike": 100, "ttm": 0.75, "call": true, "price": 7.503582386837117}, {"strike": 110, "ttm": 0.75, "call": true, "price": 3.3091059551594784}, {"strike": 120, "ttm": 0.75, "call": true, "price": 1.197010595120325}, {"strike": 90, "ttm": 1.5, "call": true, "price": 16.918171781913887}, {"strike": 100, "ttm": 1.5, "call": true, "price": 11.083848808409895}, {"strike": 110, "ttm": 1.5, "call": true, "price": 6.707560949638622}, {"strike": 120, "ttm": 1.5, "call": true, "price": 3.7529654156883474}]}],
    ["barrier-option", "Barrier option", "Single-barrier European value under constant volatility, continuously monitored, or shifted for equally spaced discrete monitoring. No rebate and no smile. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"spot": 100, "strike": 100, "barrier_level": 80, "rate": 0.03, "div": 0.01, "vol": 0.2, "ttm": 0.5, "call": true, "direction": "DOWN", "knock": "OUT", "monitoring_dates": 50}],
    ["option-strategy", "Option strategy at expiry", "Exact expiry profit of calls, puts and the underlying held to one date, including breakevens and whether profit or loss is bounded. No early exercise, financing or fees. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"legs": [{"kind": "CALL", "strike": 100, "quantity": 1, "premium": 5}, {"kind": "CALL", "strike": 110, "quantity": -1, "premium": 2}], "multiplier": 100}],
    ["conditional-stress", "Conditional stress propagation", "Apply stated return shocks and let the other assets follow their conditional normal mean through the covariance you supply. Stress correlations are not modelled. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"weights": [0.4, 0.3, 0.2, 0.1], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "shocked_assets": [0], "shocks": [-0.2]}],
    ["liquidity-var", "Liquidation-horizon value at risk", "Normal value at risk while a position is sold in equal pieces at a participation cap, plus an exogenous half-spread cost. No price impact and no volume uncertainty. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"position_value": 5000000, "volatility": 0.02, "average_daily_value": 2000000, "max_participation": 0.2, "spread": 0.001, "spread_volatility": 0.0004, "spread_multiplier": 3, "confidence": 0.99}],
    ["cost-aware-rebalance", "Cost-aware rebalance", "Long-only mean-variance rebalance from current weights with proportional trading costs and an optional one-way turnover cap. Expected returns and costs are your assumptions. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"current_weights": [0.4, 0.3, 0.2, 0.1], "expected_returns": [0.08, 0.1, 0.05, 0.03], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "risk_aversion": 3, "cost": 0.002, "max_weight": 0.6}],
    ["maximum-diversification", "Maximum diversification", "Long-only weights that maximize weighted-average volatility over portfolio volatility. The covariance is your input; there is no return forecast. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "max_weight": 0.5}],
    ["tracking-portfolio", "Minimum tracking error", "Long-only portfolio closest to a benchmark in tracking variance, with exclusions, a weight cap and an optional active-return floor. Ex ante only. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"benchmark_weights": [0.4, 0.3, 0.2, 0.1], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "excluded": [3], "max_weight": 0.5}],
    ["stationary-bootstrap", "Stationary bootstrap", "Percentile interval for the mean and Sharpe ratio by the Politis-Romano stationary bootstrap: geometric blocks wrapped around the series you supply. A resampling, not evidence that a strategy worked. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"series": [0.012, -0.02, 0.007, 0.015, -0.009, 0.003, -0.026, 0.018, 0.004, -0.011, 0.021, -0.005, 0.009, -0.016, 0.011, 0.002, -0.03, 0.014, 0.006, -0.008, 0.005, -0.013, 0.008, -0.021, 0.01, 0.003, -0.007, 0.016, -0.002, 0.004, -0.035, 0.012], "mean_block": 5, "replications": 1000, "seed": 7, "confidence": 0.95}],
    ["roll-spread", "Roll spread", "Implied spread from the autocovariance of price changes (Roll 1984). A nonnegative autocovariance is reported as not identified. Prices are yours; no quote is read. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"prices": [100.1174, 99.8087, 99.8919, 99.9248, 100.1427, 100.1425, 99.8113, 100.1187, 100.0383, 99.7504, 99.7622, 99.841, 99.8568, 100.1823, 100.1077, 100.2203, 100.1245, 100.1796, 100.1631, 100.1191, 99.7863, 99.7527, 100.0717, 100.0662]}],
    ["corwin-schultz", "Corwin-Schultz spread", "High-low spread for every pair of consecutive bars (Corwin and Schultz 2012). Overlapping windows are not independent samples, and a negative window is a noisy estimate, not a negative spread. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"high": [100.4624, 100.5642, 100.5275, 100.405, 100.6083, 100.6549, 100.2758, 100.4447, 100.3054, 100.2029, 100.245, 100.7685, 100.7373, 100.4617, 100.6014, 100.2955, 100.7236, 100.5519, 100.7053, 100.3347, 100.362, 100.3115, 100.7052, 100.3739], "low": [99.4676, 99.1851, 99.2999, 99.6378, 99.6083, 99.3083, 99.6968, 99.5334, 99.1625, 99.1498, 99.5721, 99.7437, 99.3342, 99.4593, 99.6152, 99.5668, 99.7317, 99.4096, 99.4971, 99.3463, 99.6834, 99.3158, 99.4995, 99.4166]}],
    ["risk-parity", "Risk parity", "Long-only fully invested risk budgets on the covariance you supply. A binding weight cap is reported as an approximation when the budgets cannot be met. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"covariance": [[0.04, 0], [0, 0.16]]}],
    ["black-litterman", "Black-Litterman posterior", "Gaussian Black-Litterman posterior from your covariance, long-only market weights and views. Excess returns must share one horizon. No portfolio is optimized from the posterior. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"covariance": [[0.04, 0.01], [0.01, 0.09]], "market_weights": [0.6, 0.4], "views": [[1, -1]], "view_returns": [-0.034999999999999976], "risk_aversion": 2.5, "tau": 0.05}],
    ["fractional-kelly", "Capped fractional Kelly", "Quarter-Kelly by default: fraction times the inverse covariance times your excess returns, then clipped by name and gross caps. Capping changes the unconstrained result. Not an order. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"expected_excess": [0.08, -0.04], "covariance": [[0.04, 0], [0, 0.04]], "fraction": 0.25, "max_name": 1}],
    ["drawdown", "Compounded drawdown", "Drawdown of compounded wealth from arithmetic returns, starting from wealth one. A return below -100 percent is refused. This is path accounting, not a forecast. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [0.1, -0.2, 0.05]}],
    ["multi-period-allocation", "Multi-period allocation", "Plan up to 24 periods of weights while expected returns decay, risk is penalized and every trade pays a linear cost. Horizon times assets is at most 192. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"expected_returns": [0.012, 0.009, 0.004, -0.002], "covariance": [[0.0033333333333333335, 0.0014999999999999998, 0.0005, 0.00016666666666666666], [0.0014999999999999998, 0.005208333333333333, 0.0008333333333333334, 0.0003333333333333333], [0.0005, 0.0008333333333333334, 0.001875, 0.00025], [0.00016666666666666666, 0.0003333333333333333, 0.00025, 0.0008333333333333334]], "linear_costs": [0.002, 0.003, 0.001, 0.001], "horizon": 6, "half_life": 3, "risk_aversion": 4, "current_weights": [0, 0.2, 0.3, 0.1], "lower_bounds": [-0.3, -0.3, -0.3, -0.3], "upper_bounds": [0.5, 0.5, 0.5, 0.5]}],
    ["market-neutral", "Long-short market-neutral allocation", "Long and short weights with exact net and factor exposure under gross and name limits. Stock borrow availability and fees are not modelled. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"expected_returns": [0.06, -0.02, 0.03, -0.04], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "factor_exposures": [[1.1], [1.3], [0.8], [0.6]], "linear_costs": [0.001, 0.001, 0.001, 0.001], "max_gross": 1.5, "max_name": 0.5, "risk_aversion": 5}],
    ["robust-allocation", "Robust allocation under estimation error", "Long-only weights with the best risk-adjusted return at the worst mean inside the confidence region implied by the number of observations. Covariance error is not covered. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"expected_returns": [0.08, 0.1, 0.05, 0.03], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "observations": 60, "confidence": 0.9, "risk_aversion": 3, "max_weight": 0.7}],
    ["hedge-overlay", "Minimum-variance hedge overlay", "Units of each hedge that minimize residual variance, within unit limits and optionally net of cost. Exposures are linear; gamma and basis risk are outside the model. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"exposures": [400000, 250000, -100000, 50000], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "hedge_exposures": [[25000, 25000, 0, 0], [0, 0, 10000, 10000]], "max_units": [20, 10]}],
    ["strategy-capital", "Strategy capital with capacity decay", "Split capital across strategies whose return falls linearly to zero at a stated capacity. Capital may stay idle. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"expected_returns": [0.12, 0.09, 0.06, -0.01], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "capital": 100000000, "breakeven_capital": [60000000, 200000000, 500000000, 100000000], "risk_aversion": 2}],
    ["pareto-tail", "Extreme-value tail risk", "Fit a generalized Pareto tail to losses above a threshold (100-5,000 returns). Volatility clustering is not modelled, and the result says when it extrapolates past the sample. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [-0.074659, -0.011344, -0.005256, -0.001334, 0.002215, 0.006412, 0.013842, -0.026449, -0.009626, -0.004319, -0.000569, 0.003025, 0.007565, 0.016981, -0.019155, -0.0082, -0.003444, 0.00019, 0.003875, 0.008883, 0.02208, -0.015261, -0.006971, -0.002616, 0.00095, 0.004778, 0.01044, 0.034566, -0.012635, -0.005882, -0.00182, 0.001722, 0.005754, 0.01236, -0.038131, -0.010657, -0.004896, -0.001046, 0.002515, 0.006828, 0.014882, -0.022993, -0.009063, -0.003985, -0.000284, 0.003339, 0.008037, 0.018557, -0.017474, -0.007719, -0.003129, 0.000474, 0.004206, 0.009434, 0.02515, -0.014174, -0.006549, -0.002314, 0.001238, 0.005135, 0.011108, 0.051903, -0.011836, -0.005502, -0.001528, 0.002017, 0.006144, 0.013216, -0.029725, -0.010023, -0.004546, -0.00076, 0.002819, 0.007263, 0.016076, -0.020495, -0.008535, -0.003658, 0.0, 0.003658, 0.008535, 0.020495, -0.016076, -0.007263, -0.002819, 0.00076, 0.004546, 0.010023, 0.029725, -0.013216, -0.006144, -0.002017, 0.001528, 0.005502, 0.011836, -0.051903, -0.011108, -0.005135, -0.001238, 0.002314, 0.006549, 0.014174, -0.02515, -0.009434, -0.004206, -0.000474, 0.003129, 0.007719, 0.017474, -0.018557, -0.008037, -0.003339, 0.000284, 0.003985, 0.009063, 0.022993, -0.014882, -0.006828, -0.002515, 0.001046, 0.004896, 0.010657, 0.038131, -0.01236, -0.005754, -0.001722, 0.00182, 0.005882, 0.012635, -0.034566, -0.01044, -0.004778, -0.00095, 0.002616, 0.006971, 0.015261, -0.02208, -0.008883, -0.003875, -0.00019, 0.003444, 0.0082, 0.019155, -0.016981, -0.007565, -0.003025, 0.000569, 0.004319, 0.009626, 0.026449, -0.013842, -0.006412, -0.002215, 0.001334, 0.005256, 0.011344, 0.074659, -0.011586, -0.005378, -0.001431, 0.002115, 0.006277, 0.013523, -0.027952, -0.009822, -0.004432, -0.000664, 0.002922, 0.007413, 0.016516, -0.019799, -0.008365, -0.003551, 9.5e-05, 0.003766, 0.008707, 0.021252, -0.015658, -0.007116, -0.002717, 0.000855, 0.004662, 0.010229, 0.031871, -0.012921, -0.006012, -0.001918, 0.001625, 0.005627, 0.012094, -0.043259, -0.010879, -0.005015, -0.001142, 0.002414, 0.006688, 0.014521, -0.024008, -0.009246, -0.004095, -0.000379, 0.003233, 0.007877, 0.017998, -0.017998, -0.007877, -0.003233, 0.000379, 0.004095, 0.009246, 0.024008, -0.014521, -0.006688, -0.002414, 0.001142, 0.005015, 0.010879, 0.043259, -0.012094, -0.005627, -0.001625, 0.001918, 0.006012, 0.012921, -0.031871, -0.010229, -0.004662, -0.000855, 0.002717, 0.007116, 0.015658, -0.021252, -0.008707, -0.003766, -9.5e-05, 0.003551, 0.008365, 0.019799, -0.016516, -0.007413, -0.002922, 0.000664, 0.004432, 0.009822, 0.027952, -0.013523, -0.006277, -0.002115, 0.001431, 0.005378, 0.011586], "threshold_quantile": 0.9, "confidence": 0.99}],
    ["reverse-stress", "Reverse stress test", "The most plausible joint asset move that causes a stated loss, with optional second-order exposure. Correlations may break in a real stress. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"weights": [0.5, 0.4, 0.3, -0.2], "covariance": [[0.04, 0.018, 0.006, 0.002], [0.018, 0.0625, 0.01, 0.004], [0.006, 0.01, 0.0225, 0.003], [0.002, 0.004, 0.003, 0.01]], "target_loss": 0.25}],
    ["counterparty-exposure", "Counterparty exposure and CVA", "Netted exposure, potential future exposure and unilateral CVA per counterparty. Wrong-way risk and margin calls are not modelled. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"netting_sets": [{"counterparty": "DEALER-A", "trade_values": [1200000, -450000, 300000], "annual_volatility": 900000, "hazard_rate": 0.015, "collateral": 500000, "haircut": 0.02}, {"counterparty": "DEALER-B", "trade_values": [-200000, 350000], "annual_volatility": 400000, "hazard_rate": 0.03}], "horizon": 2, "steps": 8}],
    ["scenario-margin", "Scenario portfolio margin", "Worst repriced loss over sixteen price and volatility scenarios per underlying. This is not an exchange or broker margin. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"positions": [{"underlying": "SYN101", "kind": "UNDERLYING", "quantity": 500, "spot": 100}, {"underlying": "SYN101", "kind": "PUT", "quantity": 5, "spot": 100, "strike": 95, "volatility": 0.28, "ttm": 0.25}, {"underlying": "SYN102", "kind": "CALL", "quantity": -3, "spot": 50, "strike": 55, "volatility": 0.35, "ttm": 0.1}]}],
    ["margin-call", "Margin call and liquidation", "Lending value after a shock, the cheapest sales that cure a deficit and the fewest days they could take. Selling has no further price impact here. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"assets": [{"name": "SYN101", "value": 6000000, "haircut": 0.25, "daily_sale_value": 900000, "sale_cost": 0.002}, {"name": "SYN102", "value": 3000000, "haircut": 0.5, "daily_sale_value": 200000, "sale_cost": 0.01}], "loan": 5500000, "cash": 100000, "shocks": {"SYN101": -0.1, "SYN102": -0.25}}],
    ["queue-fill", "Queue fill probability", "Chance that a resting order fills before the opposite best queue empties, from its queue position and stated order rates. With a half spread it also compares resting with trading now. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"queue_ahead": 20, "opposite_queue": 15, "market_order_rate": 1.2, "cancel_rate_per_order": 0.05, "limit_order_rate": 1.5, "mean_patience": 60, "half_spread": 0.005, "fee_to_take": 0.003, "rebate_to_make": 0.002, "adverse_selection": 0.004}],
    ["spread-components", "Adverse selection in the spread", "Split the traded spread into a lasting information part and a temporary part from 50-20,000 signed trades. Supplied trade signs are not verified. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"prices": [50.008, 49.996, 50.011, 49.994, 50.009, 50.012, 50.0, 50.015, 49.998, 50.013, 50.016, 50.024, 50.007, 50.022, 50.005, 50.02, 50.028, 50.011, 50.026, 50.009, 50.024, 50.032, 50.035, 50.018, 50.033, 50.016, 50.036, 50.039, 50.022, 50.037, 50.02, 50.04, 50.043, 50.046, 50.029, 50.044, 50.032, 50.047, 50.05, 50.033, 50.048, 50.036, 50.051, 50.054, 50.057, 50.04, 50.06, 50.043, 50.058, 50.061, 50.044, 50.064, 50.047, 50.062, 50.065, 50.068, 50.056, 50.071, 50.054, 50.069, 50.072, 50.06, 50.075, 50.058, 50.073, 50.076, 50.084, 50.067, 50.082, 50.065, 50.08, 50.088, 50.071, 50.086, 50.069, 50.084, 50.092, 50.095, 50.078, 50.093], "signs": [1, -1, 1, -1, 1, 1, -1, 1, -1, 1, 1, 1, -1, 1, -1, 1, 1, -1, 1, -1, 1, 1, 1, -1, 1, -1, 1, 1, -1, 1, -1, 1, 1, 1, -1, 1, -1, 1, 1, -1, 1, -1, 1, 1, 1, -1, 1, -1, 1, 1, -1, 1, -1, 1, 1, 1, -1, 1, -1, 1, 1, -1, 1, -1, 1, 1, 1, -1, 1, -1, 1, 1, -1, 1, -1, 1, 1, 1, -1, 1], "sizes": [100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600]}],
    ["hidden-liquidity", "Hidden liquidity estimate", "Volume executed beyond the displayed size at an unchanged price. Hidden size and fast replenishment cannot be told apart. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"displayed": [300, 500, 200, 400, 800, 100, 600, 300, 250, 700, 400, 350], "executed": [300, 900, 150, 400, 800, 400, 600, 200, 250, 1100, 400, 300]}],
    ["impact-curve", "Market impact curve", "Fit order cost as a power of its share of volume and test the square-root and linear laws. Orders that were cancelled after moving the price are missing from completed-order data. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"participation": [0.002, 0.036000000000000004, 0.07, 0.024, 0.058, 0.012, 0.046, 0.08, 0.034, 0.068, 0.022, 0.056, 0.01, 0.044, 0.078, 0.032, 0.066, 0.02, 0.054, 0.008, 0.042, 0.076, 0.03, 0.064, 0.018000000000000002, 0.052000000000000005, 0.006, 0.04, 0.074, 0.028, 0.062, 0.016, 0.05, 0.004, 0.038, 0.07200000000000001, 0.026000000000000002, 0.06, 0.014, 0.048], "impact": [0.000413, 0.002892, 0.00542, 0.001967, 0.004324, 0.001106, 0.00331, 0.005833, 0.002382, 0.004719, 0.001544, 0.003688, 0.001859, 0.002745, 0.005089, 0.001898, 0.004037, 0.002721, 0.003073, 0.001454, 0.002204, 0.004362, 0.003401, 0.003374, 0.002272, 0.002478, 0.00108, 0.003984, 0.003654, 0.002897, 0.00273, 0.001852, 0.004505, 0.000734, 0.003427, 0.002964, 0.002418, 0.00498, 0.001462, 0.003896], "volatility": [0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02, 0.02]}],
    ["transient-impact", "Transient-impact execution schedule", "Cheapest trade sizes when each trade's impact fades at a stated rate. Price risk and fill uncertainty are outside the model. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"shares": 100000, "times": [0, 1, 2, 3, 4, 5, 6], "impact": 2e-06, "decay": 0.4, "permanent_impact": 1e-07}],
    ["venue-split", "Order split across venues", "Divide an order between trading now and resting on several venues over your queue-outflow scenarios. Nothing is routed. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"shares": 1000, "venues": [{"name": "SYN-A", "queue_ahead": 500, "rebate": 0.002}, {"name": "SYN-B", "queue_ahead": 200, "rebate": 0.001}, {"name": "SYN-C", "queue_ahead": 900, "rebate": 0.0025}], "queue_outflows": [[900, 300, 1500], [400, 700, 1100], [1200, 500, 800], [700, 250, 2000], [1600, 900, 1200]], "half_spread": 0.005, "take_fee": 0.003, "shortfall_penalty": 0.015}],
    ["execution-learning", "Execution policy learning", "Train Q-learning in a simulated liquidity-regime market and score it against the exact optimum. A learned policy is never eligible for promotion from simulation alone. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"units": 10, "steps": 6, "regime_impact": [0.5, 2], "transition": [[0.8, 0.2], [0.4, 0.6]], "volatility": 0.3, "risk_aversion": 1, "episodes": 8000, "seed": 7}],
    ["online-weights", "Online model weighting", "Reweight 2-32 models after each outcome using earlier losses only, with a stated regret bound. The bound covers averaged loss, not returns. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"losses": [[0.2, 0.5, 0.4], [0.3, 0.6, 0.4], [0.1, 0.4, 0.6], [0.5, 0.3, 0.4], [0.6, 0.2, 0.5], [0.5, 0.1, 0.4], [0.4, 0.2, 0.6], [0.6, 0.1, 0.3], [0.5, 0.3, 0.5], [0.4, 0.2, 0.4]], "loss_bound": 1, "switch_rate": 0.05}],
    ["adaptive-intervals", "Adaptive prediction intervals", "Prediction intervals that widen after misses and tighten after hits, using earlier errors only. Coverage holds on average over time, not for each forecast. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"predictions": [-0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01, 0.00625, 0.0025, -0.00125, -0.005, -0.00875, 0.00875, 0.005, 0.00125, -0.0025, -0.00625, -0.01, 0.0075, 0.00375, 0.0, -0.00375, -0.0075, 0.01], "outcomes": [-0.03, 0.00528, 0.01931, -0.00778, 0.00625, -0.02083, 0.01444, -0.01264, 0.00139, 0.01542, -0.01167, 0.00236, -0.00347, 0.01056, -0.01653, -0.0025, 0.01153, -0.01556, 0.01972, -0.00736, 0.00667, -0.02042, -0.00639, 0.02889, 0.00181, 0.01583, -0.01125, 0.00278, -0.02431, 0.01097, 0.025, -0.00208, 0.01194, -0.01514, -0.00111, -0.00694, 0.00708, -0.02, -0.00597, 0.00806, 0.00222, 0.01625, -0.01083, 0.00319, -0.02389, -0.00986, 0.02542, -0.00167, 0.01236, -0.01472, -0.00069, -0.02778, 0.0075, 0.02153, -0.00556, 0.00847, -0.01861, 0.01667, -0.01042, 0.00361, 0.01764, -0.00944, 0.00458, -0.00125, 0.01278, -0.01431, -0.00028, 0.01375, -0.01333, 0.02194, -0.00514, 0.00889, -0.01819, -0.00417, -0.01, 0.00403, 0.01806, -0.00903, 0.005, -0.02208, 0.01319, -0.01389, 0.00014, 0.01417, -0.01292, 0.00111, -0.00472, 0.00931, -0.01778, -0.00375, 0.01028, -0.00111, 0.03069, -0.01972, 0.01208, -0.03833, -0.00653, 0.04653, -0.00389, 0.02792, -0.0225, 0.00931, -0.04111, 0.01194, 0.04375, -0.00667, 0.02514, -0.02528, 0.02778, -0.02264, 0.00917, -0.04125, -0.00944, 0.02236, -0.00681, 0.025, -0.02542, 0.00639, -0.04403, -0.01222, 0.04083, -0.00958, 0.02222, -0.02819, 0.00361, -0.02556, 0.00625, 0.03806, -0.01236, 0.01944, -0.03097, 0.02208, -0.02833, 0.00347, 0.03528, -0.01514, 0.01667, -0.0125, 0.01931, -0.03111, 0.00069, 0.0325, 0.00333, 0.03514, -0.01528, 0.01653, -0.03389, -0.00208, -0.03125, 0.00056, 0.03236, -0.01806, 0.01375, -0.03667, 0.01639, -0.03403, -0.00222, 0.02958, -0.02083, 0.03222], "coverage": 0.9, "window": 50, "step_size": 0.03}],
    ["policy-evaluation", "Offline policy evaluation", "Estimate how another decision policy would have scored from logged decisions and their probabilities. Weak overlap is flagged. It cannot support promotion by itself. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"rewards": [0.7, 0.3, 0.2, 0.4, 0.4, 0.3, 0.5, 0.1, 0.4, 0.6, 0.2, 0.1, 0.7, 0.3, 0.2, 0.4, 0.4, 0.3, 0.5, 0.1, 0.4, 0.6, 0.2, 0.1, 0.7, 0.3, 0.2, 0.4, 0.4, 0.3, 0.5, 0.1, 0.4, 0.6, 0.2, 0.1, 0.7, 0.3, 0.2, 0.4, 0.4, 0.3, 0.5, 0.1, 0.4, 0.6, 0.2, 0.1, 0.7, 0.3, 0.2, 0.4, 0.4, 0.3, 0.5, 0.1, 0.4, 0.6, 0.2, 0.1], "logging_probabilities": [0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5], "target_probabilities": [0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2, 0.7, 0.2, 0.2]}],
    ["ssvi-surface", "Arbitrage-free volatility surface", "One surface across 2-24 expiries that cannot contain calendar or butterfly arbitrage. A close fit does not show that quotes were tradable. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"slices": [{"ttm": 0.25, "log_moneyness": [-0.3, -0.15, 0, 0.15, 0.3], "total_variance": [0.0225, 0.0151, 0.0102, 0.0089, 0.0112]}, {"ttm": 0.5, "log_moneyness": [-0.3, -0.15, 0, 0.15, 0.3], "total_variance": [0.0372, 0.027, 0.0202, 0.0175, 0.019]}, {"ttm": 1, "log_moneyness": [-0.3, -0.15, 0, 0.15, 0.3], "total_variance": [0.0635, 0.0498, 0.0405, 0.0355, 0.0352]}]}],
    ["greek-hedge", "Whole-contract Greek hedge", "Cheapest whole contracts that bring each named Greek inside its tolerance. Greeks are local, so the hedge drifts as the market moves. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"book": {"delta": -4200, "gamma": -310, "vega": -8600}, "tolerances": {"delta": 100, "gamma": 40, "vega": 500}, "instruments": [{"name": "SHARES-100", "greeks": {"delta": 100}, "cost": 1, "max_contracts": 200}, {"name": "CALL-30D", "greeks": {"delta": 52, "gamma": 6.5, "vega": 11}, "cost": 4, "max_contracts": 150}, {"name": "CALL-180D", "greeks": {"delta": 56, "gamma": 2.4, "vega": 28}, "cost": 9, "max_contracts": 400}]}],
    ["option-structure", "Option structure search", "Best whole-contract combination under your price scenarios, bought at the ask and sold at the bid. The loss limit holds at every expiry price, not only in the scenarios. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"quotes": [{"kind": "PUT", "strike": 90, "bid": 1.1, "ask": 1.2}, {"kind": "PUT", "strike": 95, "bid": 2.3, "ask": 2.45}, {"kind": "CALL", "strike": 100, "bid": 4.4, "ask": 4.6}, {"kind": "CALL", "strike": 105, "bid": 2.2, "ask": 2.35}, {"kind": "CALL", "strike": 110, "bid": 1, "ask": 1.1}], "prices": [88, 94, 98, 101, 104, 107, 111, 118], "max_loss": 1500, "max_contracts": 5, "max_legs": 4, "fee": 0.65}],
    ["volatility-premium", "Implied against forecast volatility", "Compare quoted volatility with a forecast tested on later dates. A term is called rich or cheap only when the gap exceeds the forecast's own error. Trading costs are excluded. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [-0.009429, 0.002571, -0.005143, 0.006857, -0.000857, -0.008571, 0.003429, -0.004286, 0.007714, 0.0, -0.007714, 0.004286, -0.003429, 0.008571, 0.000857, -0.006857, 0.005143, -0.002571, 0.009429, 0.001714, -0.006, 0.006, -0.001714, -0.009429, 0.002571, -0.005143, 0.006857, -0.000857, -0.008571, 0.003429, -0.004286, 0.007714, 0.0, -0.007714, 0.004286, -0.003429, 0.008571, 0.000857, -0.006857, 0.005143, -0.005143, 0.018857, 0.003429, -0.012, 0.012, -0.003429, -0.018857, 0.005143, -0.010286, 0.013714, -0.001714, -0.017143, 0.006857, -0.008571, 0.015429, 0.0, -0.015429, 0.008571, -0.006857, 0.017143, 0.001714, -0.013714, 0.010286, -0.005143, 0.018857, 0.003429, -0.012, 0.012, -0.003429, -0.018857, 0.005143, -0.010286, 0.013714, -0.001714, -0.017143, 0.006857, -0.008571, 0.015429, 0.0, -0.015429, 0.012857, -0.010286, 0.025714, 0.002571, -0.020571, 0.015429, -0.007714, 0.028286, 0.005143, -0.018, 0.018, -0.005143, -0.028286, 0.007714, -0.015429, 0.020571, -0.002571, -0.025714, 0.010286, -0.012857, 0.023143, 0.0, -0.023143, 0.012857, -0.010286, 0.025714, 0.002571, -0.020571, 0.015429, -0.007714, 0.028286, 0.005143, -0.018, 0.018, -0.005143, -0.028286, 0.007714, -0.015429, 0.020571, -0.002571, -0.008571, 0.003429, -0.004286, 0.007714, 0.0, -0.007714, 0.004286, -0.003429, 0.008571, 0.000857, -0.006857, 0.005143, -0.002571, 0.009429, 0.001714, -0.006, 0.006, -0.001714, -0.009429, 0.002571, -0.005143, 0.006857, -0.000857, -0.008571, 0.003429, -0.004286, 0.007714, 0.0, -0.007714, 0.004286, -0.003429, 0.008571, 0.000857, -0.006857, 0.005143, -0.002571, 0.009429, 0.001714, -0.006, 0.006, -0.003429, -0.018857, 0.005143, -0.010286, 0.013714, -0.001714, -0.017143, 0.006857, -0.008571, 0.015429, 0.0, -0.015429, 0.008571, -0.006857, 0.017143, 0.001714, -0.013714, 0.010286, -0.005143, 0.018857, 0.003429, -0.012, 0.012, -0.003429, -0.018857, 0.005143, -0.010286, 0.013714, -0.001714, -0.017143, 0.006857, -0.008571, 0.015429, 0.0, -0.015429, 0.008571, -0.006857, 0.017143, 0.001714, -0.013714, 0.015429, -0.007714, 0.028286, 0.005143, -0.018, 0.018, -0.005143, -0.028286, 0.007714, -0.015429, 0.020571, -0.002571, -0.025714, 0.010286, -0.012857, 0.023143, 0.0, -0.023143, 0.012857, -0.010286, 0.025714, 0.002571, -0.020571, 0.015429, -0.007714, 0.028286, 0.005143, -0.018, 0.018, -0.005143, -0.028286, 0.007714, -0.015429, 0.020571, -0.002571, -0.025714, 0.010286, -0.012857, 0.023143, 0.0, -0.007714, 0.004286, -0.003429, 0.008571, 0.000857, -0.006857, 0.005143, -0.002571, 0.009429, 0.001714, -0.006, 0.006, -0.001714, -0.009429, 0.002571, -0.005143, 0.006857, -0.000857, -0.008571, 0.003429, -0.004286, 0.007714, 0.0, -0.007714, 0.004286, -0.003429, 0.008571, 0.000857, -0.006857, 0.005143, -0.002571, 0.009429, 0.001714, -0.006, 0.006, -0.001714, -0.009429, 0.002571, -0.005143, 0.006857, -0.001714, -0.017143, 0.006857, -0.008571, 0.015429, 0.0, -0.015429, 0.008571, -0.006857, 0.017143, 0.001714, -0.013714, 0.010286, -0.005143, 0.018857, 0.003429, -0.012, 0.012, -0.003429, -0.018857, 0.005143, -0.010286, 0.013714, -0.001714, -0.017143, 0.006857, -0.008571, 0.015429, 0.0, -0.015429, 0.008571, -0.006857, 0.017143, 0.001714, -0.013714, 0.010286, -0.005143, 0.018857, 0.003429, -0.012, 0.018, -0.005143, -0.028286, 0.007714, -0.015429, 0.020571, -0.002571, -0.025714, 0.010286, -0.012857, 0.023143, 0.0, -0.023143, 0.012857, -0.010286, 0.025714, 0.002571, -0.020571, 0.015429, -0.007714, 0.028286, 0.005143, -0.018, 0.018, -0.005143, -0.028286, 0.007714, -0.015429, 0.020571, -0.002571, -0.025714, 0.010286, -0.012857, 0.023143, 0.0, -0.023143, 0.012857, -0.010286, 0.025714, 0.002571, -0.006857, 0.005143, -0.002571, 0.009429, 0.001714, -0.006, 0.006, -0.001714, -0.009429, 0.002571, -0.005143, 0.006857, -0.000857, -0.008571, 0.003429, -0.004286, 0.007714, 0.0, -0.007714, 0.004286, -0.003429, 0.008571, 0.000857, -0.006857, 0.005143, -0.002571, 0.009429, 0.001714, -0.006, 0.006, -0.001714, -0.009429, 0.002571, -0.005143, 0.006857, -0.000857, -0.008571, 0.003429, -0.004286, 0.007714, 0.0, -0.015429, 0.008571, -0.006857, 0.017143, 0.001714, -0.013714, 0.010286, -0.005143, 0.018857, 0.003429, -0.012, 0.012, -0.003429, -0.018857, 0.005143, -0.010286, 0.013714, -0.001714, -0.017143], "implied": [{"days": 5, "volatility": 0.3}, {"days": 21, "volatility": 0.27}, {"days": 42, "volatility": 0.2}]}],
    ["delta-hedge-simulation", "Delta-hedge simulation", "Profit of holding one option to expiry while hedging at set intervals, with costs and an optional no-trade band. Prices have no jumps here; real ones do. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"spot": 100, "strike": 100, "ttm": 0.25, "implied_volatility": 0.28, "realized_volatility": 0.22, "quantity": -100, "rebalances": 60, "cost_bps": 2, "delta_band": 0.02, "paths": 5000, "seed": 7}],
    ["expiry-plan", "Expiry and assignment plan", "Shares and cash after expiry in each price region, with the chance of finishing near a short strike. Early exercise is outside the model. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"positions": [{"kind": "PUT", "strike": 95, "quantity": -10}, {"kind": "PUT", "strike": 90, "quantity": 10}, {"kind": "CALL", "strike": 105, "quantity": -8}], "spot": 99, "ttm": 0.02, "volatility": 0.3, "shares": 800, "cash": 60000}],
    ["lot-accounting", "Lot and currency accounting", "Exact realized and unrealized profit of one long position through purchases, sales, splits and dividends, with currency gains separated. This is not tax advice. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"events": [{"kind": "BUY", "date": "2026-01-05", "quantity": "100", "price": "50", "fee": "5", "fx": "1.10"}, {"kind": "BUY", "date": "2026-03-02", "quantity": "50", "price": "62", "fee": "5", "fx": "1.08"}, {"kind": "SPLIT", "date": "2026-04-01", "ratio": "2"}, {"kind": "DIVIDEND", "date": "2026-05-15", "amount_per_share": "0.25", "fx": "1.12"}, {"kind": "SELL", "date": "2026-06-10", "quantity": "120", "price": "35", "fee": "6", "fx": "1.15"}], "method": "FIFO", "mark": {"price": "36.5", "fx": "1.14"}}],
    ["fund-nav", "Fund NAV and fees", "Roll NAV through one period with a management fee, a performance fee above the high-water mark, and subscriptions and redemptions at the closing price. One share class without equalization. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"opening_nav": "100000000", "opening_units": "1000000", "days": 31, "profit": {"realized": "1250000", "unrealized": "900000", "income": "80000", "financing": "-60000", "expenses": "-25000"}, "high_water_mark": "101", "management_fee_rate": "0.02", "performance_fee_rate": "0.2", "subscriptions": "5000000", "redemptions": "2000000"}],
    ["fund-returns", "Time- and money-weighted returns", "Returns from dated valuations and flows. The time-weighted figure is withheld when a flow date has no valuation. This is not a GIPS compliance claim. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"valuations": [{"date": "2025-12-31", "value": "1000000"}, {"date": "2026-03-31", "value": "1060000"}, {"date": "2026-09-30", "value": "1480000"}, {"date": "2026-12-31", "value": "1510000"}], "flows": [{"date": "2026-03-31", "amount": "400000"}]}],
    ["performance-attribution", "Allocation and selection attribution", "Explain active return by segment weights and choices within segments, linked so that periods add up. Currency and trading cost are not separated. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"periods": [{"segments": [{"segment": "Technology", "portfolio_weight": 0.5, "benchmark_weight": 0.4, "portfolio_return": 0.04, "benchmark_return": 0.03}, {"segment": "Energy", "portfolio_weight": 0.2, "benchmark_weight": 0.3, "portfolio_return": 0.01, "benchmark_return": 0.015}, {"segment": "Cash", "portfolio_weight": 0.3, "benchmark_weight": 0.3, "portfolio_return": 0.003, "benchmark_return": 0.003}]}, {"segments": [{"segment": "Technology", "portfolio_weight": 0.5, "benchmark_weight": 0.4, "portfolio_return": -0.01, "benchmark_return": 0.03}, {"segment": "Energy", "portfolio_weight": 0.2, "benchmark_weight": 0.3, "portfolio_return": 0.01, "benchmark_return": 0.02}, {"segment": "Cash", "portfolio_weight": 0.3, "benchmark_weight": 0.3, "portfolio_return": 0.003, "benchmark_return": 0.003}]}]}],
    ["yield-curve", "Yield-curve factors", "Level, slope and curvature with forward rates from 5-64 zero rates. Par yields are not zero rates. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"tenors": [0.25, 0.5, 1, 2, 3, 5, 7, 10, 20, 30], "yields": [0.0431, 0.0424, 0.0408, 0.0386, 0.0381, 0.0389, 0.0402, 0.0419, 0.0461, 0.0457]}],
    ["policy-expectations", "Policy-rate expectations", "Rate change priced at each central bank meeting by monthly average-rate futures. Prices include risk premia, so these are not forecasts. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"current_rate": 0.0383, "meetings": [{"date": "2027-01-27", "price": 96.21, "contract": "NEXT_MONTH"}, {"date": "2027-03-17", "price": 96.245}, {"date": "2027-05-05", "price": 96.36}]}],
    ["event-probability", "Event probability from markets", "Pool several prediction markets for one event and score past forecasts. Markets are assumed to resolve on the same rules; check that before comparing prices. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"markets": [{"name": "SYN-MARKET-A", "weight": 250000, "quotes": {"HOLD": {"bid": 0.61, "ask": 0.63}, "CUT": {"bid": 0.34, "ask": 0.36}, "HIKE": {"bid": 0.02, "ask": 0.04}}}, {"name": "SYN-MARKET-B", "weight": 90000, "quotes": {"HOLD": {"bid": 0.56, "ask": 0.6}, "CUT": {"bid": 0.38, "ask": 0.42}, "HIKE": {"bid": 0.01, "ask": 0.03}}}]}],
    ["factor-discovery", "Factor discovery", "Search a fixed list of price and volume factors on earlier dates and test the winners on later dates. Once you have read the later result, it is no longer untouched evidence. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [[-0.011994, 0.010449, 0.002757, 0.007385, 0.00354, -0.009922, 0.003954, -0.002926, 0.009407, -0.007713, 0.011641, -0.008057], [-0.000852, 0.008472, -6.4e-05, 0.002206, 0.003007, 0.011893, 0.011245, 0.003537, -0.006694, 0.005403, 0.00807, -0.006641], [0.011547, -0.000426, 0.007161, -0.002642, 0.010621, -0.006614, -0.006656, 0.001393, -0.002893, 0.004209, -0.005972, 0.006267], [0.002089, 0.009469, -0.000787, -0.012116, 0.002844, 0.006674, 0.001256, -0.00518, -0.00199, -0.000196, 0.00527, -0.008338], [-0.001062, -0.001339, 0.009079, 0.012495, 0.004407, -0.00335, -0.009998, -0.000688, 0.008115, 0.00056, 0.009666, 0.011981], [-0.003624, 0.004081, 0.002232, 0.003521, -0.014604, 0.00828, -0.001974, 0.010538, 0.007916, -0.002424, -0.002342, -0.008028], [-0.004112, -0.004465, -0.013454, 0.005194, -0.00892, -0.007123, -0.008877, 0.006513, 0.000522, 0.008666, -0.007782, 0.00242], [0.007694, -0.003298, 0.0056, -0.00162, 0.004517, 0.00758, 0.01007, -0.000945, 0.007316, 0.010436, -0.007602, 0.010891], [-0.003477, -0.011208, -0.009226, 0.010098, -0.001566, 0.002489, 0.0126, -0.002729, 0.008102, -0.002798, -0.010472, -0.011008], [-0.00353, -0.007161, -0.009392, -0.004812, -0.003628, -0.006073, -0.005856, 0.002084, 0.00508, 0.00254, 0.006648, -0.005274], [-0.000237, 0.01249, -0.008508, -0.007091, -0.001244, -0.01084, -0.007957, -0.007038, -0.000627, -0.001741, -0.006706, 0.009913], [0.002468, 0.004591, 0.002727, 0.005042, 0.000743, -0.009416, 0.002882, 0.00597, -0.007423, -0.011569, 0.00748, 0.001821], [-0.003369, -0.005413, 0.005038, -0.008375, -0.004218, 0.003053, -0.012787, -0.001837, 0.003984, 0.007777, 0.006079, 0.001855], [-0.000358, 0.011225, 0.008364, -0.003256, -0.008605, 0.005333, 0.003643, 0.008133, 0.006102, 0.008421, 0.005681, 0.001804], [-0.005212, 0.00142, -0.009991, -0.00614, 0.000594, 0.01134, 0.013605, 0.004774, -0.008359, 0.002463, 0.005886, -0.001358], [0.007526, 0.003237, -0.006087, -0.007559, 0.0131, -0.000182, -0.002897, -0.000141, 0.004986, -0.005492, 0.004983, 0.002379], [0.005992, 0.008463, -0.004553, 0.00894, -0.003069, -0.001597, 0.011034, -0.002746, -0.000352, 0.007236, 0.003983, -0.005577], [-0.010956, -0.012451, -0.003169, -0.000399, 0.004756, -0.010882, -0.011435, 0.00958, -0.008689, 0.008013, -0.002769, -0.006262], [0.010407, 0.001213, -0.002505, -0.002824, 0.005596, -0.00984, -0.006936, -0.013969, -0.010982, 0.005503, -0.003344, 0.006267], [-0.012703, -0.008349, 0.009889, 0.002259, 0.001966, -0.001954, 0.011443, 0.007984, -0.001386, 0.00303, 0.004436, -0.006997], [-0.004641, 0.008459, 0.009037, 0.01036, -0.007808, 0.007408, -0.011598, -0.004384, -0.003632, 0.004122, -0.009238, -0.008146], [0.007958, -0.009529, 0.003866, 0.005868, -0.002317, -0.003118, -0.006605, 0.000238, -0.001834, 0.002449, -0.010733, -0.007707], [-0.004123, 0.006854, -0.005405, -0.007222, 0.011002, -0.009677, 0.003773, -0.003814, -0.007253, -0.001164, 0.009557, 0.011673], [-0.003173, -0.006934, -0.001685, 0.010481, -0.002822, -0.009856, 0.003702, 0.00631, -0.002983, 0.002373, 0.000257, -0.006681], [-0.007795, -0.002647, 0.000541, -0.001198, -0.009037, 0.012682, -0.005342, 0.002764, 0.012553, -0.00503, -0.00604, 0.000448], [-0.000802, 0.011199, -0.011522, -0.00221, -0.000753, 0.00754, -0.003125, -0.007584, -0.005507, 0.000169, -0.00629, -0.000277], [0.002266, -0.007069, 0.007832, 0.008468, -0.007372, -0.004031, 6.2e-05, -0.007946, -0.001138, -0.001886, 0.002731, -0.001297], [0.010065, 0.002857, -0.010081, 0.006934, 0.012608, 0.01236, -0.007037, 0.002112, -0.010728, 0.003007, -0.009679, 0.002152], [0.001289, -0.003741, -0.007749, -0.005804, -0.007303, -0.005605, 0.009582, -0.004735, 0.012085, 0.004786, 0.006717, -9.4e-05], [-0.008617, -0.007632, -0.001286, -0.010126, 0.006698, -0.00636, 0.000445, -0.007926, -0.012273, -0.010939, -0.004874, 0.002544], [-0.0044, 0.006963, -0.001661, -0.004453, -0.011423, 0.010915, -0.007958, -0.008025, -0.005484, -0.008335, -0.001282, -0.00075], [-0.005841, -0.001522, -0.010076, -0.009532, -0.003554, 0.008519, -0.003429, 0.003252, 0.013156, -0.008327, 0.000312, 0.008529], [-0.008849, 0.009642, 0.001595, 0.002403, 0.003278, 0.000778, 0.012795, 0.008321, -0.001113, -0.005997, 0.007869, 0.006463], [-0.008475, 0.005476, 0.005652, 0.00492, 0.003334, -0.000627, -0.010778, -0.009356, 0.009361, 0.01537, 0.004437, -6e-06], [0.013405, 0.00224, 0.012629, 0.001298, 0.005138, 0.004826, 0.003295, -0.002555, -0.002116, 0.009844, -8.4e-05, -0.000917], [0.012791, -0.014204, 0.000109, -0.007184, -0.000933, -0.003814, 0.001407, -0.00594, -0.002738, 0.009723, -0.010406, -0.011651], [-0.011249, 0.008861, -0.00626, 0.011163, 0.004595, -0.006244, 0.003085, -0.00489, 0.000724, -0.005369, 0.010117, 0.009427], [0.003693, 0.010029, 7.6e-05, 0.009775, -0.013378, -0.004607, -0.000168, 0.007593, -0.007203, -0.007773, 0.004646, -0.004759], [0.00472, 0.008172, -0.002868, 0.00212, 0.006918, -0.006817, 0.010803, -0.000705, 0.012206, -0.013569, -0.008285, -0.007205], [-0.012027, 0.005025, -0.012034, -0.000481, 0.004967, -0.00077, -0.004658, -0.001545, -0.009716, -0.003899, -0.001102, -0.007711], [-0.011441, -0.008012, 0.011762, -0.012532, -0.002475, -0.006297, -0.00591, 0.000192, 0.000906, 0.00423, 0.007418, -0.008584], [0.006044, 0.008658, -0.006417, 0.004053, -0.008516, 0.011514, -0.002105, 0.000803, -0.005789, 0.006134, -0.012202, -0.002862], [-0.003366, -0.003223, -0.002354, -0.003097, 0.010853, -0.007097, -0.000833, 0.00833, 0.002471, 0.002391, 0.00505, 0.014309], [0.003778, 0.006465, 0.012723, -0.006309, 0.010323, 0.009804, 0.00156, -0.008606, -0.004897, -0.005921, 0.008451, -0.00702], [0.006736, -0.012522, 0.010752, -0.004314, -0.004043, -0.002198, 0.010109, -0.00511, -0.005989, 0.004675, 0.010497, 0.003854], [0.009836, 0.000204, 0.007974, 0.001069, -0.001571, -0.003586, -0.006394, -0.008675, -0.009664, -0.001249, -0.00327, -0.004835], [0.003946, -0.003574, -0.000322, -0.002016, 0.006189, -0.001724, 0.002945, -0.005723, -0.003186, -0.00631, -0.007279, -0.009556], [0.008412, 0.004801, -0.004514, 0.005999, -0.004484, -0.003554, -0.003851, 0.007674, -0.004663, -0.005777, 0.005247, 0.005869], [0.006372, -0.00937, -0.0099, 0.000915, 0.004388, -0.011052, 0.005063, -0.004908, 0.003419, -0.003568, -0.008707, 0.008305], [-0.009458, -0.001918, -0.00913, 0.006485, 0.003862, -0.00151, 0.001401, -0.000654, -0.009564, 0.007031, 0.008703, -0.003985], [0.006875, 0.005559, -0.002037, 0.000799, -0.012838, -0.006271, 0.011814, 0.004474, 0.011002, 0.011922, -0.002614, 0.010052], [-0.00571, -0.006248, -0.000787, -0.007006, 0.006459, 0.010944, -0.008059, -0.010678, -0.005246, -0.008037, -0.00154, -0.003325], [-0.010294, 0.001309, -0.004352, 0.008469, -0.003264, -0.000149, 0.005522, -0.001475, 0.008316, 0.006391, -0.00985, -0.008539], [0.000685, 0.007933, -0.002797, -0.00911, -0.002033, -0.008043, 0.00343, -0.005092, 0.001442, -0.00546, -0.003024, -0.006094], [-0.007862, 0.001861, 0.005277, -0.008888, 0.000779, 0.008045, -0.000296, -0.005036, -0.00268, -0.003252, -0.009554, 0.00804], [0.013356, -0.009918, -0.004158, -3.3e-05, 0.008229, -0.008327, 0.006922, -0.00605, -0.006673, -0.001393, 0.014338, 0.007476], [-0.007609, 0.005143, 0.001672, -0.002906, 0.00052, 0.000567, -0.000248, 0.011585, 0.002826, 0.005868, 0.00529, -0.005064], [-0.007534, -0.004704, 0.002453, 0.008013, 0.007777, -0.010102, 0.00559, -0.009576, 0.002233, -2.5e-05, 0.001046, 0.008505], [-0.009465, -0.011852, 0.002383, -0.007917, 0.000549, -0.002927, -0.001389, -0.004105, -0.011483, -0.004044, 0.003347, 0.005562], [-1.1e-05, 0.001337, 0.006222, 0.003631, 0.001964, -0.002366, -0.001178, -0.010123, -0.006727, 0.010339, 0.003205, 0.006035], [-0.001564, -0.00952, -0.009067, 0.010947, 0.005525, -0.00424, 0.003086, 0.011673, 0.002261, 0.003295, -0.008032, 0.00428], [-0.00368, 0.011718, 0.000633, 0.00026, 0.002427, 0.007987, 0.010211, -0.006422, 0.004418, -0.007705, 0.004886, 0.007911], [0.011866, 0.008856, -0.004415, 0.0036, -0.001123, -9.9e-05, -0.011309, -0.0069, 0.006062, -0.009405, -0.006274, -0.001593], [0.00431, -0.008485, 0.007283, -0.006172, 0.008134, -0.010004, -0.004159, -0.004419, 0.010605, 0.011417, -0.001898, -0.004478], [-0.000423, 0.006138, 0.004166, -0.001277, -0.001572, 0.009117, 0.011781, 0.005542, 0.005652, -0.003084, -0.004985, 0.001912], [-0.009289, -0.009658, -0.004182, -0.008125, -0.000469, -0.012054, -0.012979, -0.006524, -0.001067, -0.007677, 0.004138, -0.005509], [0.001792, 0.003886, 0.001434, 0.010864, 0.003241, -0.00724, -0.000231, 0.008733, 0.005927, -0.006617, -0.008313, -0.00646], [-0.012176, 0.003066, -0.00401, -0.003605, 0.007924, 0.006759, -0.00788, 0.002786, 0.003887, 0.013461, 0.008174, -0.002587], [0.013212, -0.000208, 0.004604, 0.009236, 0.004096, -0.003593, -2e-06, 0.008983, 0.003712, 0.008382, -0.000665, 0.013598], [0.006016, -0.004654, -0.005427, 0.009796, 0.005221, -0.009928, -0.003133, -0.007935, -0.002495, -0.005148, 0.001062, -0.001571], [-0.010955, -0.009854, 0.005888, 0.006366, -0.01326, -0.00813, 0.003416, -0.002394, 0.008757, -0.009008, -0.011365, 0.002614], [-0.010584, 0.003063, 0.007533, -0.003539, 0.004065, 0.003514, 0.009021, -0.005464, 0.00226, -0.00083, 0.012671, 0.002488], [-0.007609, -0.007412, -0.009545, -0.002045, 0.007108, -0.009932, 0.006664, -0.002858, -0.003309, -0.000633, 0.000474, 0.001313], [-0.009996, 0.006533, -0.001533, 0.007363, 0.001493, 0.001961, 0.007948, -0.007243, -0.004151, 0.005038, -0.000317, 0.001759], [-0.007706, -0.008551, -0.000413, -0.013865, 0.008646, -0.008709, -0.010856, -0.001127, 0.002948, -0.000248, -0.007276, 0.006685], [-0.00337, 0.005996, 0.006499, -0.001499, -0.004535, 0.012078, -0.001884, 0.006674, 0.001729, 0.005307, 0.003308, -0.00143], [0.0129, 0.003938, -0.008395, -0.003666, -0.012733, -0.005475, 0.001584, 0.002855, -0.010233, -0.009823, -0.010103, -0.001936], [0.008084, -0.010229, 0.002849, 0.01, 0.011217, 0.001189, 0.001816, -0.000931, -0.008004, 0.011655, -0.009222, 0.002838], [0.008626, -0.002537, -0.007556, 0.007099, -0.000273, -0.006698, -0.00754, 0.011575, -0.002997, -0.003105, 0.005912, -0.004977], [-0.007861, 0.007817, -0.005008, -0.007296, -0.011205, 0.00627, 0.009161, -0.010994, 0.007212, -0.012381, 0.013937, -0.008537], [-0.00648, -0.007844, -0.004022, 0.001175, 0.012972, 0.009059, 0.011186, -0.004188, 0.012356, -0.00801, 0.002373, 0.009891], [-0.01041, 0.010359, -0.006866, 0.000286, 0.008356, -0.012285, 0.002938, 0.002731, -0.007973, 0.004591, -0.002289, 0.010441], [-0.004225, -0.000565, 0.010426, -0.009, 0.007353, 0.007084, -0.001079, 0.005189, -0.01133, -0.005056, -0.001822, 0.002635], [0.011598, -0.012845, -0.000581, -0.00631, 0.003966, 0.002852, -0.001833, -0.006141, 0.009536, 0.011977, 0.000657, -0.01244], [-0.008211, -0.004604, -0.004215, 0.001584, -0.00124, -0.010152, -0.00124, 0.012834, 0.008218, 0.008586, -0.01113, 0.003714], [0.011024, 0.002601, 0.009549, 0.00486, -0.013682, 0.003263, -0.010521, 0.002843, 0.007787, 0.009457, 0.008256, 0.002595], [0.00548, 0.010658, -0.012497, 0.011565, -0.006885, 0.002357, -0.008389, 0.007199, -0.001727, -0.001609, -0.010768, 0.000392], [0.004608, -0.010921, 0.008074, 0.008335, 0.00808, 0.008783, 0.004092, -0.013758, 0.001215, -0.003494, 0.009935, 0.008882], [0.003855, 0.012322, -0.010259, 0.006542, 0.000262, 0.004035, -0.004873, -0.006485, -0.006276, 0.007257, 0.004002, 0.00872], [-0.012059, 0.002438, 0.003679, 0.006679, 0.004022, -4.5e-05, 0.010253, 0.004846, -0.003434, 0.007512, 0.007581, -0.004835], [0.006542, -0.012636, 0.008697, -0.009526, 0.010884, -0.011798, -0.007521, -0.004584, 0.005066, 0.004669, -8.5e-05, 0.00523], [-0.002512, 0.008735, 0.003396, -0.013334, 0.002942, 0.002979, 0.010641, 0.012459, -0.002068, -0.005707, -0.011886, 0.00635], [0.006107, -0.009434, -0.001935, -0.011053, -0.009225, 0.007709, -0.00403, 0.010703, 0.003106, 0.000176, 0.008524, -0.009164], [0.001701, 0.006307, -0.004042, -0.004915, -0.000583, 0.007464, 0.003127, -0.004115, 0.008929, -0.009251, 0.000538, -0.00179], [0.002106, -0.007249, -0.010112, 0.014903, 0.001334, -0.009126, -0.006668, 0.00956, 0.00313, 0.003424, -0.011369, 0.005627], [-0.011787, -0.002422, 0.000768, -0.005844, -0.002295, 0.008314, -0.00962, -0.013107, -0.001839, 0.005893, -0.006577, -0.007903], [0.005228, -0.007546, 0.009409, -0.00364, 0.000328, -0.010884, 0.012192, 0.001074, -0.010881, -0.002186, 0.007402, -0.002259], [-0.001608, 0.012569, -0.010911, 0.012691, 0.004902, -0.009265, 0.002825, 0.005584, 0.009357, -0.002846, 0.008794, -0.003932], [0.012245, 0.004023, -0.000943, 0.005833, 0.004051, 0.010396, -0.010623, 0.002012, -0.008784, 0.012334, -0.00205, 0.005049], [0.003797, 0.005553, 0.0032, -0.000746, 0.00029, 0.007711, -0.008123, -0.008712, -0.006217, -0.008536, 0.002751, -0.005599], [0.006919, -0.001136, 0.001646, -0.009113, -0.003173, -0.006466, -0.005841, 0.011738, 0.004122, -0.002734, 0.000193, 0.004833], [-0.012519, 0.007101, -0.007475, 0.001714, -0.010766, 0.012808, 0.008432, 0.005484, -0.006072, 0.008255, 0.00592, 0.007082], [-0.007267, -0.013335, 0.009265, -0.005771, 0.005181, 0.002018, 0.000185, -0.010882, 0.006019, 0.000512, 0.00282, -0.006729], [-0.003387, 0.007148, -0.008384, -0.005222, 0.004563, 0.001346, 0.005419, 0.002966, 0.005362, -0.001198, -0.000944, 0.01038], [0.007226, 0.001386, 0.002826, 0.002425, 0.007604, -0.003913, -0.01049, -0.009872, 0.002639, 0.006577, -0.003356, 0.000966], [8.1e-05, 0.008838, -0.011257, -0.009813, 0.002262, -0.009471, -0.000894, 9.3e-05, -0.000553, 0.001783, -0.010508, 0.005698], [-0.00151, 0.010121, -0.000944, 0.000695, -0.005409, -0.002011, 0.0002, -0.00897, 0.005611, -0.007249, -0.003971, -0.010819], [-0.005845, -0.004303, 0.011443, 0.008694, 0.001382, 0.006157, 0.0121, -0.005657, -0.012641, 0.00615, 0.000669, -0.004764], [-0.009484, -0.005697, -0.00651, -0.007725, 0.005271, -0.003786, 0.005195, -0.008961, 8.2e-05, -0.005102, 0.00954, 0.002938], [0.000523, -0.009594, -0.003212, 0.003829, 0.002491, 0.008872, -0.001861, -0.002801, -0.010397, 0.010912, 0.009273, -0.000806], [-0.007609, -0.005855, 0.00719, -0.01058, -0.00366, -0.002546, 0.001916, 0.002544, 0.005082, -0.008275, 0.00846, 0.007617], [0.008835, -0.008815, 0.010348, 0.00587, -0.010453, 0.010664, -0.00078, 0.014597, -0.009319, -0.008148, -0.004335, 0.004919], [0.001224, 0.006205, -0.003127, 0.00988, 0.001561, -0.008301, -0.008552, -0.011339, 0.015056, -0.001407, 0.00086, -0.010182], [-0.001328, -0.004489, 0.007649, 0.007476, 0.000736, -0.011181, -0.000224, 0.006746, 0.001969, 0.008193, 0.003007, 0.011173], [0.003209, -0.001216, -0.002412, 0.00107, 0.005201, 0.006925, -0.003981, -0.002366, 0.00338, -0.001272, -0.005706, 0.002059], [0.008778, 0.005861, -0.01259, 0.008041, 0.011634, 0.007503, 0.002455, 0.010304, -0.002802, 0.009641, -0.002875, -0.011802], [0.006833, -0.002288, -0.006635, -0.00835, -0.001416, 0.011004, 0.005632, -0.005649, 0.00212, 0.007793, 0.010293, 0.001609], [-0.008909, 0.010057, 0.012435, 0.006545, -0.012917, -0.007968, 0.010678, -0.010758, 0.007851, -0.008702, -0.003818, -0.008408], [-0.001837, -0.012181, -0.010178, 0.005806, 0.00423, -0.002853, -0.011596, 0.006456, 0.00982, -0.000218, -0.008351, 0.003557], [-0.001163, 0.011573, 0.014239, 0.005966, -0.007606, 0.001262, -0.009251, -0.010877, -0.004138, 0.00402, 0.003346, -0.005317], [-0.009246, -0.007589, 0.004242, -0.002281, 0.006882, 0.006247, 0.002654, -0.010405, -0.002367, -0.00374, -0.002568, -0.002364], [0.007962, 0.010687, -0.008147, -0.004231, 0.005527, 0.00973, -0.002721, 0.009487, 0.010122, -0.010196, -0.001656, 0.004462], [0.012317, 0.00134, -0.006328, 0.005887, -0.001762, -0.004509, -0.00277, -0.003582, -0.010954, 0.011964, -0.008599, 0.002121], [-0.008214, 0.010717, 0.000961, 0.005987, -0.003412, -0.005344, -0.006886, 0.003235, 0.00932, 0.002235, 0.008089, -0.008155], [-0.0024, -0.009659, 0.0056, -0.001818, -0.010781, 0.003644, -0.004516, 0.00686, 0.003417, 0.009594, 0.003106, 0.008379], [-0.003252, 0.010023, -0.00478, -0.008385, 0.007051, -0.000281, -0.007216, -0.009035, 0.000463, 0.006825, 0.003403, 0.000271], [-0.001209, 0.002759, -0.005091, -0.009993, -0.008027, 0.003866, 0.009847, -0.000258, -0.006193, 0.007409, 0.011168, -0.010828], [0.005206, 0.001614, -0.009044, 0.004201, -0.00044, 0.010396, 0.013249, -0.001066, -0.008409, -0.015161, -0.001101, -0.008233], [-0.010082, 0.004177, -0.003935, 0.009374, 0.004809, -0.008893, 0.006854, 0.004739, -0.005679, 0.003817, 0.005496, -0.007514], [0.007926, -0.011106, -0.00937, -0.006457, -0.009492, -0.010518, -0.00912, -0.008093, 0.010659, -0.013186, 0.002804, 0.011349], [0.002199, -0.008084, 0.006253, -0.005512, -0.006654, 0.005702, -0.008642, 0.011872, 0.001735, 0.012661, 0.00444, 0.00218], [0.009714, -0.009831, 0.008943, 0.011441, -0.001787, 0.009429, -0.003851, 0.005195, -0.004968, 0.006504, -0.005326, 0.004257], [0.007573, 0.001866, 0.012478, 0.010012, -0.001921, -0.011688, 0.007634, -0.007353, 0.003339, 0.005555, -0.002391, -0.009381], [-0.01141, -0.000921, -1.1e-05, 0.008402, -0.000109, 0.009779, 0.0026, -0.001771, 0.01012, -0.0109, -0.000408, 0.000728], [-0.011634, 0.004349, -0.009181, -0.011687, 0.002797, -0.001994, -0.009264, 0.011507, -0.008654, 0.008152, 0.002566, -2.5e-05], [-0.000325, 0.006309, -0.006791, -0.01235, -0.001234, -0.005507, 0.000563, 0.006877, -0.010103, 0.003947, 0.006707, 0.00465], [0.005893, -0.003829, 0.006277, -0.004584, -0.008156, -0.008321, -0.009162, -0.011413, -0.000177, 0.003076, -0.009737, 0.011763], [0.010446, -0.003671, -0.003762, -0.004841, 0.000433, -0.002903, -0.005104, 0.002126, 0.012026, -0.001249, 0.011333, -0.000528], [-7e-05, -0.004099, 0.002199, 0.000277, -0.008315, 0.001571, 0.003328, 0.008338, 0.004231, -0.007407, 0.008411, -0.007697], [0.000952, 0.004101, 0.003658, 0.012625, 0.003185, -0.004071, 0.006916, 0.003308, 0.003051, -0.003482, 0.005556, 0.005871], [-0.007109, 0.008413, -0.003511, -0.006133, 0.008449, 0.008548, -0.000586, -0.003827, -0.00618, 0.003276, -0.003001, -0.011418], [0.004372, 0.001296, -0.000416, -0.003662, 0.009677, 0.008492, 0.012205, 0.010773, 0.01007, 0.000579, 0.000768, -0.009977], [-0.011767, 0.009299, -0.000851, 0.001726, 0.009666, 0.000667, -0.013007, -0.002482, 0.008049, -0.009943, 0.006479, 0.000674], [-0.000878, -0.009838, 0.004629, -0.005724, -0.009041, -0.013371, -0.00438, -0.005287, -0.009794, 0.009756, -0.01184, 0.013073], [0.000458, -0.012634, 0.008562, 0.006147, 0.001593, -0.005211, -0.006485, 0.010391, 0.008066, 0.007702, 0.010456, 0.004004], [-0.005256, -0.001184, 0.008869, 0.004307, -0.011192, 0.005166, 0.012889, -0.010799, 0.002364, 0.000389, -0.011269, 0.0024], [0.004664, 0.012416, -0.000127, 0.007669, -0.002217, -0.007393, -0.006323, 0.006021, 0.00935, 0.002118, -0.001242, 0.006248], [-0.010424, -0.000747, 0.008842, -0.006789, 0.001469, -0.000781, -0.009696, -0.005007, -0.0078, -0.004366, 0.004613, 0.004744], [0.007457, 0.004875, 0.007907, 0.004773, 0.004884, 0.010471, 0.01077, 0.008535, -0.004898, -0.009798, -0.006566, 0.007419], [-0.00328, 0.009824, -0.010622, -0.008146, -0.006106, -0.00884, 0.007989, 0.003716, 0.001886, 0.004265, -0.010796, -0.002198], [-0.009279, 5.2e-05, 0.006377, -0.010244, 0.008295, 0.000484, -0.011262, -0.004367, 0.002588, 0.004033, -0.008529, -0.006275], [-0.009389, -0.013929, -0.000595, -0.009535, 0.011189, -0.00638, 0.003301, 0.003476, -0.002209, 0.00291, 0.005756, 0.006043], [-0.007955, -0.009807, 0.00412, -0.002431, -0.000152, -0.003095, 0.011161, -0.009556, 0.003028, -0.005079, -0.009439, -0.011625], [-0.001101, 0.010407, 0.00586, 0.000932, 0.008937, -0.010082, -0.011308, 0.009414, -0.004794, 0.008233, 0.008002, -0.005364], [-0.001315, 0.006254, 0.004068, 0.000227, 0.001048, 2.2e-05, -0.000683, -0.006423, -0.007619, -0.000319, 0.01247, 0.007817], [0.012163, 0.011117, -0.005147, 0.005058, -0.015163, 0.012657, 0.012749, 0.001465, 0.003174, -0.008043, 0.003073, 0.003173], [0.005594, -0.001771, -0.007734, -0.007153, 0.010667, 0.010149, -0.006553, 0.002986, -0.003529, -0.005877, -0.013183, -0.009143], [-0.011912, -0.006289, 0.002164, 0.002867, 0.008855, 0.007889, -0.006157, 0.00568, -0.007842, -0.007859, 0.003632, -0.001834], [-0.00177, -0.01271, 0.011119, 0.001827, -0.009179, 0.007498, 0.000253, -0.011169, 0.014169, -0.002718, 0.008438, -0.003016], [0.001455, 0.00152, -0.003661, 0.010995, -0.009276, -0.009469, -0.011069, 0.00166, 0.005914, 0.010159, -0.006505, 0.002448], [-0.008425, 0.009969, 0.007646, 0.006449, -0.003518, -0.004013, 0.000658, -0.009815, 0.001206, 0.000702, 0.002515, 0.006165], [0.001126, 0.008882, 0.007209, -0.001815, -0.003239, -0.001264, -0.006894, -0.010147, 0.008099, 0.001058, -0.00361, 0.004105], [-0.002273, -0.002754, -0.000831, 0.004352, -0.008966, 0.001865, 0.012959, 0.007694, 0.004755, 0.006489, 0.003416, -0.009802], [0.011817, -0.008878, 0.007762, 0.002877, 0.005277, -0.005902, -0.001464, -0.006729, -0.004753, 0.000199, -0.009486, -0.002784], [-0.001378, 0.005906, -0.003244, -0.003657, -0.001728, -0.009478, 0.007274, -0.004455, -0.004325, 0.003808, -0.008992, -0.000643], [-0.01106, 0.006052, 0.00453, 0.004196, 0.011165, 0.011997, -0.007408, 0.007257, -0.005016, -0.002532, 0.001124, 0.006632], [0.008166, 0.005244, -0.006049, -0.010214, -0.008025, 0.008505, 0.011292, -0.009162, -0.011752, -0.010326, 0.000117, 0.004997], [-0.007329, -0.010805, 0.001562, 0.009169, 0.008302, 0.001478, -0.014213, -0.006853, 0.00677, -0.000801, 0.005561, 0.005139], [-0.010952, -0.008988, 0.005937, -0.007498, 0.000767, -0.008888, -0.002996, 0.012493, -0.005501, 0.002801, -0.004807, 0.007226], [0.002144, -0.005195, 0.00507, 0.008032, -0.010395, -0.007245, -0.002763, 0.005142, 0.013978, -0.000974, -0.002018, -0.009153], [0.008619, -0.009791, -0.002364, 0.00474, 0.007171, 0.00431, 0.004251, -0.012996, 0.005189, 0.012334, -0.008067, -0.00644], [0.000263, 0.006652, -0.000526, 0.002, -0.00849, -0.002818, -0.000635, -6.4e-05, 0.010786, 0.008267, -0.005965, -0.006313], [0.006551, -0.000468, 0.00457, 0.00429, -0.000583, -0.007905, -0.000284, -0.008623, 0.008133, -0.003286, 0.003734, -0.009584], [-0.010728, 0.00907, 0.009236, -0.000837, -0.006592, 0.010297, -0.007354, 0.00727, -0.012028, 0.000147, 0.011076, 0.011505], [0.007909, -0.006568, -0.007435, 0.00949, 0.012181, -0.011244, 0.011617, -0.001402, 0.002448, 0.006752, 0.000436, 0.010278], [-0.005269, -0.009085, 0.009756, -0.011493, 0.006891, -0.007516, -0.000934, 0.012699, 0.003935, -0.006729, -0.009611, 0.000327], [0.001365, -0.004797, -0.00041, 0.00416, 0.010022, -0.003509, 0.007337, -0.011458, 0.004447, 0.006839, -0.009858, 0.00406], [-0.004368, 0.004278, 0.003371, -0.010373, -0.001802, -0.00132, 0.001558, 0.00803, 0.009784, 0.00804, -0.008002, 0.008098], [-0.004965, 0.009419, 0.010109, 0.005395, 0.005375, 0.001016, 0.006353, -0.000671, -0.012101, 0.006246, -0.008066, -0.007011], [0.001746, -0.009179, 0.000873, 0.001162, -0.000885, 0.007506, -0.006613, 0.004205, 0.005524, 0.006159, 0.012087, 2.8e-05], [-0.008673, -0.010856, -0.008153, 0.006019, 0.003456, 0.001423, -0.002496, 0.004774, -0.006234, 0.00421, -0.001986, 0.009699], [0.006308, -0.002278, -0.008391, 0.00467, -0.005461, 0.001405, 0.008717, -0.007789, 0.003887, 0.000371, 0.003371, -0.007103], [-0.004768, -0.002551, -0.004939, 0.008814, 0.011231, -0.010724, -0.00932, -0.002404, 0.009778, 0.001668, 0.011158, -0.01185], [-0.00246, 0.003813, -0.005546, 0.000436, -0.00166, -0.007571, 6.3e-05, -0.011491, -0.008405, 0.003331, 0.00416, -0.003009], [0.009475, -0.002783, 0.005174, 0.001463, -0.001241, 0.012363, -0.003127, 0.012999, 0.001403, -0.012351, 0.003968, 0.010714], [-0.011786, 0.005461, 0.007581, -0.008815, -0.010422, 0.000939, 0.009769, -0.009232, -0.011135, 0.010065, 0.004158, -0.010674], [-0.01, 0.001837, -0.00563, -0.005637, -0.008692, 0.005712, 0.010736, 0.005577, 0.011605, -0.00654, 0.008208, 0.011427], [-0.0031, -0.011557, 0.003317, 0.012305, -0.009771, 0.005488, 0.007452, 0.005708, -0.005379, -0.002808, 0.002048, -0.006553], [0.012793, -0.008501, 0.010558, 0.0005, 0.009418, 0.000607, -0.00753, -0.004788, 0.012892, -0.001684, -0.013164, -0.012061], [-0.008667, -0.007109, -0.002489, 0.007268, 0.009722, -0.002869, 0.004874, -0.011804, -0.007897, -0.007293, -0.003879, 0.001985], [-0.000255, -0.000457, -0.012127, -0.008437, -0.003125, -0.00456, -0.006765, -0.00758, -0.002932, -0.008213, 0.01148, -0.003617], [-0.001691, -0.008872, -0.007079, -0.005045, -0.009133, 0.001898, -0.011305, 0.008294, 0.00074, 0.011692, -0.006111, 0.00609], [0.007402, 0.00896, -0.00233, -0.011935, -0.00344, -0.002006, 0.009393, 0.012254, -6.2e-05, 0.009073, 0.002217, 0.003441], [-0.007202, -0.003673, -0.009757, -0.009016, 0.004421, 0.007906, 0.002202, 0.008822, 0.003271, 0.002934, -0.004573, -0.009386], [-0.007366, 0.012821, -0.005244, -0.004657, -0.01165, 7.2e-05, 0.003747, 0.00813, 0.010835, -0.000656, -0.011792, 0.003313], [0.010519, 0.003292, -0.006418, 0.014047, 0.004499, -0.001245, 0.010041, -0.01081, -0.008125, -0.012533, -0.005771, -0.006558], [0.007032, -0.0064, 0.015535, -0.00709, -0.005628, 0.002956, -0.001664, 0.000381, -0.002405, -0.00782, 0.00578, 0.003948], [-0.003857, -0.013198, -0.008148, 0.005674, -0.008275, 0.006942, -0.01368, 0.000233, -0.008634, -0.000662, 0.001974, -0.002358], [0.009534, -0.002175, -0.00156, -0.002598, -0.006795, -0.01225, 0.004161, -0.005237, -0.010448, -0.000696, 0.001915, 0.008548], [0.005414, -0.000874, 0.006715, -0.009766, 0.004039, 0.002104, -0.00498, -0.006654, 0.013615, -0.000556, -0.004304, -0.009336], [-0.002635, 0.002268, 0.005247, 0.004561, 0.005571, 0.002962, -0.000669, 0.002761, -0.002559, -0.001148, -0.005929, 0.005957], [0.0028, 0.001884, 0.001913, 0.002863, 0.006707, 0.001054, -0.006982, 0.005319, -0.006502, -0.003277, 0.003952, -0.00397], [0.008911, 0.010973, 0.000606, 0.009115, 0.008984, -0.004773, 0.00468, 0.009199, 0.011831, -0.011187, -0.008718, 0.004294], [-0.008566, 0.004047, -0.007334, 0.009943, -0.004153, -0.005127, -0.004545, -0.005691, 0.009359, -0.008624, -0.004396, -0.000315], [-0.008251, 0.003924, 0.000495, -0.003961, -0.007066, -0.010208, 0.009405, -0.010568, 0.006452, 0.009979, 0.005893, -0.009593], [-0.004346, -0.006866, 0.00607, -0.0099, -0.010429, -0.001648, -0.009009, 0.002864, -0.002455, 0.001932, 0.007979, 0.0003], [0.011952, -0.006978, -0.010349, 0.009017, 0.003867, 0.009667, 0.007339, 0.001541, -0.006328, 0.007774, 0.000276, 0.000923], [0.006713, 0.001985, 0.007112, -0.004473, -0.007866, 0.004198, 0.001208, -0.007104, -0.007795, -0.007131, -0.011968, -0.007863], [0.012153, 0.002007, -0.010106, -0.007087, -0.006781, -0.010056, -0.00908, -0.004879, -0.000125, 0.011341, 0.006265, 0.002718], [0.005683, 0.005624, 0.011295, -0.000734, 0.005446, -0.004526, 0.002552, 0.001742, -0.005726, -0.007891, -0.004987, -0.009301], [-0.012833, -0.004108, 0.00141, 0.013058, 0.012624, -0.003513, 0.001621, -0.01126, 0.01191, -0.011593, -0.010848, -0.000837], [0.001394, 0.004127, -0.007429, -0.002769, -0.002727, -0.009466, -0.009509, 0.00324, -0.009757, 0.008869, 0.013854, -0.008932], [0.004883, 0.003706, 0.009607, 0.008652, -0.000725, 0.005837, 0.013408, -0.008913, -0.005165, -0.006038, 0.010435, 0.002515], [-0.010181, 0.009575, -0.008976, -0.001007, 0.003162, -0.004797, 0.011616, 0.000392, -0.006388, -0.009957, -0.003558, -0.010325], [0.002684, -0.003642, 0.000756, -0.013047, -0.002809, 0.012208, -0.003903, -0.00543, -0.003932, 0.007398, 0.004346, -0.005832], [0.003085, -0.005099, 0.009923, -0.000315, -0.011528, 0.002327, 0.003265, 0.009365, -0.003294, 0.004333, -0.013583, 0.010505], [0.010721, -0.005642, -0.000316, -0.000855, 0.002283, -0.003281, 0.004182, -0.002811, 0.000623, -0.002844, -0.000935, 0.002116], [-0.004769, -0.000565, -0.006885, -0.002192, 0.000522, -0.000664, -0.006165, 0.007194, 0.002505, -0.001351, -0.004045, -0.006656], [-0.000781, 0.011704, 0.006612, 0.010947, -0.008879, 0.007573, -0.012637, -0.009559, 0.009175, 0.00599, -0.007716, -0.002633], [-0.009859, -0.010839, -0.001352, 0.009659, -0.004196, -0.00323, 0.001909, -0.010511, 0.005186, -0.00842, 0.012384, 0.005342], [0.003237, 0.010398, -0.008455, -0.011494, -0.004356, 0.00809, -0.008489, -0.007057, 0.009631, -0.001781, 0.00474, -0.001675], [-0.011168, -0.012507, 0.002859, -0.005833, -0.00875, -0.007544, -0.006845, -0.000855, 0.0016, 0.007097, -0.009331, 0.006241], [0.006883, -0.009454, 0.002066, 0.006238, 0.011763, 0.008152, -0.005288, 0.002595, -0.004639, 0.011178, -0.001168, 0.003424], [-0.002921, -0.009985, -0.008463, 0.00079, 0.006994, -0.009262, -0.003462, 0.000401, -0.012149, -0.013363, -0.00638, -0.009905], [-0.002991, 0.013395, -0.001469, -0.001003, 0.00436, 0.002858, 0.00451, -0.007594, -0.003629, 0.005471, 0.002449, 0.001994], [-0.007001, -0.007737, -0.007093, 0.004158, 0.00986, 0.004347, -0.008815, 0.005777, -0.010173, -0.007094, -0.003261, -0.008461], [0.000583, 0.00398, 0.006899, 0.006971, -0.00165, -0.011783, -0.00248, 0.011773, -0.001587, 0.003632, -0.0066, 0.006863], [-0.003216, -0.010511, 0.011586, 0.008136, -0.01429, -0.004656, 0.013458, -0.003018, -0.00012, 0.007948, -0.002864, 0.011462], [0.000413, -0.007064, 0.010128, 0.008037, 0.011081, -0.000163, -0.000865, 0.007003, 0.006989, 0.012049, 0.011988, -0.010727], [-0.000858, 0.00543, 0.006148, -0.007762, -0.002845, 0.012422, -0.011958, -0.002087, 0.004291, 0.004658, -0.001131, 0.000777], [0.010286, 0.001526, -0.01011, 0.007276, -0.010963, -0.007955, -0.004675, -0.006009, 0.01097, -0.008581, 0.009774, -0.002001], [-0.001678, 0.003856, -0.005544, -0.010005, 0.00861, 0.010323, 0.001806, -0.000859, 0.001363, 0.004642, -0.007973, -0.006605], [0.005649, -0.005995, 0.009828, -0.012543, 0.012876, -0.004044, -0.001274, -0.004198, -0.000991, -0.009178, -0.005822, -0.004824], [0.000925, 0.007108, -0.008427, 0.008064, -0.007131, 0.000712, 0.003866, 0.00857, -0.00885, 0.006222, 0.001013, 0.0086], [0.003163, 0.008601, 0.009785, -0.004916, 0.010645, 0.006691, 0.003161, 0.000636, 0.004824, 0.000527, -0.00428, -0.001625], [0.005451, -0.010857, 0.000119, -0.001506, -0.006298, -0.008047, -0.007641, -0.00107, -0.002434, 0.008192, -0.008319, 0.012694], [0.005481, -0.003993, -0.007863, 0.013495, -0.005482, 0.004654, 0.006043, 0.010757, -0.00016, 0.007234, -0.005822, 0.00861], [0.00806, -0.01081, -0.011714, 0.011631, 0.008994, 0.003002, -0.003513, -0.006254, 0.012685, 0.000811, 0.001398, -0.010071], [-0.013218, 0.006926, -0.003519, -0.009522, -0.004684, -0.010773, 0.001694, 0.004906, 0.008425, -0.012205, 0.007865, 0.003075], [-0.003696, 0.000145, 0.006671, 0.005883, -0.003674, 0.005883, -0.011544, -0.003484, 0.007036, -0.005164, -0.007233, 0.000369], [-0.011983, 0.007791, -0.004112, 0.00834, -0.009355, 0.008011, -0.004579, -0.004514, -0.010668, 0.000745, 0.005464, 0.007889], [-0.00866, 0.007493, 0.00599, -0.005566, 0.004235, -0.007173, 0.007228, -0.009966, -0.007434, -0.002923, -0.002564, -0.008095], [0.003743, 0.005128, 0.00936, -0.000706, -0.005564, -0.00681, 0.01125, 0.013869, 0.002168, 0.005673, -0.010806, 0.011221], [-0.005167, 0.006303, 0.005465, 0.010313, -0.001739, 0.007936, -0.001689, 0.009377, 0.009593, -0.004011, 0.00831, -0.010261], [0.010863, -0.006442, -0.012322, 0.004137, -0.001554, -0.005515, 0.007071, 0.008531, 0.007462, -0.000851, 0.00608, -0.007196], [0.012827, 0.009219, -0.003005, 0.009039, -0.00229, 0.008264, -0.005128, -0.008226, -0.007954, 0.000953, 0.006691, 0.002924], [-0.007959, -0.011647, 0.001741, 0.00667, -0.005365, -0.001604, 0.009539, -0.00836, 0.007491, -0.002282, -0.004896, -0.009639], [-0.007929, 0.004932, 0.002572, 0.006115, 0.004283, -0.007428, -0.009113, 0.00806, 0.005579, 0.002374, -0.001977, 0.004707], [0.001684, 0.004852, -0.00354, -0.001347, -0.000541, -0.011658, 0.002516, -0.005782, -0.009676, 0.002463, 0.003134, 0.007531], [0.001335, -0.010061, -0.005625, -0.005759, 0.006858, 0.01108, 0.007803, 0.012001, -0.005673, -0.00543, -0.002523, 0.010885], [0.010569, -0.010115, -0.003793, -0.011652, -0.004229, -0.004366, -0.00671, 0.00636, 0.003797, -0.000448, -0.006009, 0.009888], [0.005905, 0.014492, -0.004765, 0.001261, -0.000702, -0.002146, 0.003701, -0.009347, -0.007938, 0.003516, 0.006561, -0.000391], [0.007801, -0.001401, -0.000693, 0.011231, 0.003362, 0.011761, 0.008083, 0.010041, -0.004808, 0.011545, -0.010384, 0.001251], [-0.000966, -0.000223, 0.002064, 0.003564, 0.007396, -0.004559, -0.00019, -0.000293, -0.005875, -0.004552, 0.008035, 0.001713], [-0.002108, 0.004292, -0.010103, -0.00229, 0.010317, -0.000373, -0.010691, 0.001545, 0.010161, -0.005474, -0.011188, -0.004497], [0.000391, 0.005006, 0.004209, 0.007381, -0.011403, 0.003834, -0.011202, 0.010534, 0.007461, 0.004459, -0.006152, -0.005959], [-0.006489, -0.006928, 0.011412, 0.000376, 0.006877, -0.011207, -0.006584, 0.006284, -0.010003, -0.004802, -0.003242, -0.002612], [-0.00127, 0.005579, 0.002281, -0.013546, -0.013564, -0.008656, 0.013952, -0.014754, 0.010838, -0.007108, 0.014541, 0.012202], [0.003123, -0.004505, -0.008238, 0.006641, 0.001176, -0.001142, -0.000912, 0.007436, -0.009869, 0.011492, 0.003948, 0.000672], [0.009315, 0.002217, -0.003328, 0.002947, -0.008941, 0.013805, 0.000905, 0.003761, 0.009944, -0.000227, 0.008086, -0.000621]], "windows": [5, 10, 20], "max_selected": 3, "replications": 400, "seed": 1}],
    ["model-tuning", "Nested model tuning", "Choose settings inside each training window only, then score them on the dates that follow. The scores describe the procedure, not a promise for the suggested settings. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"features": [[-0.999865, -0.999775, -0.999685], [-0.489805, -0.149676, 0.190454], [0.608116, -0.986474, -0.581064], [0.349668, -0.083887, -0.517442], [0.807734, 0.679557, 0.55138], [0.138139, 0.896898, -0.344343], [0.089855, 0.149758, 0.209662], [-0.61195, 0.980084, 0.572117], [0.577437, -0.370938, 0.680686], [-0.538925, 0.435125, -0.590826], [-0.462713, -0.104522, 0.253669], [0.36234, 0.603899, 0.845459], [0.493378, 0.822297, -0.848784], [-0.1426, -0.904333, 0.333933], [0.551513, 0.919188, -0.713137], [0.070275, 0.117126, 0.163976], [0.259803, -0.233661, -0.727125], [0.970507, 0.950845, 0.931184], [-0.64273, 0.262117, -0.833036], [0.799668, 0.666114, 0.532559], [0.782614, -0.028977, -0.840568], [-0.443695, -0.739492, 0.964712], [0.396986, -0.005023, -0.407032], [0.917992, -0.470013, 0.141982], [0.409206, 0.015343, -0.37852], [0.769199, 0.615331, 0.461464], [-0.011722, 0.647129, -0.694019], [0.147924, -0.420127, -0.988177], [0.441067, 0.068446, -0.304176], [0.764157, -0.059739, -0.883634], [0.617462, 0.362436, 0.10741], [-0.512133, -0.853554, 0.805024], [0.85074, 0.084567, -0.681606], [0.089357, 0.148929, 0.208501], [-0.627421, 0.954298, 0.536017], [-0.261293, 0.897845, 0.056983], [-0.865152, -0.108586, 0.64798], [0.265637, 0.442728, 0.619819], [0.554444, 0.924073, -0.706298], [-0.438221, -0.063701, 0.310819], [0.656908, -0.905154, -0.467215], [-0.406443, -0.677405, -0.948367], [0.597296, 0.995493, -0.60631], [0.069565, -0.550726, 0.828984], [-0.045708, -0.07618, -0.106652], [-0.362921, 0.728465, -0.18015], [-0.570029, -0.283381, 0.003267], [0.151154, 0.91859, -0.313975], [0.341648, -0.76392, 0.130512], [-0.317799, 0.803668, -0.074865], [-0.496197, -0.160328, 0.175541], [0.088059, 0.813432, -0.461195], [0.700182, -0.83303, -0.366243], [0.474849, 0.791415, -0.892019], [-0.56413, 0.393117, -0.649636], [0.884789, 0.141314, -0.60216], [-0.366939, -0.611566, -0.856192], [-0.528092, -0.880154, 0.767784], [0.453335, 0.088892, -0.275551], [0.953833, 0.923055, 0.892276], [0.462348, 0.770579, -0.921189], [-0.016466, 0.639224, -0.705086], [-0.808871, -0.014784, 0.779302], [-0.990911, 0.348482, -0.312126], [-0.265305, -0.442175, -0.619045], [-0.542691, -0.237818, 0.067055], [-0.227216, 0.287973, 0.803162], [0.047143, 0.745239, -0.556666], [-0.349336, -0.582226, -0.815116], [-0.776201, -0.627001, -0.477801], [0.02498, 0.041633, 0.058286], [-0.195511, -0.325852, -0.456193], [0.474095, 0.790159, -0.893778], [-0.955324, -0.258873, 0.437578], [-0.439531, -0.065885, 0.307761], [-0.59978, -0.332967, -0.066154], [-0.003784, -0.672973, 0.657837], [-0.661305, 0.897825, 0.456955], [0.14518, 0.908634, -0.327913], [-0.007608, 0.653987, -0.684419], [0.751278, 0.585463, 0.419649], [0.944826, 0.908043, 0.87126], [-0.318613, 0.135645, 0.589903], [0.223835, -0.293609, -0.811052], [0.733505, -0.777491, -0.288488], [-0.964084, -0.273474, 0.417137], [0.684273, -0.859546, -0.403364], [0.526235, 0.877059, -0.772118], [-0.09458, 0.509033, -0.887353], [0.530086, -0.449856, 0.570201], [-0.206365, 0.989392, 0.185148], [0.558273, 0.930454, -0.697364], [0.37991, -0.033484, -0.446877], [0.63032, -0.2828, 0.804081], [0.187703, 0.979505, -0.228692], [0.622887, -0.295188, 0.786736], [-0.62179, 0.963683, 0.549157], [-0.424419, -0.040698, 0.343023], [0.8885, -0.519166, 0.073167], [0.795338, -0.674437, -0.144212], [-0.249468, 0.250886, 0.75124], [-0.092363, 0.512728, -0.882181], [-0.466891, -0.111485, 0.24392], [0.693175, 0.488625, 0.284075], [0.243816, 0.40636, 0.568905], [-0.744374, -0.573957, -0.40354], [0.299837, 0.499728, 0.699619], [-0.589466, 0.350891, -0.708753], [-0.092731, -0.154551, -0.216372], [-0.207018, -0.34503, -0.483042], [-0.956468, -0.927447, -0.898425], [0.335237, -0.774605, 0.115554], [0.237087, -0.938188, -0.113464], [0.428905, 0.714842, -0.999221], [-0.309945, 0.150091, 0.610127], [0.627416, -0.954306, -0.536028], [0.020824, 0.701373, -0.618078], [-0.811989, -0.019982, 0.772025], [0.464192, -0.559681, 0.416447], [0.988114, -0.353143, 0.305599], [-0.751879, -0.586465, -0.421051], [0.041913, 0.736522, -0.568869], [-0.804924, 0.65846, 0.121844], [-0.491033, 0.514945, -0.479076], [-0.639723, 0.933796, 0.507314], [-0.050499, -0.750831, 0.548837], [0.380881, 0.634802, 0.888723], [-0.481425, 0.530959, -0.456657], [-0.844422, -0.074036, 0.696349], [0.914296, 0.190493, -0.53331], [-0.029372, -0.71562, 0.598133], [0.195307, 0.325512, 0.455717], [-0.317543, 0.804095, -0.074267], [-0.114675, 0.475541, -0.934242], [0.512021, 0.853368, -0.805285], [-0.244231, 0.926281, 0.096794], [0.7146, 0.524334, 0.334068], [0.475186, 0.12531, -0.224566], [-0.298196, 0.836339, -0.029125], [-0.233713, 0.943811, 0.121336], [0.432373, 0.720621, -0.991131], [-0.94355, -0.905916, -0.868282], [-0.082491, 0.529181, -0.859146], [0.060317, 0.100529, 0.14074], [-0.432252, 0.612914, -0.341921], [0.773562, -0.044063, -0.861689], [0.608696, -0.985507, -0.57971], [0.359514, 0.599189, 0.838865], [0.082742, -0.528764, 0.859731], [0.025035, 0.041725, 0.058415], [0.468664, 0.114439, -0.239785], [0.860097, 0.100162, -0.659773], [-0.239131, 0.934781, 0.108694], [0.895473, 0.825788, 0.756104], [-0.61816, -0.3636, -0.109041], [0.786732, 0.644553, 0.502374], [0.333279, -0.777869, 0.110983], [-0.308618, -0.514364, -0.72011], [0.682746, -0.86209, -0.406927], [0.821083, 0.035139, -0.750806], [0.504679, 0.174464, -0.15575], [-0.66275, -0.437916, -0.213082], [0.416105, -0.639825, 0.304245], [-0.188485, -0.980809, 0.226867], [-0.381908, -0.636514, -0.891119], [0.902875, 0.838125, 0.773375], [0.682839, -0.861936, -0.40671], [-0.693625, -0.489374, -0.285124], [0.049646, -0.583924, 0.782506], [0.438821, -0.601966, 0.357248], [0.313555, 0.522592, 0.731629], [-0.371803, 0.046995, 0.465793], [0.694541, 0.490902, 0.287263], [0.208781, 0.347969, 0.487156], [0.072634, 0.787724, -0.497187], [0.128442, 0.21407, 0.299697], [0.011249, -0.647919, 0.692913], [0.979877, 0.299795, -0.380287], [-0.359369, -0.598948, -0.838527], [0.905828, 0.176381, -0.553067], [-0.756337, 0.072772, 0.901881], [0.86715, 0.778584, 0.690018], [0.218836, -0.968607, -0.15605], [-0.589481, 0.350865, -0.708789], [-0.827894, 0.620176, 0.068247], [0.721701, 0.536168, 0.350635], [-0.794777, -0.657962, -0.521147], [-0.703191, -0.505318, -0.307445], [0.277898, -0.203503, -0.684904], [0.435228, 0.72538, -0.984468], [0.890749, 0.817916, 0.745082], [-0.634928, -0.391546, -0.148164], [-0.588223, -0.313706, -0.039188], [-0.130229, -0.883715, 0.362799], [-0.285163, 0.191394, 0.667952], [0.875118, 0.791864, 0.70861], [0.843744, 0.072906, -0.697931], [0.354952, -0.741746, 0.161555], [-0.100735, -0.834558, 0.431619], [-0.561783, -0.936305, 0.689173], [0.171878, -0.380204, -0.932285], [0.714278, -0.809537, -0.333352], [0.899909, 0.833182, 0.766455], [-0.472662, 0.545563, -0.436212], [0.127126, 0.878543, -0.370039], [0.495929, 0.159882, -0.176165], [0.999176, -0.334707, 0.33141], [-0.781047, -0.635078, -0.489109], [0.10209, 0.17015, 0.23821], [-0.016544, -0.69424, 0.628064], [-0.589165, 0.351392, -0.708051], [0.421857, 0.036428, -0.349], [-0.543762, 0.427063, -0.602112], [0.055953, 0.759922, -0.536109], [0.918738, 0.197897, -0.522945], [0.400697, 0.667828, 0.93496], [0.046508, 0.744179, -0.558149], [0.969091, 0.281818, -0.405454], [0.991887, -0.346855, 0.314403], [-0.632585, 0.945692, 0.523969], [0.509287, -0.484522, 0.521669], [-0.212688, -0.35448, -0.496272], [-0.665035, 0.891608, 0.448252], [0.09961, 0.832683, -0.434243], [0.278646, 0.464411, 0.650175], [0.544998, -0.425003, 0.604996], [-0.391194, 0.681343, -0.24612], [0.663295, -0.894508, -0.452312], [-0.085721, -0.809534, 0.466652], [0.179023, 0.965038, -0.248947], [-0.392454, -0.65409, -0.915726], [-0.152244, 0.412926, 0.978096], [-0.98902, 0.351633, -0.307713], [-0.983935, -0.306559, 0.370817], [0.451074, 0.085124, -0.280826], [-0.188999, -0.981666, 0.225668], [0.813779, 0.022965, -0.767849], [-0.064625, 0.558958, -0.817458], [0.488281, -0.519531, 0.472656], [-0.171432, -0.28572, -0.400008]], "target": [-0.799694, -0.643558, 0.978396, 0.325913, 0.364197, -0.220219, 0.203671, -0.987086, 0.375524, -0.288231, -0.58215, -0.178697, 0.118324, 0.210106, 0.250095, 0.15929, 0.122221, 0.73315, -0.523521, 0.345914, 0.840591, -0.005708, 0.433169, 0.680783, 0.460866, 0.276851, -0.559904, -0.131372, 0.533086, 0.798756, -0.067087, -0.160834, -0.004989, 0.202543, -1.022155, -0.65893, -0.027677, -0.39789, 0.25674, -0.526633, 1.088991, 0.07873, 0.353871, 0.691013, -0.103604, -0.889288, 0.174602, -0.190718, 0.841068, -0.787012, -0.658046, -0.333733, 0.187079, 0.076324, -0.345361, 0.072188, 0.168271, -0.197009, 0.560893, 0.695354, 0.047988, -0.570655, -0.900107, -0.846065, 0.398642, 0.236567, -0.048356, -0.426475, 0.208173, -0.292721, 0.056621, -0.443159, 0.074615, -0.232067, -0.529604, 0.107165, 0.524756, -1.098958, -0.204259, -0.550578, 0.23623, 0.674938, -0.255523, 0.040693, 0.262612, -0.251924, 1.151019, 0.1928, 0.252286, 0.268195, -0.534427, 0.265419, 0.394463, 0.495393, -0.107873, 0.478544, -1.00939, -0.495349, 0.613934, 0.402766, -0.098795, 0.25731, -0.59162, 0.104529, -0.44735, -0.220582, -0.32037, -0.402789, -0.21019, -0.46924, -0.701327, 0.826538, 0.604064, -0.027815, -0.235876, 1.022144, -0.486133, -0.907176, 0.118834, 0.839725, -0.237593, -0.43833, -0.424494, -0.179674, -1.050038, 0.418869, -0.136669, -0.157896, -0.98069, 0.139071, 0.466757, 0.442697, -0.786431, 0.206736, 0.160581, -0.620257, 0.153094, 0.610422, -0.742578, -0.596416, -0.019955, -0.672046, 0.279687, 0.136718, -0.046437, 0.820074, 0.979711, -0.185102, -0.279119, 0.056746, 0.595638, 0.016221, -0.608697, 0.563072, 0.065503, 0.316592, 0.822099, 0.300465, 1.147557, 0.927788, 0.677272, -0.035566, 0.009839, 0.1061, 0.134341, 0.57985, 1.147768, -0.105549, 0.645863, 0.061327, -0.289275, -0.376087, 0.107627, 0.473237, -0.368696, 0.291135, 0.55883, 0.287721, 0.18543, 0.119877, -0.78103, 0.498874, 0.562694, -0.402823, -0.47656, 0.169188, -0.334829, -0.127233, 0.163236, -0.013483, 0.552365, 0.027497, 0.13336, 0.238148, -0.179703, 0.516935, 0.979153, 0.871225, 0.305001, -0.273375, -0.077076, 0.219029, 0.573128, -0.138034, -0.245181, 0.657439, 0.864799, -0.303706, 0.231404, 0.495834, -0.402107, 0.489542, -0.299194, -0.406506, 0.149139, -0.091753, -0.427916, 0.263273, 0.848277, -1.033859, 0.22105, -0.482093, -1.107412, -0.30755, -0.368402, 0.301996, 0.046627, 1.103468, 0.339033, -0.127548, 0.110438, 0.12158, -0.841778, -0.29692, 0.555768, 0.104935, 0.911233, -0.679816, 0.173437, -0.388579], "names": ["momentum", "reversal", "noise"], "model": "RIDGE", "trials": 12, "seed": 2}],
    ["feature-contribution", "Feature contribution", "Divide a ridge model's fit on later dates among its features exactly, by refitting every subset. This shows association, not cause. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"features": [[-0.999865, -0.999775, -0.999685], [-0.489805, -0.149676, 0.190454], [0.608116, -0.986474, -0.581064], [0.349668, -0.083887, -0.517442], [0.807734, 0.679557, 0.55138], [0.138139, 0.896898, -0.344343], [0.089855, 0.149758, 0.209662], [-0.61195, 0.980084, 0.572117], [0.577437, -0.370938, 0.680686], [-0.538925, 0.435125, -0.590826], [-0.462713, -0.104522, 0.253669], [0.36234, 0.603899, 0.845459], [0.493378, 0.822297, -0.848784], [-0.1426, -0.904333, 0.333933], [0.551513, 0.919188, -0.713137], [0.070275, 0.117126, 0.163976], [0.259803, -0.233661, -0.727125], [0.970507, 0.950845, 0.931184], [-0.64273, 0.262117, -0.833036], [0.799668, 0.666114, 0.532559], [0.782614, -0.028977, -0.840568], [-0.443695, -0.739492, 0.964712], [0.396986, -0.005023, -0.407032], [0.917992, -0.470013, 0.141982], [0.409206, 0.015343, -0.37852], [0.769199, 0.615331, 0.461464], [-0.011722, 0.647129, -0.694019], [0.147924, -0.420127, -0.988177], [0.441067, 0.068446, -0.304176], [0.764157, -0.059739, -0.883634], [0.617462, 0.362436, 0.10741], [-0.512133, -0.853554, 0.805024], [0.85074, 0.084567, -0.681606], [0.089357, 0.148929, 0.208501], [-0.627421, 0.954298, 0.536017], [-0.261293, 0.897845, 0.056983], [-0.865152, -0.108586, 0.64798], [0.265637, 0.442728, 0.619819], [0.554444, 0.924073, -0.706298], [-0.438221, -0.063701, 0.310819], [0.656908, -0.905154, -0.467215], [-0.406443, -0.677405, -0.948367], [0.597296, 0.995493, -0.60631], [0.069565, -0.550726, 0.828984], [-0.045708, -0.07618, -0.106652], [-0.362921, 0.728465, -0.18015], [-0.570029, -0.283381, 0.003267], [0.151154, 0.91859, -0.313975], [0.341648, -0.76392, 0.130512], [-0.317799, 0.803668, -0.074865], [-0.496197, -0.160328, 0.175541], [0.088059, 0.813432, -0.461195], [0.700182, -0.83303, -0.366243], [0.474849, 0.791415, -0.892019], [-0.56413, 0.393117, -0.649636], [0.884789, 0.141314, -0.60216], [-0.366939, -0.611566, -0.856192], [-0.528092, -0.880154, 0.767784], [0.453335, 0.088892, -0.275551], [0.953833, 0.923055, 0.892276], [0.462348, 0.770579, -0.921189], [-0.016466, 0.639224, -0.705086], [-0.808871, -0.014784, 0.779302], [-0.990911, 0.348482, -0.312126], [-0.265305, -0.442175, -0.619045], [-0.542691, -0.237818, 0.067055], [-0.227216, 0.287973, 0.803162], [0.047143, 0.745239, -0.556666], [-0.349336, -0.582226, -0.815116], [-0.776201, -0.627001, -0.477801], [0.02498, 0.041633, 0.058286], [-0.195511, -0.325852, -0.456193], [0.474095, 0.790159, -0.893778], [-0.955324, -0.258873, 0.437578], [-0.439531, -0.065885, 0.307761], [-0.59978, -0.332967, -0.066154], [-0.003784, -0.672973, 0.657837], [-0.661305, 0.897825, 0.456955], [0.14518, 0.908634, -0.327913], [-0.007608, 0.653987, -0.684419], [0.751278, 0.585463, 0.419649], [0.944826, 0.908043, 0.87126], [-0.318613, 0.135645, 0.589903], [0.223835, -0.293609, -0.811052], [0.733505, -0.777491, -0.288488], [-0.964084, -0.273474, 0.417137], [0.684273, -0.859546, -0.403364], [0.526235, 0.877059, -0.772118], [-0.09458, 0.509033, -0.887353], [0.530086, -0.449856, 0.570201], [-0.206365, 0.989392, 0.185148], [0.558273, 0.930454, -0.697364], [0.37991, -0.033484, -0.446877], [0.63032, -0.2828, 0.804081], [0.187703, 0.979505, -0.228692], [0.622887, -0.295188, 0.786736], [-0.62179, 0.963683, 0.549157], [-0.424419, -0.040698, 0.343023], [0.8885, -0.519166, 0.073167], [0.795338, -0.674437, -0.144212], [-0.249468, 0.250886, 0.75124], [-0.092363, 0.512728, -0.882181], [-0.466891, -0.111485, 0.24392], [0.693175, 0.488625, 0.284075], [0.243816, 0.40636, 0.568905], [-0.744374, -0.573957, -0.40354], [0.299837, 0.499728, 0.699619], [-0.589466, 0.350891, -0.708753], [-0.092731, -0.154551, -0.216372], [-0.207018, -0.34503, -0.483042], [-0.956468, -0.927447, -0.898425], [0.335237, -0.774605, 0.115554], [0.237087, -0.938188, -0.113464], [0.428905, 0.714842, -0.999221], [-0.309945, 0.150091, 0.610127], [0.627416, -0.954306, -0.536028], [0.020824, 0.701373, -0.618078], [-0.811989, -0.019982, 0.772025], [0.464192, -0.559681, 0.416447], [0.988114, -0.353143, 0.305599], [-0.751879, -0.586465, -0.421051], [0.041913, 0.736522, -0.568869], [-0.804924, 0.65846, 0.121844], [-0.491033, 0.514945, -0.479076], [-0.639723, 0.933796, 0.507314], [-0.050499, -0.750831, 0.548837], [0.380881, 0.634802, 0.888723], [-0.481425, 0.530959, -0.456657], [-0.844422, -0.074036, 0.696349], [0.914296, 0.190493, -0.53331], [-0.029372, -0.71562, 0.598133], [0.195307, 0.325512, 0.455717], [-0.317543, 0.804095, -0.074267], [-0.114675, 0.475541, -0.934242], [0.512021, 0.853368, -0.805285], [-0.244231, 0.926281, 0.096794], [0.7146, 0.524334, 0.334068], [0.475186, 0.12531, -0.224566], [-0.298196, 0.836339, -0.029125], [-0.233713, 0.943811, 0.121336], [0.432373, 0.720621, -0.991131], [-0.94355, -0.905916, -0.868282], [-0.082491, 0.529181, -0.859146], [0.060317, 0.100529, 0.14074], [-0.432252, 0.612914, -0.341921], [0.773562, -0.044063, -0.861689], [0.608696, -0.985507, -0.57971], [0.359514, 0.599189, 0.838865], [0.082742, -0.528764, 0.859731], [0.025035, 0.041725, 0.058415], [0.468664, 0.114439, -0.239785], [0.860097, 0.100162, -0.659773], [-0.239131, 0.934781, 0.108694], [0.895473, 0.825788, 0.756104], [-0.61816, -0.3636, -0.109041], [0.786732, 0.644553, 0.502374], [0.333279, -0.777869, 0.110983], [-0.308618, -0.514364, -0.72011], [0.682746, -0.86209, -0.406927], [0.821083, 0.035139, -0.750806], [0.504679, 0.174464, -0.15575], [-0.66275, -0.437916, -0.213082], [0.416105, -0.639825, 0.304245], [-0.188485, -0.980809, 0.226867], [-0.381908, -0.636514, -0.891119], [0.902875, 0.838125, 0.773375], [0.682839, -0.861936, -0.40671], [-0.693625, -0.489374, -0.285124], [0.049646, -0.583924, 0.782506], [0.438821, -0.601966, 0.357248], [0.313555, 0.522592, 0.731629], [-0.371803, 0.046995, 0.465793], [0.694541, 0.490902, 0.287263], [0.208781, 0.347969, 0.487156], [0.072634, 0.787724, -0.497187], [0.128442, 0.21407, 0.299697], [0.011249, -0.647919, 0.692913], [0.979877, 0.299795, -0.380287], [-0.359369, -0.598948, -0.838527], [0.905828, 0.176381, -0.553067], [-0.756337, 0.072772, 0.901881], [0.86715, 0.778584, 0.690018], [0.218836, -0.968607, -0.15605], [-0.589481, 0.350865, -0.708789], [-0.827894, 0.620176, 0.068247], [0.721701, 0.536168, 0.350635], [-0.794777, -0.657962, -0.521147], [-0.703191, -0.505318, -0.307445], [0.277898, -0.203503, -0.684904], [0.435228, 0.72538, -0.984468], [0.890749, 0.817916, 0.745082], [-0.634928, -0.391546, -0.148164], [-0.588223, -0.313706, -0.039188], [-0.130229, -0.883715, 0.362799], [-0.285163, 0.191394, 0.667952], [0.875118, 0.791864, 0.70861], [0.843744, 0.072906, -0.697931], [0.354952, -0.741746, 0.161555], [-0.100735, -0.834558, 0.431619], [-0.561783, -0.936305, 0.689173], [0.171878, -0.380204, -0.932285], [0.714278, -0.809537, -0.333352], [0.899909, 0.833182, 0.766455], [-0.472662, 0.545563, -0.436212], [0.127126, 0.878543, -0.370039], [0.495929, 0.159882, -0.176165], [0.999176, -0.334707, 0.33141], [-0.781047, -0.635078, -0.489109], [0.10209, 0.17015, 0.23821], [-0.016544, -0.69424, 0.628064], [-0.589165, 0.351392, -0.708051], [0.421857, 0.036428, -0.349], [-0.543762, 0.427063, -0.602112], [0.055953, 0.759922, -0.536109], [0.918738, 0.197897, -0.522945], [0.400697, 0.667828, 0.93496], [0.046508, 0.744179, -0.558149], [0.969091, 0.281818, -0.405454], [0.991887, -0.346855, 0.314403], [-0.632585, 0.945692, 0.523969], [0.509287, -0.484522, 0.521669], [-0.212688, -0.35448, -0.496272], [-0.665035, 0.891608, 0.448252], [0.09961, 0.832683, -0.434243], [0.278646, 0.464411, 0.650175], [0.544998, -0.425003, 0.604996], [-0.391194, 0.681343, -0.24612], [0.663295, -0.894508, -0.452312], [-0.085721, -0.809534, 0.466652], [0.179023, 0.965038, -0.248947], [-0.392454, -0.65409, -0.915726], [-0.152244, 0.412926, 0.978096], [-0.98902, 0.351633, -0.307713], [-0.983935, -0.306559, 0.370817], [0.451074, 0.085124, -0.280826], [-0.188999, -0.981666, 0.225668], [0.813779, 0.022965, -0.767849], [-0.064625, 0.558958, -0.817458], [0.488281, -0.519531, 0.472656], [-0.171432, -0.28572, -0.400008]], "target": [-0.799694, -0.643558, 0.978396, 0.325913, 0.364197, -0.220219, 0.203671, -0.987086, 0.375524, -0.288231, -0.58215, -0.178697, 0.118324, 0.210106, 0.250095, 0.15929, 0.122221, 0.73315, -0.523521, 0.345914, 0.840591, -0.005708, 0.433169, 0.680783, 0.460866, 0.276851, -0.559904, -0.131372, 0.533086, 0.798756, -0.067087, -0.160834, -0.004989, 0.202543, -1.022155, -0.65893, -0.027677, -0.39789, 0.25674, -0.526633, 1.088991, 0.07873, 0.353871, 0.691013, -0.103604, -0.889288, 0.174602, -0.190718, 0.841068, -0.787012, -0.658046, -0.333733, 0.187079, 0.076324, -0.345361, 0.072188, 0.168271, -0.197009, 0.560893, 0.695354, 0.047988, -0.570655, -0.900107, -0.846065, 0.398642, 0.236567, -0.048356, -0.426475, 0.208173, -0.292721, 0.056621, -0.443159, 0.074615, -0.232067, -0.529604, 0.107165, 0.524756, -1.098958, -0.204259, -0.550578, 0.23623, 0.674938, -0.255523, 0.040693, 0.262612, -0.251924, 1.151019, 0.1928, 0.252286, 0.268195, -0.534427, 0.265419, 0.394463, 0.495393, -0.107873, 0.478544, -1.00939, -0.495349, 0.613934, 0.402766, -0.098795, 0.25731, -0.59162, 0.104529, -0.44735, -0.220582, -0.32037, -0.402789, -0.21019, -0.46924, -0.701327, 0.826538, 0.604064, -0.027815, -0.235876, 1.022144, -0.486133, -0.907176, 0.118834, 0.839725, -0.237593, -0.43833, -0.424494, -0.179674, -1.050038, 0.418869, -0.136669, -0.157896, -0.98069, 0.139071, 0.466757, 0.442697, -0.786431, 0.206736, 0.160581, -0.620257, 0.153094, 0.610422, -0.742578, -0.596416, -0.019955, -0.672046, 0.279687, 0.136718, -0.046437, 0.820074, 0.979711, -0.185102, -0.279119, 0.056746, 0.595638, 0.016221, -0.608697, 0.563072, 0.065503, 0.316592, 0.822099, 0.300465, 1.147557, 0.927788, 0.677272, -0.035566, 0.009839, 0.1061, 0.134341, 0.57985, 1.147768, -0.105549, 0.645863, 0.061327, -0.289275, -0.376087, 0.107627, 0.473237, -0.368696, 0.291135, 0.55883, 0.287721, 0.18543, 0.119877, -0.78103, 0.498874, 0.562694, -0.402823, -0.47656, 0.169188, -0.334829, -0.127233, 0.163236, -0.013483, 0.552365, 0.027497, 0.13336, 0.238148, -0.179703, 0.516935, 0.979153, 0.871225, 0.305001, -0.273375, -0.077076, 0.219029, 0.573128, -0.138034, -0.245181, 0.657439, 0.864799, -0.303706, 0.231404, 0.495834, -0.402107, 0.489542, -0.299194, -0.406506, 0.149139, -0.091753, -0.427916, 0.263273, 0.848277, -1.033859, 0.22105, -0.482093, -1.107412, -0.30755, -0.368402, 0.301996, 0.046627, 1.103468, 0.339033, -0.127548, 0.110438, 0.12158, -0.841778, -0.29692, 0.555768, 0.104935, 0.911233, -0.679816, 0.173437, -0.388579], "names": ["momentum", "reversal", "noise"]}],
    ["retraining-policy", "Retraining policy", "Compare how often to refit and how much history to keep on the same later dates. The suggestion is the least refitting that is not clearly worse than the best. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"features": [[-0.999865, -0.999775, -0.999685], [-0.489805, -0.149676, 0.190454], [0.608116, -0.986474, -0.581064], [0.349668, -0.083887, -0.517442], [0.807734, 0.679557, 0.55138], [0.138139, 0.896898, -0.344343], [0.089855, 0.149758, 0.209662], [-0.61195, 0.980084, 0.572117], [0.577437, -0.370938, 0.680686], [-0.538925, 0.435125, -0.590826], [-0.462713, -0.104522, 0.253669], [0.36234, 0.603899, 0.845459], [0.493378, 0.822297, -0.848784], [-0.1426, -0.904333, 0.333933], [0.551513, 0.919188, -0.713137], [0.070275, 0.117126, 0.163976], [0.259803, -0.233661, -0.727125], [0.970507, 0.950845, 0.931184], [-0.64273, 0.262117, -0.833036], [0.799668, 0.666114, 0.532559], [0.782614, -0.028977, -0.840568], [-0.443695, -0.739492, 0.964712], [0.396986, -0.005023, -0.407032], [0.917992, -0.470013, 0.141982], [0.409206, 0.015343, -0.37852], [0.769199, 0.615331, 0.461464], [-0.011722, 0.647129, -0.694019], [0.147924, -0.420127, -0.988177], [0.441067, 0.068446, -0.304176], [0.764157, -0.059739, -0.883634], [0.617462, 0.362436, 0.10741], [-0.512133, -0.853554, 0.805024], [0.85074, 0.084567, -0.681606], [0.089357, 0.148929, 0.208501], [-0.627421, 0.954298, 0.536017], [-0.261293, 0.897845, 0.056983], [-0.865152, -0.108586, 0.64798], [0.265637, 0.442728, 0.619819], [0.554444, 0.924073, -0.706298], [-0.438221, -0.063701, 0.310819], [0.656908, -0.905154, -0.467215], [-0.406443, -0.677405, -0.948367], [0.597296, 0.995493, -0.60631], [0.069565, -0.550726, 0.828984], [-0.045708, -0.07618, -0.106652], [-0.362921, 0.728465, -0.18015], [-0.570029, -0.283381, 0.003267], [0.151154, 0.91859, -0.313975], [0.341648, -0.76392, 0.130512], [-0.317799, 0.803668, -0.074865], [-0.496197, -0.160328, 0.175541], [0.088059, 0.813432, -0.461195], [0.700182, -0.83303, -0.366243], [0.474849, 0.791415, -0.892019], [-0.56413, 0.393117, -0.649636], [0.884789, 0.141314, -0.60216], [-0.366939, -0.611566, -0.856192], [-0.528092, -0.880154, 0.767784], [0.453335, 0.088892, -0.275551], [0.953833, 0.923055, 0.892276], [0.462348, 0.770579, -0.921189], [-0.016466, 0.639224, -0.705086], [-0.808871, -0.014784, 0.779302], [-0.990911, 0.348482, -0.312126], [-0.265305, -0.442175, -0.619045], [-0.542691, -0.237818, 0.067055], [-0.227216, 0.287973, 0.803162], [0.047143, 0.745239, -0.556666], [-0.349336, -0.582226, -0.815116], [-0.776201, -0.627001, -0.477801], [0.02498, 0.041633, 0.058286], [-0.195511, -0.325852, -0.456193], [0.474095, 0.790159, -0.893778], [-0.955324, -0.258873, 0.437578], [-0.439531, -0.065885, 0.307761], [-0.59978, -0.332967, -0.066154], [-0.003784, -0.672973, 0.657837], [-0.661305, 0.897825, 0.456955], [0.14518, 0.908634, -0.327913], [-0.007608, 0.653987, -0.684419], [0.751278, 0.585463, 0.419649], [0.944826, 0.908043, 0.87126], [-0.318613, 0.135645, 0.589903], [0.223835, -0.293609, -0.811052], [0.733505, -0.777491, -0.288488], [-0.964084, -0.273474, 0.417137], [0.684273, -0.859546, -0.403364], [0.526235, 0.877059, -0.772118], [-0.09458, 0.509033, -0.887353], [0.530086, -0.449856, 0.570201], [-0.206365, 0.989392, 0.185148], [0.558273, 0.930454, -0.697364], [0.37991, -0.033484, -0.446877], [0.63032, -0.2828, 0.804081], [0.187703, 0.979505, -0.228692], [0.622887, -0.295188, 0.786736], [-0.62179, 0.963683, 0.549157], [-0.424419, -0.040698, 0.343023], [0.8885, -0.519166, 0.073167], [0.795338, -0.674437, -0.144212], [-0.249468, 0.250886, 0.75124], [-0.092363, 0.512728, -0.882181], [-0.466891, -0.111485, 0.24392], [0.693175, 0.488625, 0.284075], [0.243816, 0.40636, 0.568905], [-0.744374, -0.573957, -0.40354], [0.299837, 0.499728, 0.699619], [-0.589466, 0.350891, -0.708753], [-0.092731, -0.154551, -0.216372], [-0.207018, -0.34503, -0.483042], [-0.956468, -0.927447, -0.898425], [0.335237, -0.774605, 0.115554], [0.237087, -0.938188, -0.113464], [0.428905, 0.714842, -0.999221], [-0.309945, 0.150091, 0.610127], [0.627416, -0.954306, -0.536028], [0.020824, 0.701373, -0.618078], [-0.811989, -0.019982, 0.772025], [0.464192, -0.559681, 0.416447], [0.988114, -0.353143, 0.305599], [-0.751879, -0.586465, -0.421051], [0.041913, 0.736522, -0.568869], [-0.804924, 0.65846, 0.121844], [-0.491033, 0.514945, -0.479076], [-0.639723, 0.933796, 0.507314], [-0.050499, -0.750831, 0.548837], [0.380881, 0.634802, 0.888723], [-0.481425, 0.530959, -0.456657], [-0.844422, -0.074036, 0.696349], [0.914296, 0.190493, -0.53331], [-0.029372, -0.71562, 0.598133], [0.195307, 0.325512, 0.455717], [-0.317543, 0.804095, -0.074267], [-0.114675, 0.475541, -0.934242], [0.512021, 0.853368, -0.805285], [-0.244231, 0.926281, 0.096794], [0.7146, 0.524334, 0.334068], [0.475186, 0.12531, -0.224566], [-0.298196, 0.836339, -0.029125], [-0.233713, 0.943811, 0.121336], [0.432373, 0.720621, -0.991131], [-0.94355, -0.905916, -0.868282], [-0.082491, 0.529181, -0.859146], [0.060317, 0.100529, 0.14074], [-0.432252, 0.612914, -0.341921], [0.773562, -0.044063, -0.861689], [0.608696, -0.985507, -0.57971], [0.359514, 0.599189, 0.838865], [0.082742, -0.528764, 0.859731], [0.025035, 0.041725, 0.058415], [0.468664, 0.114439, -0.239785], [0.860097, 0.100162, -0.659773], [-0.239131, 0.934781, 0.108694], [0.895473, 0.825788, 0.756104], [-0.61816, -0.3636, -0.109041], [0.786732, 0.644553, 0.502374], [0.333279, -0.777869, 0.110983], [-0.308618, -0.514364, -0.72011], [0.682746, -0.86209, -0.406927], [0.821083, 0.035139, -0.750806], [0.504679, 0.174464, -0.15575], [-0.66275, -0.437916, -0.213082], [0.416105, -0.639825, 0.304245], [-0.188485, -0.980809, 0.226867], [-0.381908, -0.636514, -0.891119], [0.902875, 0.838125, 0.773375], [0.682839, -0.861936, -0.40671], [-0.693625, -0.489374, -0.285124], [0.049646, -0.583924, 0.782506], [0.438821, -0.601966, 0.357248], [0.313555, 0.522592, 0.731629], [-0.371803, 0.046995, 0.465793], [0.694541, 0.490902, 0.287263], [0.208781, 0.347969, 0.487156], [0.072634, 0.787724, -0.497187], [0.128442, 0.21407, 0.299697], [0.011249, -0.647919, 0.692913], [0.979877, 0.299795, -0.380287], [-0.359369, -0.598948, -0.838527], [0.905828, 0.176381, -0.553067], [-0.756337, 0.072772, 0.901881], [0.86715, 0.778584, 0.690018], [0.218836, -0.968607, -0.15605], [-0.589481, 0.350865, -0.708789], [-0.827894, 0.620176, 0.068247], [0.721701, 0.536168, 0.350635], [-0.794777, -0.657962, -0.521147], [-0.703191, -0.505318, -0.307445], [0.277898, -0.203503, -0.684904], [0.435228, 0.72538, -0.984468], [0.890749, 0.817916, 0.745082], [-0.634928, -0.391546, -0.148164], [-0.588223, -0.313706, -0.039188], [-0.130229, -0.883715, 0.362799], [-0.285163, 0.191394, 0.667952], [0.875118, 0.791864, 0.70861], [0.843744, 0.072906, -0.697931], [0.354952, -0.741746, 0.161555], [-0.100735, -0.834558, 0.431619], [-0.561783, -0.936305, 0.689173], [0.171878, -0.380204, -0.932285], [0.714278, -0.809537, -0.333352], [0.899909, 0.833182, 0.766455], [-0.472662, 0.545563, -0.436212], [0.127126, 0.878543, -0.370039], [0.495929, 0.159882, -0.176165], [0.999176, -0.334707, 0.33141], [-0.781047, -0.635078, -0.489109], [0.10209, 0.17015, 0.23821], [-0.016544, -0.69424, 0.628064], [-0.589165, 0.351392, -0.708051], [0.421857, 0.036428, -0.349], [-0.543762, 0.427063, -0.602112], [0.055953, 0.759922, -0.536109], [0.918738, 0.197897, -0.522945], [0.400697, 0.667828, 0.93496], [0.046508, 0.744179, -0.558149], [0.969091, 0.281818, -0.405454], [0.991887, -0.346855, 0.314403], [-0.632585, 0.945692, 0.523969], [0.509287, -0.484522, 0.521669], [-0.212688, -0.35448, -0.496272], [-0.665035, 0.891608, 0.448252], [0.09961, 0.832683, -0.434243], [0.278646, 0.464411, 0.650175], [0.544998, -0.425003, 0.604996], [-0.391194, 0.681343, -0.24612], [0.663295, -0.894508, -0.452312], [-0.085721, -0.809534, 0.466652], [0.179023, 0.965038, -0.248947], [-0.392454, -0.65409, -0.915726], [-0.152244, 0.412926, 0.978096], [-0.98902, 0.351633, -0.307713], [-0.983935, -0.306559, 0.370817], [0.451074, 0.085124, -0.280826], [-0.188999, -0.981666, 0.225668], [0.813779, 0.022965, -0.767849], [-0.064625, 0.558958, -0.817458], [0.488281, -0.519531, 0.472656], [-0.171432, -0.28572, -0.400008]], "target": [-0.799694, -0.643558, 0.978396, 0.325913, 0.364197, -0.220219, 0.203671, -0.987086, 0.375524, -0.288231, -0.58215, -0.178697, 0.118324, 0.210106, 0.250095, 0.15929, 0.122221, 0.73315, -0.523521, 0.345914, 0.840591, -0.005708, 0.433169, 0.680783, 0.460866, 0.276851, -0.559904, -0.131372, 0.533086, 0.798756, -0.067087, -0.160834, -0.004989, 0.202543, -1.022155, -0.65893, -0.027677, -0.39789, 0.25674, -0.526633, 1.088991, 0.07873, 0.353871, 0.691013, -0.103604, -0.889288, 0.174602, -0.190718, 0.841068, -0.787012, -0.658046, -0.333733, 0.187079, 0.076324, -0.345361, 0.072188, 0.168271, -0.197009, 0.560893, 0.695354, 0.047988, -0.570655, -0.900107, -0.846065, 0.398642, 0.236567, -0.048356, -0.426475, 0.208173, -0.292721, 0.056621, -0.443159, 0.074615, -0.232067, -0.529604, 0.107165, 0.524756, -1.098958, -0.204259, -0.550578, 0.23623, 0.674938, -0.255523, 0.040693, 0.262612, -0.251924, 1.151019, 0.1928, 0.252286, 0.268195, -0.534427, 0.265419, 0.394463, 0.495393, -0.107873, 0.478544, -1.00939, -0.495349, 0.613934, 0.402766, -0.098795, 0.25731, -0.59162, 0.104529, -0.44735, -0.220582, -0.32037, -0.402789, -0.21019, -0.46924, -0.701327, 0.826538, 0.604064, -0.027815, -0.235876, 1.022144, -0.486133, -0.907176, 0.118834, 0.839725, 0.589474, -0.484434, 0.460922, 0.360462, -0.346343, 0.474418, -0.555638, 0.371672, -0.051826, -0.866655, 0.499066, 0.227859, -0.437134, 0.332879, -0.402642, -0.351603, -0.632966, 0.087717, -0.414562, -0.339332, -0.495565, 0.365859, 0.370427, 0.070369, 0.42904, -0.030844, 0.310145, -0.580567, -0.370135, 0.029207, 0.080108, -0.929886, -0.345653, -0.421948, 0.745479, -0.548813, 0.455492, 0.639945, 0.396536, 0.024597, 0.122125, 0.693459, -0.447877, 0.313434, 0.55444, -0.413313, 0.396645, 0.657439, 0.591252, -0.421376, -0.634186, 0.032896, -0.656368, 0.243578, -0.448593, 0.149849, 0.546456, -0.790144, 0.580736, -0.876534, 0.050941, -0.454991, 0.321974, 0.245606, 0.434123, -0.624683, 0.539426, 0.646277, -0.142452, -0.492234, -0.427459, 0.725918, 0.780405, 0.3814, 0.133976, -0.445695, 0.051035, 0.480778, 0.41581, 0.344586, -0.266142, -0.566677, -0.416772, 0.381894, -0.38502, 0.111917, -0.234295, 0.555446, 0.119105, 0.514032, 0.245975, 0.025499, 0.298944, -0.468054, -0.861473, -0.53252, -0.479075, -0.802727, -0.242799, -0.338016, -0.339166, -0.248136, -0.375873, -0.417121, -0.674913, -0.297502, 0.47694, 0.373843, 0.433326, -0.324473, 0.542137, 0.289048, 0.246144, 0.785408, 0.059587, 0.312834, 0.016076, -0.608729, -0.363672, -0.200004], "names": ["momentum", "reversal", "noise"], "windows": [null, 60], "intervals": [5, 20], "replications": 400}],
    ["feature-drift", "Feature drift", "Compare the latest stretch of each feature with every earlier stretch of the same length. Drift in inputs does not prove worse predictions. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"features": [[-0.999865, -0.999775, -0.999685], [-0.489805, -0.149676, 0.190454], [0.608116, -0.986474, -0.581064], [0.349668, -0.083887, -0.517442], [0.807734, 0.679557, 0.55138], [0.138139, 0.896898, -0.344343], [0.089855, 0.149758, 0.209662], [-0.61195, 0.980084, 0.572117], [0.577437, -0.370938, 0.680686], [-0.538925, 0.435125, -0.590826], [-0.462713, -0.104522, 0.253669], [0.36234, 0.603899, 0.845459], [0.493378, 0.822297, -0.848784], [-0.1426, -0.904333, 0.333933], [0.551513, 0.919188, -0.713137], [0.070275, 0.117126, 0.163976], [0.259803, -0.233661, -0.727125], [0.970507, 0.950845, 0.931184], [-0.64273, 0.262117, -0.833036], [0.799668, 0.666114, 0.532559], [0.782614, -0.028977, -0.840568], [-0.443695, -0.739492, 0.964712], [0.396986, -0.005023, -0.407032], [0.917992, -0.470013, 0.141982], [0.409206, 0.015343, -0.37852], [0.769199, 0.615331, 0.461464], [-0.011722, 0.647129, -0.694019], [0.147924, -0.420127, -0.988177], [0.441067, 0.068446, -0.304176], [0.764157, -0.059739, -0.883634], [0.617462, 0.362436, 0.10741], [-0.512133, -0.853554, 0.805024], [0.85074, 0.084567, -0.681606], [0.089357, 0.148929, 0.208501], [-0.627421, 0.954298, 0.536017], [-0.261293, 0.897845, 0.056983], [-0.865152, -0.108586, 0.64798], [0.265637, 0.442728, 0.619819], [0.554444, 0.924073, -0.706298], [-0.438221, -0.063701, 0.310819], [0.656908, -0.905154, -0.467215], [-0.406443, -0.677405, -0.948367], [0.597296, 0.995493, -0.60631], [0.069565, -0.550726, 0.828984], [-0.045708, -0.07618, -0.106652], [-0.362921, 0.728465, -0.18015], [-0.570029, -0.283381, 0.003267], [0.151154, 0.91859, -0.313975], [0.341648, -0.76392, 0.130512], [-0.317799, 0.803668, -0.074865], [-0.496197, -0.160328, 0.175541], [0.088059, 0.813432, -0.461195], [0.700182, -0.83303, -0.366243], [0.474849, 0.791415, -0.892019], [-0.56413, 0.393117, -0.649636], [0.884789, 0.141314, -0.60216], [-0.366939, -0.611566, -0.856192], [-0.528092, -0.880154, 0.767784], [0.453335, 0.088892, -0.275551], [0.953833, 0.923055, 0.892276], [0.462348, 0.770579, -0.921189], [-0.016466, 0.639224, -0.705086], [-0.808871, -0.014784, 0.779302], [-0.990911, 0.348482, -0.312126], [-0.265305, -0.442175, -0.619045], [-0.542691, -0.237818, 0.067055], [-0.227216, 0.287973, 0.803162], [0.047143, 0.745239, -0.556666], [-0.349336, -0.582226, -0.815116], [-0.776201, -0.627001, -0.477801], [0.02498, 0.041633, 0.058286], [-0.195511, -0.325852, -0.456193], [0.474095, 0.790159, -0.893778], [-0.955324, -0.258873, 0.437578], [-0.439531, -0.065885, 0.307761], [-0.59978, -0.332967, -0.066154], [-0.003784, -0.672973, 0.657837], [-0.661305, 0.897825, 0.456955], [0.14518, 0.908634, -0.327913], [-0.007608, 0.653987, -0.684419], [0.751278, 0.585463, 0.419649], [0.944826, 0.908043, 0.87126], [-0.318613, 0.135645, 0.589903], [0.223835, -0.293609, -0.811052], [0.733505, -0.777491, -0.288488], [-0.964084, -0.273474, 0.417137], [0.684273, -0.859546, -0.403364], [0.526235, 0.877059, -0.772118], [-0.09458, 0.509033, -0.887353], [0.530086, -0.449856, 0.570201], [-0.206365, 0.989392, 0.185148], [0.558273, 0.930454, -0.697364], [0.37991, -0.033484, -0.446877], [0.63032, -0.2828, 0.804081], [0.187703, 0.979505, -0.228692], [0.622887, -0.295188, 0.786736], [-0.62179, 0.963683, 0.549157], [-0.424419, -0.040698, 0.343023], [0.8885, -0.519166, 0.073167], [0.795338, -0.674437, -0.144212], [-0.249468, 0.250886, 0.75124], [-0.092363, 0.512728, -0.882181], [-0.466891, -0.111485, 0.24392], [0.693175, 0.488625, 0.284075], [0.243816, 0.40636, 0.568905], [-0.744374, -0.573957, -0.40354], [0.299837, 0.499728, 0.699619], [-0.589466, 0.350891, -0.708753], [-0.092731, -0.154551, -0.216372], [-0.207018, -0.34503, -0.483042], [-0.956468, -0.927447, -0.898425], [0.335237, -0.774605, 0.115554], [0.237087, -0.938188, -0.113464], [0.428905, 0.714842, -0.999221], [-0.309945, 0.150091, 0.610127], [0.627416, -0.954306, -0.536028], [0.020824, 0.701373, -0.618078], [-0.811989, -0.019982, 0.772025], [0.464192, -0.559681, 0.416447], [0.988114, -0.353143, 0.305599], [-0.751879, -0.586465, -0.421051], [0.041913, 0.736522, -0.568869], [-0.804924, 0.65846, 0.121844], [-0.491033, 0.514945, -0.479076], [-0.639723, 0.933796, 0.507314], [-0.050499, -0.750831, 0.548837], [0.380881, 0.634802, 0.888723], [-0.481425, 0.530959, -0.456657], [-0.844422, -0.074036, 0.696349], [0.914296, 0.190493, -0.53331], [-0.029372, -0.71562, 0.598133], [0.195307, 0.325512, 0.455717], [-0.317543, 0.804095, -0.074267], [-0.114675, 0.475541, -0.934242], [0.512021, 0.853368, -0.805285], [-0.244231, 0.926281, 0.096794], [0.7146, 0.524334, 0.334068], [0.475186, 0.12531, -0.224566], [-0.298196, 0.836339, -0.029125], [-0.233713, 0.943811, 0.121336], [0.432373, 0.720621, -0.991131], [-0.94355, -0.905916, -0.868282], [-0.082491, 0.529181, -0.859146], [0.060317, 0.100529, 0.14074], [-0.432252, 0.612914, -0.341921], [0.773562, -0.044063, -0.861689], [0.608696, -0.985507, -0.57971], [0.359514, 0.599189, 0.838865], [0.082742, -0.528764, 0.859731], [0.025035, 0.041725, 0.058415], [0.468664, 0.114439, -0.239785], [0.860097, 0.100162, -0.659773], [-0.239131, 0.934781, 0.108694], [0.895473, 0.825788, 0.756104], [-0.61816, -0.3636, -0.109041], [0.786732, 0.644553, 0.502374], [0.333279, -0.777869, 0.110983], [-0.308618, -0.514364, -0.72011], [0.682746, -0.86209, -0.406927], [0.821083, 0.035139, -0.750806], [0.504679, 0.174464, -0.15575], [-0.66275, -0.437916, -0.213082], [0.416105, -0.639825, 0.304245], [-0.188485, -0.980809, 0.226867], [-0.381908, -0.636514, -0.891119], [0.902875, 0.838125, 0.773375], [0.682839, -0.861936, -0.40671], [-0.693625, -0.489374, -0.285124], [0.049646, -0.583924, 0.782506], [0.438821, -0.601966, 0.357248], [0.313555, 0.522592, 0.731629], [-0.371803, 0.046995, 0.465793], [0.694541, 0.490902, 0.287263], [0.208781, 0.347969, 0.487156], [0.072634, 0.787724, -0.497187], [0.128442, 0.21407, 0.299697], [0.011249, -0.647919, 0.692913], [0.979877, 0.299795, -0.380287], [-0.359369, -0.598948, -0.838527], [0.905828, 0.176381, -0.553067], [-0.756337, 0.072772, 0.901881], [0.86715, 0.778584, 0.690018], [0.218836, -0.968607, -0.15605], [-0.589481, 0.350865, -0.708789], [-0.827894, 0.620176, 0.068247], [0.721701, 0.536168, 0.350635], [-0.794777, -0.657962, -0.521147], [-0.703191, -0.505318, -0.307445], [0.277898, -0.203503, -0.684904], [0.435228, 0.72538, -0.984468], [0.890749, 0.817916, 0.745082], [-0.634928, -0.391546, -0.148164], [-0.588223, -0.313706, -0.039188], [-0.130229, -0.883715, 0.362799], [-0.285163, 0.191394, 0.667952], [0.875118, 0.791864, 0.70861], [0.843744, 0.072906, -0.697931], [0.354952, -0.741746, 0.161555], [-0.100735, -0.834558, 0.431619], [-0.561783, -0.936305, 0.689173], [0.171878, -0.380204, -0.932285], [0.714278, -0.809537, -0.333352], [0.899909, 0.833182, 0.766455], [-0.472662, 0.545563, -0.436212], [0.127126, 0.878543, -0.370039], [0.495929, 0.159882, -0.176165], [0.999176, -0.334707, 0.33141], [-0.781047, -0.635078, -0.489109], [0.10209, 0.17015, 0.23821], [-0.016544, -0.69424, 0.628064], [-0.589165, 0.351392, -0.708051], [0.421857, 0.036428, -0.349], [-0.543762, 0.427063, -0.602112], [0.055953, 0.759922, -0.536109], [0.918738, 0.197897, -0.522945], [0.400697, 0.667828, 0.93496], [0.046508, 0.744179, -0.558149], [0.969091, 0.281818, -0.405454], [0.991887, -0.346855, 0.314403], [-0.632585, 0.945692, 0.523969], [0.509287, -0.484522, 0.521669], [-0.212688, -0.35448, -0.496272], [-0.665035, 0.891608, 0.448252], [0.09961, 0.832683, -0.434243], [0.278646, 0.464411, 0.650175], [0.544998, -0.425003, 1.804996], [-0.391194, 0.681343, 0.95388], [0.663295, -0.894508, 0.747688], [-0.085721, -0.809534, 1.666652], [0.179023, 0.965038, 0.951053], [-0.392454, -0.65409, 0.284274], [-0.152244, 0.412926, 2.178096], [-0.98902, 0.351633, 0.892287], [-0.983935, -0.306559, 1.570817], [0.451074, 0.085124, 0.919174], [-0.188999, -0.981666, 1.425668], [0.813779, 0.022965, 0.432151], [-0.064625, 0.558958, 0.382542], [0.488281, -0.519531, 1.672656], [-0.171432, -0.28572, 0.799992]], "names": ["momentum", "reversal", "volatility"], "recent_periods": 15}],
    ["event-study-panel", "Event study across names", "Average abnormal return around many events, signed by surprise when given. Chance comes from moving whole event dates to other dates. This shows association, not cause. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [[-0.013993, -0.015991, -0.01799, -0.019988, -0.021986, -0.023985], [0.01219, 0.000652, 0.005115, 0.009577, 0.01404, 0.018502], [0.003217, 0.006919, -0.005378, -0.001675, 0.002028, 0.005731], [0.008616, 0.006379, 0.004141, 0.001904, 0.015666, 0.013429], [0.00413, 0.003695, 0.00326, 0.002824, 0.002389, 0.001954], [-0.011576, -0.007159, -0.002743, -0.014326, -0.00991, -0.005493], [0.004613, 0.005751, 0.006889, 0.008027, 0.009165, 0.010303], [-0.003413, -0.007165, 0.005084, 0.001332, -0.002419, -0.00617], [0.010975, 0.004956, 0.014937, 0.008918, 0.018899, 0.012879], [-0.008998, -0.002491, -0.011984, -0.005477, -0.01497, -0.008463], [0.013581, 0.002386, 0.007192, 0.011998, 0.016803, 0.021609], [-0.0094, -0.00881, -0.008221, -0.007631, -0.007041, -0.006452], [-0.002673, -0.000424, 0.001826, 0.004075, -0.009675, -0.007426], [0.011347, 0.006874, 0.002401, 0.013928, 0.009455, 0.004982], [0.000311, 0.003297, 0.006283, -0.006732, -0.003746, -0.00076], [0.003607, 0.004498, 0.005388, 0.006278, 0.007168, 0.008058], [0.004003, 0.000627, -0.002748, 0.009876, 0.0065, 0.003124], [0.012486, 0.014112, 0.015739, 0.017365, 0.018992, 0.020618], [0.013673, 0.006865, 0.016057, 0.009249, 0.018442, 0.011634], [0.003716, 0.003179, 0.002641, 0.002104, 0.001566, 0.001029], [-0.006492, 0.002087, -0.005333, -0.012753, -0.004173, -0.011594], [0.005224, 0.003604, 0.001983, 0.000363, -0.001257, 0.013123], [0.011045, 0.009407, 0.007769, 0.006131, 0.004493, 0.018854], [-0.008876, -0.005248, -0.001621, -0.013993, -0.010365, -0.006737], [0.011673, 0.010189, 0.008706, 0.007222, 0.005739, 0.020256], [0.002152, 0.001229, 0.000305, -0.000618, -0.001542, -0.002465], [0.008732, -0.00075, 0.005768, 0.012286, 0.002804, 0.009323], [-0.00174, -0.006533, 0.004674, -0.000119, -0.004912, -0.009705], [0.013308, 0.012228, 0.011148, 0.010069, 0.008989, 0.007909], [-0.00744, 0.000906, -0.006748, 0.001598, -0.006056, -0.01371], [-0.005637, -0.008482, -0.011328, 0.001827, -0.001019, -0.003864], [0.001711, -0.000776, -0.003263, -0.005751, 0.007762, 0.005275], [-0.002995, -0.009553, -0.00011, -0.006667, 0.002776, -0.003782], [0.004587, 0.005719, 0.006851, 0.007983, 0.009114, 0.010246], [-0.004208, -0.008155, 0.003898, -5e-05, -0.003997, -0.007944], [0.005254, -0.000723, 0.009301, 0.003325, -0.002652, 0.007372], [0.002256, 0.00863, -0.000995, 0.00538, -0.004245, 0.002129], [0.013636, 0.001001, 0.004365, 0.00773, 0.011095, 0.01446], [0.000461, 0.003484, 0.006507, -0.00647, -0.003447, -0.000424], [-0.013162, -0.012046, -0.01093, -0.009814, -0.008698, -0.007583], [0.005721, 0.010042, -0.001637, 0.002684, 0.007005, 0.011325], [0.007136, 0.005988, 0.004839, 0.003691, 0.002543, 0.001395], [0.002661, 0.006227, 0.009793, -0.002642, 0.000924, 0.00449], [-0.005762, 0.004452, -0.001333, -0.007119, -0.012904, -0.00269], [-0.002346, -0.002925, -0.003504, -0.004083, -0.004662, -0.005241], [0.020037, -0.007227, 0.001509, -0.005754, 0.002982, -0.004282], [0.012072, 0.011518, -0.001036, 0.002411, 0.005857, 0.009303], [-0.006907, -0.006326, -0.001745, -0.013164, -0.008582, -0.020001], [0.002871, 0.005865, -0.00314, 0.003854, -0.005152, 0.001842], [0.006353, -0.004339, 0.004969, -0.001723, 0.007584, 0.000892], [0.015862, 0.000243, 0.004625, 0.009006, 0.013388, 0.017769], [0.013854, 0.005636, 0.013418, 0.0052, 0.012982, 0.020764], [0.007943, -0.003188, 0.001681, 0.00655, 0.011419, -0.003712], [-0.003624, -0.00161, 0.000405, 0.00242, -0.011565, -0.013551], [-0.010292, -0.004104, -0.013917, -0.007729, -0.017541, -0.015354], [-0.001248, -0.007374, 0.0025, -0.003626, 0.006248, -0.003878], [0.009164, 0.008516, 0.007868, 0.00722, 0.006572, 0.001924], [0.000891, -0.001798, -0.004487, -0.007176, 0.006135, -0.000555], [0.013938, 0.013013, 0.012089, 0.011165, 0.01024, 0.009316], [0.01163, 0.013045, 0.014461, 0.015876, 0.037291, 0.018706], [-0.004266, -0.00241, -0.000553, 0.001303, 0.007159, -0.010984], [0.008488, -0.001054, 0.005404, 0.011862, 0.006321, 0.008779], [0.005145, -0.003768, 0.00332, 0.010408, 0.005495, 0.008583], [0.005133, 0.000582, -0.00397, 0.007479, 0.006927, -0.001624], [-0.013619, -0.00098, -0.00434, -0.007701, -0.007061, -0.014422], [0.009475, 0.013268, 0.00106, 0.004853, 0.008646, 0.012438], [-0.00233, 0.001458, 0.005247, 0.013035, -0.003176, 0.000613], [0.011753, 0.003017, 0.010281, 0.021545, 0.008809, 0.016072], [0.010067, 0.009643, 0.009218, 0.012793, 0.008368, 0.007943], [-0.002512, -0.001677, -0.000842, 0.003993, 0.000828, 0.001662], [0.001282, 0.001599, 0.001915, 0.006232, 0.002548, 0.002864], [-0.010036, -0.012513, -0.014989, 0.002534, -0.003942, -0.006419], [-0.003663, -0.001658, 0.000347, 0.002352, -0.011642, -0.009637], [-0.002373, 0.002859, -0.027908, -0.002676, 0.002557, -0.00821], [-0.013229, -0.01213, -0.015031, -0.009931, -0.008832, -0.007733], [0.006545, 0.009614, -0.007316, -0.000247, 0.002822, 0.005892], [-0.009528, -0.000242, -0.010957, -0.013671, -0.004386, -0.011101], [-0.005947, -0.010324, -0.0027, -0.003077, -0.007453, -0.01183], [-0.011214, -0.006708, -0.006203, -0.013697, -0.009192, -0.020686], [0.008943, -0.000487, 0.006083, 0.012654, 0.003224, 0.009794], [0.001232, 0.020082, -0.001069, -0.002219, -0.00337, -0.00452], [0.011168, 0.016469, 0.01377, 0.015071, 0.016372, 0.017673], [-0.007022, -0.000391, -0.00176, 0.000871, -0.012499, -0.009868], [0.002157, 0.002325, -0.005506, 0.006663, 0.002831, -0.001], [0.009653, 0.002944, 0.004235, 0.009526, 0.014818, 0.004109], [-0.002823, 0.006299, -0.00858, -0.003458, 0.001663, -0.009215], [0.007126, 0.011793, 0.000461, 0.005128, 0.009796, 0.014463], [0.019013, 0.001679, 0.004345, 0.00701, -0.006324, -0.003658], [0.008478, 0.009947, -0.000584, 0.004884, 0.010353, -0.000179], [0.012544, 0.001926, 0.011307, 0.004688, 0.014069, 0.00745], [0.012073, 0.002793, 0.013512, 0.008231, 0.002951, 0.01367], [0.004658, 0.003729, 0.006801, -0.006128, -0.003056, 1.5e-05], [0.014169, 0.008314, 0.00646, 0.004605, 0.002751, 0.016896], [0.01369, 0.00834, 0.002991, 0.013642, 0.008293, 0.018943], [-0.009031, -0.003987, 0.001057, -0.009899, -0.004854, -0.03581], [0.013308, 0.007865, 0.002421, 0.012978, 0.007534, 0.014091], [-0.003919, -0.007795, 0.004329, 0.000453, -0.003423, -0.011299], [-0.012453, -0.011163, -0.009872, -0.008581, -0.007291, -0.026], [-0.01039, -0.007136, -0.003882, -0.016627, -0.013373, -0.014119], [0.012827, 0.002902, 0.008976, 0.01505, 0.005124, 0.007199], [-0.003473, 3.4e-05, 0.003541, -0.008953, -0.005446, -0.001939], [0.004592, 0.010089, -0.000415, 0.005082, 0.030579, 7.6e-05], [0.013366, 0.002119, 0.006872, 0.011624, 0.020377, 0.02113], [-0.00175, -0.003637, -0.005523, -0.00741, -0.005296, 0.004817], [0.012516, -0.000396, 0.002693, 0.005781, 0.012869, 0.011958], [-0.000878, 0.00036, 0.001598, 0.002836, 0.008074, 0.005312], [-0.012608, -0.01281, -0.013013, -0.013215, -0.009417, -0.013619], [-0.011593, -0.005726, -0.015859, -0.009992, -0.004125, -0.014259], [-0.00476, -0.005935, -0.007109, 0.011716, -0.009459, -0.010633], [-0.010627, -0.013249, 0.000129, 0.001506, -0.005116, -0.007738], [-0.011765, -0.013214, -0.014663, -0.012111, -0.01756, -0.019008], [-0.001458, 0.005455, -0.003632, 0.007281, -0.005806, 0.001107], [-0.006496, -0.000826, -0.011157, -0.001487, 0.000183, -0.010147], [-0.005983, -0.00455, -0.003117, 0.002316, -0.000252, -0.014819], [-0.006577, -0.003837, -0.001096, 0.001645, -0.011614, -0.008874], [0.004207, 0.008155, -0.023898, 4.9e-05, 0.003996, 0.007944], [0.010402, 0.001333, 0.004263, 0.015194, 0.006124, 0.013054], [0.004985, -0.003967, -0.000919, 0.010129, 0.001177, 0.008225], [0.005162, -0.002292, 0.002255, -0.001199, 0.007348, -0.000106], [-0.005277, -0.000761, -0.000245, -0.007728, -0.003212, 0.001304], [-0.001263, -0.00012, -0.002977, 0.002165, 0.003308, 0.004451], [0.011485, 0.002682, 0.00988, 0.017078, 0.008275, 0.015473], [-0.013319, 0.016485, -0.009711, -0.015907, -0.006102, -0.012298], [-0.00654, 0.004574, -0.008313, -0.001199, -0.010085, -0.002972], [-0.004839, -0.004942, 0.002955, -0.001149, -0.005252, -0.009355], [-0.011926, 0.000768, -0.010538, -0.017845, -0.009151, -0.016457], [-0.008448, -0.003624, -0.006799, -0.005975, -0.00515, -0.004326], [-0.006046, 0.005189, -0.007576, -0.000341, -0.009105, -0.00187], [0.00332, -0.006043, 0.000594, 0.007232, -0.002131, 0.004506], [0.020267, -0.005485, 0.004763, -0.00099, -0.006742, 0.003506], [-0.006841, -0.00188, -0.008919, -0.015957, -0.006996, -0.014035], [0.014026, 0.0125, 0.014974, 0.001447, 0.003921, 0.006395], [0.006366, -0.004323, 0.004988, -0.001701, 0.007611, 0.000922], [0.007447, 0.008661, -0.002125, 0.003089, 0.008303, -0.002483], [0.002284, 0.000769, 0.003255, 0.005741, -0.007774, -0.005288], [0.006129, 0.000369, 0.010609, 0.004849, -0.000912, 0.009328], [-0.000651, -0.002266, -0.003881, -0.005496, -0.007111, -0.028726], [-0.01294, -0.001588, -0.006236, -0.010883, -0.015531, -0.024179], [0.003359, -0.003085, 0.006472, 2.8e-05, 0.009584, -0.00086], [0.006669, 0.001042, 0.011415, 0.005788, 0.000161, 0.006534], [-0.005805, -0.004328, -0.002851, -0.001375, 0.000102, -0.018421], [-0.011102, -0.012387, -0.013672, -0.014957, -0.016242, -0.021527], [0.005099, 0.010721, 0.000342, 0.005964, 0.011586, 0.001208], [0.003096, 0.00386, 0.004624, 0.005388, 0.026152, 0.006916], [-0.003522, 0.004336, -0.003806, 0.004052, -9e-05, 0.003768], [-0.006957, 0.001508, -0.006027, -0.013562, -0.001097, -0.012632], [0.003246, 0.006957, -0.005333, -0.001623, 0.006087, 0.005797], [-0.009545, -0.008991, -0.008437, -0.007883, -0.00333, -0.006776], [-0.005086, -0.010705, -0.000323, -0.005942, -0.00756, -0.001179], [0.001285, 0.001602, 0.001919, 0.002236, 0.002554, 0.002871], [-0.013275, -0.002006, -0.006736, 0.008534, -0.016196, -0.020927], [-0.002515, -0.008954, 0.000607, -0.001831, 0.00373, -0.002709], [0.006391, 0.000696, 0.011, 0.009304, -0.000391, 0.009913], [0.008634, 0.00931, 0.009986, 0.014662, 0.011338, 0.012014], [0.005601, 0.008438, 0.011274, 0.002111, 0.000948, 0.003784], [0.003052, 0.002351, 0.001649, 0.004948, 0.000247, -0.000455], [-0.001558, 0.00533, -0.003782, 0.003106, -0.006006, 0.000883], [0.012158, 0.012248, -0.007661, 0.01243, 0.012521, 0.012612], [0.007048, 0.011696, -0.003656, 0.004992, 0.00964, 0.014288], [-0.004518, 0.004549, -0.006384, -0.009317, -0.00025, -0.007182], [-0.011427, 0.000299, -0.007975, -0.008249, -0.012523, -0.016797], [0.003312, 0.005584, 0.003856, 0.010128, -0.0036, -0.001329], [0.002693, -0.005369, -0.001432, -0.005495, 0.002443, 0.01038], [0.008991, 0.003937, -0.001117, 0.009829, 0.004774, 0.01572], [0.008395, 0.027558, 0.00672, 0.005883, 0.005045, 0.004208], [0.009014, 0.013784, 0.010554, 0.011324, 0.012093, 0.012863], [0.007052, 0.015702, 0.000351, 0.005, 0.00965, 0.014299], [0.001727, 0.007608, 0.005489, 0.00737, 0.00925, -0.004869], [-0.006785, 0.007177, -0.002861, -0.008898, 0.001064, -0.004974], [0.003859, 8.5e-05, 0.00431, -0.003465, 0.00476, -0.003015], [-0.011904, -0.011932, -0.011961, -0.011989, -0.012017, -0.012046], [0.010247, -0.007795, -0.005838, -0.003881, -0.001924, -0.015967], [0.00232, -0.003549, -0.005418, -0.007288, -0.009157, 0.004974], [0.014717, 0.013362, 7e-06, 0.002651, 0.005296, 0.00794], [0.017062, 0.004649, 0.012235, 0.003822, 0.011409, 0.018995], [0.010593, 0.00822, 0.009847, 0.011474, 0.013101, 0.014728], [-0.004756, 0.00072, -0.005804, -0.012328, -0.002853, -0.009377], [0.003634, -0.001288, 0.009791, 0.004869, -5.3e-05, 0.011026], [0.009552, 0.009, 0.008448, 0.007896, 0.007344, -0.013208], [-0.000167, -0.006027, 0.004114, -0.001746, -0.007605, -0.001465], [0.007841, -0.000406, 0.007348, -0.000899, 0.006854, 0.010607], [0.00718, 0.007498, 0.007815, 0.008132, 0.008449, 0.004767], [-0.007433, -0.001995, -0.012556, -0.007117, -0.001679, -0.01624], [-0.011593, -0.005727, -0.01586, -0.009994, -0.004127, -0.01826], [0.013501, 0.011015, 0.008528, 0.006041, 0.019555, 0.017068], [-0.000286, -0.001811, -0.003336, -0.004861, 0.013613, -0.007912], [-0.003465, -0.002866, -0.002266, -0.001667, 0.002933, -0.000468], [0.001236, 0.002996, 0.004755, 0.006515, 0.012275, -0.005966], [0.004932, 0.001785, -0.001361, 0.011492, 0.012346, 0.005199], [-0.005658, -0.004145, -0.002633, -0.00112, 0.004393, -0.014094], [0.008392, 0.009008, 0.009624, 0.01024, 0.014856, 0.011473], [0.00474, 0.007365, 0.009989, -0.003387, -0.000763, 0.001862], [0.007138, 0.010354, -0.00243, 0.020785, 0.004001, 0.007217], [0.011982, 0.007665, 0.003349, 0.019033, 0.010717, 0.0064], [-0.005305, -0.00225, 0.000804, -0.008141, -0.009087, -0.006032], [0.007589, 0.008008, 0.008426, 0.012844, 0.009262, 0.00968], [-0.003354, 0.006, -0.000646, -0.003292, 0.002062, -0.004584], [-0.000446, 0.006717, -0.00212, 0.009042, -0.003795, 0.003368], [0.013496, 0.009553, 0.00561, 0.017668, 0.013725, 0.009782], [-0.000838, -0.003954, -0.02707, 0.005814, 0.002698, -0.000418], [-0.00051, -0.005, 0.002511, 0.002021, -0.002468, -0.006958], [0.008666, -0.002286, -0.001239, 0.007809, 0.012856, 0.017904], [0.008862, 0.009594, 0.006326, 0.011059, 0.011791, 0.012523], [-0.005597, 0.00175, -0.010904, 0.000442, -0.008212, -0.000865], [-0.012141, -0.007864, -0.007587, -0.01531, -0.011033, -0.006756], [-0.011876, -0.000261, -0.004645, -0.00903, -0.013415, -0.0178], [-0.004709, 0.019947, 0.004603, -0.00674, -0.002084, 0.002572], [-0.00276, 0.002013, -0.001214, -0.00044, 0.000333, 0.001107], [0.005241, 0.010534, 0.007827, 0.00912, 0.010413, 0.011706], [-0.010183, 0.002941, -0.007935, -0.014811, -0.005687, -0.012564], [-0.011577, -0.001707, -0.015836, -0.009965, -0.004095, -0.014224], [0.012322, 0.014999, 0.009676, 0.008353, 0.007029, 0.021706], [-0.009246, -0.002801, -0.012355, -0.005909, -0.015464, -0.009018], [0.032206, 0.003581, 0.010956, 0.018332, 0.009707, 0.017083], [0.004495, -0.005201, 0.005103, -0.000593, -0.006289, 0.004015], [-0.003431, -0.006355, -0.00528, -0.004204, -0.003129, -0.002053], [0.015721, 0.002976, 0.010232, 0.017488, 0.008744, 0.016], [0.00708, -0.001978, 0.008964, 0.003905, -0.001153, 0.009789], [-0.001083, -0.000519, 0.004045, -0.007391, -0.002828, 0.001736], [-0.004473, -0.008485, 0.003502, -0.000511, -0.004524, -0.008536], [0.007477, 0.000594, 0.009712, 0.00283, 0.011947, -0.014935], [-0.010918, -0.013612, -0.000306, -0.003, -0.005694, -0.012388], [-0.006138, -0.010562, 0.001014, -0.00341, -0.007834, -0.016257], [-0.013553, -0.009625, -0.005697, -0.017768, -0.01384, -0.013911], [-0.013696, -0.014167, -0.014637, -0.015108, -0.015578, -0.020049], [0.00931, 0.00288, 0.01245, 0.00602, 0.01559, 0.00516], [-0.001415, 0.006964, -0.000658, -0.00828, 9.8e-05, -0.007524], [0.006049, 0.010451, -0.001147, 0.003254, 0.027656, 0.012058], [-0.013734, -0.005486, -0.013239, -0.004991, -0.008744, -0.020496], [-0.009477, -0.004543, 0.000392, -0.010674, -0.00174, -0.016805], [0.007854, 0.006883, 0.005912, 0.004941, 0.00797, 0.002999], [0.001518, 0.006256, -0.005005, -0.000267, 0.008471, 0.009209], [0.00523, 0.000703, -0.003825, 0.007648, 0.00712, -0.001408], [-0.003842, 0.001028, -0.010102, -0.005232, -0.000361, -0.011491], [0.013822, 0.012869, 0.011916, 0.030963, 0.01001, 0.009057], [0.008965, 0.003904, -0.001157, 0.013783, 0.004722, 0.015661], [-0.004893, 0.004082, -0.002944, -0.005969, -0.000995, -0.00802], [0.006016, -0.004136, 0.001712, 0.01156, 0.013408, 0.003256], [0.006398, -0.00075, 0.008102, 0.004953, 0.009805, 0.002656], [-0.0088, -0.010972, -0.013143, -0.011315, -0.001486, -0.003658], [-0.005377, 0.003478, -0.003667, -0.010812, -0.001957, -0.009102], [0.008764, 0.0022, -0.008365, 0.00507, 0.014506, 0.007941], [0.009643, 0.003295, 0.008948, 0.0066, 0.016252, 0.009904], [0.012145, 0.013687, 0.01123, 0.016772, 0.018314, 0.019857], [-0.00598, 0.002726, -0.008568, -0.011862, -0.003156, -0.010449], [0.005219, -0.003676, -0.00057, 0.010536, 0.001642, 0.008748], [-0.013361, -0.002113, -0.010864, -0.011616, -0.016367, -0.021118], [-0.005016, -0.010617, -0.000219, -0.00582, -0.011421, -0.001023], [-0.006537, -0.008149, -0.009762, -0.011375, -0.012988, -0.014601], [0.007369, 0.010642, -0.002085, 0.001188, 0.004461, 0.007734], [-0.009757, -0.007801, -0.005845, -0.003889, -0.001934, -0.015978], [-0.01093, -0.006354, -0.001778, -0.013203, -0.008627, -0.020051], [0.007618, -0.000684, 0.007014, -0.001288, 0.00641, 0.014108], [-0.011491, -0.012872, -0.014253, -0.015633, -0.017014, -0.018395], [0.005728, -0.001586, 0.007101, -0.000213, 0.008473, 0.001159], [0.009413, 0.008827, 0.00824, 0.007654, 0.007068, 0.006481], [-0.002502, -0.003119, -0.003737, -0.004354, -0.004971, -0.005589], [-0.005999, -0.010389, 0.001222, -0.003167, -0.007557, -0.011946], [-0.008754, -0.00946, -0.010165, -0.010871, -0.011577, -0.012282], [-0.000218, 0.004092, -0.007598, -0.003288, 0.001022, 0.005332]], "events": [{"period": 45, "asset": 0, "surprise": 0.5}, {"period": 52, "asset": 5, "surprise": -2.0}, {"period": 59, "asset": 4, "surprise": 1.5}, {"period": 66, "asset": 3, "surprise": 1.0}, {"period": 73, "asset": 2, "surprise": -0.5}, {"period": 80, "asset": 1, "surprise": 2.0}, {"period": 87, "asset": 0, "surprise": 1.5}, {"period": 94, "asset": 5, "surprise": -1.0}, {"period": 101, "asset": 4, "surprise": 0.5}, {"period": 108, "asset": 3, "surprise": 2.0}, {"period": 115, "asset": 2, "surprise": -1.5}, {"period": 122, "asset": 1, "surprise": 1.0}, {"period": 129, "asset": 0, "surprise": 0.5}, {"period": 136, "asset": 5, "surprise": -2.0}, {"period": 143, "asset": 4, "surprise": 1.5}, {"period": 150, "asset": 3, "surprise": 1.0}, {"period": 157, "asset": 2, "surprise": -0.5}, {"period": 164, "asset": 1, "surprise": 2.0}, {"period": 171, "asset": 0, "surprise": 1.5}, {"period": 178, "asset": 5, "surprise": -1.0}, {"period": 185, "asset": 4, "surprise": 0.5}, {"period": 192, "asset": 3, "surprise": 2.0}, {"period": 199, "asset": 2, "surprise": -1.5}, {"period": 206, "asset": 1, "surprise": 1.0}, {"period": 213, "asset": 0, "surprise": 0.5}, {"period": 220, "asset": 5, "surprise": -2.0}, {"period": 227, "asset": 4, "surprise": 1.5}, {"period": 234, "asset": 3, "surprise": 1.0}, {"period": 241, "asset": 2, "surprise": -0.5}], "before": 3, "after": 8, "estimation": 40, "replications": 400}],
    ["event-drift", "Post-event drift strategy", "Trade in the direction of each surprise with a market hedge. The holding period is chosen on earlier events and scored on later ones after costs. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [[-0.013993, -0.015991, -0.01799, -0.019988, -0.021986, -0.023985], [0.01219, 0.000652, 0.005115, 0.009577, 0.01404, 0.018502], [0.003217, 0.006919, -0.005378, -0.001675, 0.002028, 0.005731], [0.008616, 0.006379, 0.004141, 0.001904, 0.015666, 0.013429], [0.00413, 0.003695, 0.00326, 0.002824, 0.002389, 0.001954], [-0.011576, -0.007159, -0.002743, -0.014326, -0.00991, -0.005493], [0.004613, 0.005751, 0.006889, 0.008027, 0.009165, 0.010303], [-0.003413, -0.007165, 0.005084, 0.001332, -0.002419, -0.00617], [0.010975, 0.004956, 0.014937, 0.008918, 0.018899, 0.012879], [-0.008998, -0.002491, -0.011984, -0.005477, -0.01497, -0.008463], [0.013581, 0.002386, 0.007192, 0.011998, 0.016803, 0.021609], [-0.0094, -0.00881, -0.008221, -0.007631, -0.007041, -0.006452], [-0.002673, -0.000424, 0.001826, 0.004075, -0.009675, -0.007426], [0.011347, 0.006874, 0.002401, 0.013928, 0.009455, 0.004982], [0.000311, 0.003297, 0.006283, -0.006732, -0.003746, -0.00076], [0.003607, 0.004498, 0.005388, 0.006278, 0.007168, 0.008058], [0.004003, 0.000627, -0.002748, 0.009876, 0.0065, 0.003124], [0.012486, 0.014112, 0.015739, 0.017365, 0.018992, 0.020618], [0.013673, 0.006865, 0.016057, 0.009249, 0.018442, 0.011634], [0.003716, 0.003179, 0.002641, 0.002104, 0.001566, 0.001029], [-0.006492, 0.002087, -0.005333, -0.012753, -0.004173, -0.011594], [0.005224, 0.003604, 0.001983, 0.000363, -0.001257, 0.013123], [0.011045, 0.009407, 0.007769, 0.006131, 0.004493, 0.018854], [-0.008876, -0.005248, -0.001621, -0.013993, -0.010365, -0.006737], [0.011673, 0.010189, 0.008706, 0.007222, 0.005739, 0.020256], [0.002152, 0.001229, 0.000305, -0.000618, -0.001542, -0.002465], [0.008732, -0.00075, 0.005768, 0.012286, 0.002804, 0.009323], [-0.00174, -0.006533, 0.004674, -0.000119, -0.004912, -0.009705], [0.013308, 0.012228, 0.011148, 0.010069, 0.008989, 0.007909], [-0.00744, 0.000906, -0.006748, 0.001598, -0.006056, -0.01371], [-0.005637, -0.008482, -0.011328, 0.001827, -0.001019, -0.003864], [0.001711, -0.000776, -0.003263, -0.005751, 0.007762, 0.005275], [-0.002995, -0.009553, -0.00011, -0.006667, 0.002776, -0.003782], [0.004587, 0.005719, 0.006851, 0.007983, 0.009114, 0.010246], [-0.004208, -0.008155, 0.003898, -5e-05, -0.003997, -0.007944], [0.005254, -0.000723, 0.009301, 0.003325, -0.002652, 0.007372], [0.002256, 0.00863, -0.000995, 0.00538, -0.004245, 0.002129], [0.013636, 0.001001, 0.004365, 0.00773, 0.011095, 0.01446], [0.000461, 0.003484, 0.006507, -0.00647, -0.003447, -0.000424], [-0.013162, -0.012046, -0.01093, -0.009814, -0.008698, -0.007583], [0.005721, 0.010042, -0.001637, 0.002684, 0.007005, 0.011325], [0.007136, 0.005988, 0.004839, 0.003691, 0.002543, 0.001395], [0.002661, 0.006227, 0.009793, -0.002642, 0.000924, 0.00449], [-0.005762, 0.004452, -0.001333, -0.007119, -0.012904, -0.00269], [-0.002346, -0.002925, -0.003504, -0.004083, -0.004662, -0.005241], [0.020037, -0.007227, 0.001509, -0.005754, 0.002982, -0.004282], [0.012072, 0.011518, -0.001036, 0.002411, 0.005857, 0.009303], [-0.006907, -0.006326, -0.001745, -0.013164, -0.008582, -0.020001], [0.002871, 0.005865, -0.00314, 0.003854, -0.005152, 0.001842], [0.006353, -0.004339, 0.004969, -0.001723, 0.007584, 0.000892], [0.015862, 0.000243, 0.004625, 0.009006, 0.013388, 0.017769], [0.013854, 0.005636, 0.013418, 0.0052, 0.012982, 0.020764], [0.007943, -0.003188, 0.001681, 0.00655, 0.011419, -0.003712], [-0.003624, -0.00161, 0.000405, 0.00242, -0.011565, -0.013551], [-0.010292, -0.004104, -0.013917, -0.007729, -0.017541, -0.015354], [-0.001248, -0.007374, 0.0025, -0.003626, 0.006248, -0.003878], [0.009164, 0.008516, 0.007868, 0.00722, 0.006572, 0.001924], [0.000891, -0.001798, -0.004487, -0.007176, 0.006135, -0.000555], [0.013938, 0.013013, 0.012089, 0.011165, 0.01024, 0.009316], [0.01163, 0.013045, 0.014461, 0.015876, 0.037291, 0.018706], [-0.004266, -0.00241, -0.000553, 0.001303, 0.007159, -0.010984], [0.008488, -0.001054, 0.005404, 0.011862, 0.006321, 0.008779], [0.005145, -0.003768, 0.00332, 0.010408, 0.005495, 0.008583], [0.005133, 0.000582, -0.00397, 0.007479, 0.006927, -0.001624], [-0.013619, -0.00098, -0.00434, -0.007701, -0.007061, -0.014422], [0.009475, 0.013268, 0.00106, 0.004853, 0.008646, 0.012438], [-0.00233, 0.001458, 0.005247, 0.013035, -0.003176, 0.000613], [0.011753, 0.003017, 0.010281, 0.021545, 0.008809, 0.016072], [0.010067, 0.009643, 0.009218, 0.012793, 0.008368, 0.007943], [-0.002512, -0.001677, -0.000842, 0.003993, 0.000828, 0.001662], [0.001282, 0.001599, 0.001915, 0.006232, 0.002548, 0.002864], [-0.010036, -0.012513, -0.014989, 0.002534, -0.003942, -0.006419], [-0.003663, -0.001658, 0.000347, 0.002352, -0.011642, -0.009637], [-0.002373, 0.002859, -0.027908, -0.002676, 0.002557, -0.00821], [-0.013229, -0.01213, -0.015031, -0.009931, -0.008832, -0.007733], [0.006545, 0.009614, -0.007316, -0.000247, 0.002822, 0.005892], [-0.009528, -0.000242, -0.010957, -0.013671, -0.004386, -0.011101], [-0.005947, -0.010324, -0.0027, -0.003077, -0.007453, -0.01183], [-0.011214, -0.006708, -0.006203, -0.013697, -0.009192, -0.020686], [0.008943, -0.000487, 0.006083, 0.012654, 0.003224, 0.009794], [0.001232, 0.020082, -0.001069, -0.002219, -0.00337, -0.00452], [0.011168, 0.016469, 0.01377, 0.015071, 0.016372, 0.017673], [-0.007022, -0.000391, -0.00176, 0.000871, -0.012499, -0.009868], [0.002157, 0.002325, -0.005506, 0.006663, 0.002831, -0.001], [0.009653, 0.002944, 0.004235, 0.009526, 0.014818, 0.004109], [-0.002823, 0.006299, -0.00858, -0.003458, 0.001663, -0.009215], [0.007126, 0.011793, 0.000461, 0.005128, 0.009796, 0.014463], [0.019013, 0.001679, 0.004345, 0.00701, -0.006324, -0.003658], [0.008478, 0.009947, -0.000584, 0.004884, 0.010353, -0.000179], [0.012544, 0.001926, 0.011307, 0.004688, 0.014069, 0.00745], [0.012073, 0.002793, 0.013512, 0.008231, 0.002951, 0.01367], [0.004658, 0.003729, 0.006801, -0.006128, -0.003056, 1.5e-05], [0.014169, 0.008314, 0.00646, 0.004605, 0.002751, 0.016896], [0.01369, 0.00834, 0.002991, 0.013642, 0.008293, 0.018943], [-0.009031, -0.003987, 0.001057, -0.009899, -0.004854, -0.03581], [0.013308, 0.007865, 0.002421, 0.012978, 0.007534, 0.014091], [-0.003919, -0.007795, 0.004329, 0.000453, -0.003423, -0.011299], [-0.012453, -0.011163, -0.009872, -0.008581, -0.007291, -0.026], [-0.01039, -0.007136, -0.003882, -0.016627, -0.013373, -0.014119], [0.012827, 0.002902, 0.008976, 0.01505, 0.005124, 0.007199], [-0.003473, 3.4e-05, 0.003541, -0.008953, -0.005446, -0.001939], [0.004592, 0.010089, -0.000415, 0.005082, 0.030579, 7.6e-05], [0.013366, 0.002119, 0.006872, 0.011624, 0.020377, 0.02113], [-0.00175, -0.003637, -0.005523, -0.00741, -0.005296, 0.004817], [0.012516, -0.000396, 0.002693, 0.005781, 0.012869, 0.011958], [-0.000878, 0.00036, 0.001598, 0.002836, 0.008074, 0.005312], [-0.012608, -0.01281, -0.013013, -0.013215, -0.009417, -0.013619], [-0.011593, -0.005726, -0.015859, -0.009992, -0.004125, -0.014259], [-0.00476, -0.005935, -0.007109, 0.011716, -0.009459, -0.010633], [-0.010627, -0.013249, 0.000129, 0.001506, -0.005116, -0.007738], [-0.011765, -0.013214, -0.014663, -0.012111, -0.01756, -0.019008], [-0.001458, 0.005455, -0.003632, 0.007281, -0.005806, 0.001107], [-0.006496, -0.000826, -0.011157, -0.001487, 0.000183, -0.010147], [-0.005983, -0.00455, -0.003117, 0.002316, -0.000252, -0.014819], [-0.006577, -0.003837, -0.001096, 0.001645, -0.011614, -0.008874], [0.004207, 0.008155, -0.023898, 4.9e-05, 0.003996, 0.007944], [0.010402, 0.001333, 0.004263, 0.015194, 0.006124, 0.013054], [0.004985, -0.003967, -0.000919, 0.010129, 0.001177, 0.008225], [0.005162, -0.002292, 0.002255, -0.001199, 0.007348, -0.000106], [-0.005277, -0.000761, -0.000245, -0.007728, -0.003212, 0.001304], [-0.001263, -0.00012, -0.002977, 0.002165, 0.003308, 0.004451], [0.011485, 0.002682, 0.00988, 0.017078, 0.008275, 0.015473], [-0.013319, 0.016485, -0.009711, -0.015907, -0.006102, -0.012298], [-0.00654, 0.004574, -0.008313, -0.001199, -0.010085, -0.002972], [-0.004839, -0.004942, 0.002955, -0.001149, -0.005252, -0.009355], [-0.011926, 0.000768, -0.010538, -0.017845, -0.009151, -0.016457], [-0.008448, -0.003624, -0.006799, -0.005975, -0.00515, -0.004326], [-0.006046, 0.005189, -0.007576, -0.000341, -0.009105, -0.00187], [0.00332, -0.006043, 0.000594, 0.007232, -0.002131, 0.004506], [0.020267, -0.005485, 0.004763, -0.00099, -0.006742, 0.003506], [-0.006841, -0.00188, -0.008919, -0.015957, -0.006996, -0.014035], [0.014026, 0.0125, 0.014974, 0.001447, 0.003921, 0.006395], [0.006366, -0.004323, 0.004988, -0.001701, 0.007611, 0.000922], [0.007447, 0.008661, -0.002125, 0.003089, 0.008303, -0.002483], [0.002284, 0.000769, 0.003255, 0.005741, -0.007774, -0.005288], [0.006129, 0.000369, 0.010609, 0.004849, -0.000912, 0.009328], [-0.000651, -0.002266, -0.003881, -0.005496, -0.007111, -0.028726], [-0.01294, -0.001588, -0.006236, -0.010883, -0.015531, -0.024179], [0.003359, -0.003085, 0.006472, 2.8e-05, 0.009584, -0.00086], [0.006669, 0.001042, 0.011415, 0.005788, 0.000161, 0.006534], [-0.005805, -0.004328, -0.002851, -0.001375, 0.000102, -0.018421], [-0.011102, -0.012387, -0.013672, -0.014957, -0.016242, -0.021527], [0.005099, 0.010721, 0.000342, 0.005964, 0.011586, 0.001208], [0.003096, 0.00386, 0.004624, 0.005388, 0.026152, 0.006916], [-0.003522, 0.004336, -0.003806, 0.004052, -9e-05, 0.003768], [-0.006957, 0.001508, -0.006027, -0.013562, -0.001097, -0.012632], [0.003246, 0.006957, -0.005333, -0.001623, 0.006087, 0.005797], [-0.009545, -0.008991, -0.008437, -0.007883, -0.00333, -0.006776], [-0.005086, -0.010705, -0.000323, -0.005942, -0.00756, -0.001179], [0.001285, 0.001602, 0.001919, 0.002236, 0.002554, 0.002871], [-0.013275, -0.002006, -0.006736, 0.008534, -0.016196, -0.020927], [-0.002515, -0.008954, 0.000607, -0.001831, 0.00373, -0.002709], [0.006391, 0.000696, 0.011, 0.009304, -0.000391, 0.009913], [0.008634, 0.00931, 0.009986, 0.014662, 0.011338, 0.012014], [0.005601, 0.008438, 0.011274, 0.002111, 0.000948, 0.003784], [0.003052, 0.002351, 0.001649, 0.004948, 0.000247, -0.000455], [-0.001558, 0.00533, -0.003782, 0.003106, -0.006006, 0.000883], [0.012158, 0.012248, -0.007661, 0.01243, 0.012521, 0.012612], [0.007048, 0.011696, -0.003656, 0.004992, 0.00964, 0.014288], [-0.004518, 0.004549, -0.006384, -0.009317, -0.00025, -0.007182], [-0.011427, 0.000299, -0.007975, -0.008249, -0.012523, -0.016797], [0.003312, 0.005584, 0.003856, 0.010128, -0.0036, -0.001329], [0.002693, -0.005369, -0.001432, -0.005495, 0.002443, 0.01038], [0.008991, 0.003937, -0.001117, 0.009829, 0.004774, 0.01572], [0.008395, 0.027558, 0.00672, 0.005883, 0.005045, 0.004208], [0.009014, 0.013784, 0.010554, 0.011324, 0.012093, 0.012863], [0.007052, 0.015702, 0.000351, 0.005, 0.00965, 0.014299], [0.001727, 0.007608, 0.005489, 0.00737, 0.00925, -0.004869], [-0.006785, 0.007177, -0.002861, -0.008898, 0.001064, -0.004974], [0.003859, 8.5e-05, 0.00431, -0.003465, 0.00476, -0.003015], [-0.011904, -0.011932, -0.011961, -0.011989, -0.012017, -0.012046], [0.010247, -0.007795, -0.005838, -0.003881, -0.001924, -0.015967], [0.00232, -0.003549, -0.005418, -0.007288, -0.009157, 0.004974], [0.014717, 0.013362, 7e-06, 0.002651, 0.005296, 0.00794], [0.017062, 0.004649, 0.012235, 0.003822, 0.011409, 0.018995], [0.010593, 0.00822, 0.009847, 0.011474, 0.013101, 0.014728], [-0.004756, 0.00072, -0.005804, -0.012328, -0.002853, -0.009377], [0.003634, -0.001288, 0.009791, 0.004869, -5.3e-05, 0.011026], [0.009552, 0.009, 0.008448, 0.007896, 0.007344, -0.013208], [-0.000167, -0.006027, 0.004114, -0.001746, -0.007605, -0.001465], [0.007841, -0.000406, 0.007348, -0.000899, 0.006854, 0.010607], [0.00718, 0.007498, 0.007815, 0.008132, 0.008449, 0.004767], [-0.007433, -0.001995, -0.012556, -0.007117, -0.001679, -0.01624], [-0.011593, -0.005727, -0.01586, -0.009994, -0.004127, -0.01826], [0.013501, 0.011015, 0.008528, 0.006041, 0.019555, 0.017068], [-0.000286, -0.001811, -0.003336, -0.004861, 0.013613, -0.007912], [-0.003465, -0.002866, -0.002266, -0.001667, 0.002933, -0.000468], [0.001236, 0.002996, 0.004755, 0.006515, 0.012275, -0.005966], [0.004932, 0.001785, -0.001361, 0.011492, 0.012346, 0.005199], [-0.005658, -0.004145, -0.002633, -0.00112, 0.004393, -0.014094], [0.008392, 0.009008, 0.009624, 0.01024, 0.014856, 0.011473], [0.00474, 0.007365, 0.009989, -0.003387, -0.000763, 0.001862], [0.007138, 0.010354, -0.00243, 0.020785, 0.004001, 0.007217], [0.011982, 0.007665, 0.003349, 0.019033, 0.010717, 0.0064], [-0.005305, -0.00225, 0.000804, -0.008141, -0.009087, -0.006032], [0.007589, 0.008008, 0.008426, 0.012844, 0.009262, 0.00968], [-0.003354, 0.006, -0.000646, -0.003292, 0.002062, -0.004584], [-0.000446, 0.006717, -0.00212, 0.009042, -0.003795, 0.003368], [0.013496, 0.009553, 0.00561, 0.017668, 0.013725, 0.009782], [-0.000838, -0.003954, -0.02707, 0.005814, 0.002698, -0.000418], [-0.00051, -0.005, 0.002511, 0.002021, -0.002468, -0.006958], [0.008666, -0.002286, -0.001239, 0.007809, 0.012856, 0.017904], [0.008862, 0.009594, 0.006326, 0.011059, 0.011791, 0.012523], [-0.005597, 0.00175, -0.010904, 0.000442, -0.008212, -0.000865], [-0.012141, -0.007864, -0.007587, -0.01531, -0.011033, -0.006756], [-0.011876, -0.000261, -0.004645, -0.00903, -0.013415, -0.0178], [-0.004709, 0.019947, 0.004603, -0.00674, -0.002084, 0.002572], [-0.00276, 0.002013, -0.001214, -0.00044, 0.000333, 0.001107], [0.005241, 0.010534, 0.007827, 0.00912, 0.010413, 0.011706], [-0.010183, 0.002941, -0.007935, -0.014811, -0.005687, -0.012564], [-0.011577, -0.001707, -0.015836, -0.009965, -0.004095, -0.014224], [0.012322, 0.014999, 0.009676, 0.008353, 0.007029, 0.021706], [-0.009246, -0.002801, -0.012355, -0.005909, -0.015464, -0.009018], [0.032206, 0.003581, 0.010956, 0.018332, 0.009707, 0.017083], [0.004495, -0.005201, 0.005103, -0.000593, -0.006289, 0.004015], [-0.003431, -0.006355, -0.00528, -0.004204, -0.003129, -0.002053], [0.015721, 0.002976, 0.010232, 0.017488, 0.008744, 0.016], [0.00708, -0.001978, 0.008964, 0.003905, -0.001153, 0.009789], [-0.001083, -0.000519, 0.004045, -0.007391, -0.002828, 0.001736], [-0.004473, -0.008485, 0.003502, -0.000511, -0.004524, -0.008536], [0.007477, 0.000594, 0.009712, 0.00283, 0.011947, -0.014935], [-0.010918, -0.013612, -0.000306, -0.003, -0.005694, -0.012388], [-0.006138, -0.010562, 0.001014, -0.00341, -0.007834, -0.016257], [-0.013553, -0.009625, -0.005697, -0.017768, -0.01384, -0.013911], [-0.013696, -0.014167, -0.014637, -0.015108, -0.015578, -0.020049], [0.00931, 0.00288, 0.01245, 0.00602, 0.01559, 0.00516], [-0.001415, 0.006964, -0.000658, -0.00828, 9.8e-05, -0.007524], [0.006049, 0.010451, -0.001147, 0.003254, 0.027656, 0.012058], [-0.013734, -0.005486, -0.013239, -0.004991, -0.008744, -0.020496], [-0.009477, -0.004543, 0.000392, -0.010674, -0.00174, -0.016805], [0.007854, 0.006883, 0.005912, 0.004941, 0.00797, 0.002999], [0.001518, 0.006256, -0.005005, -0.000267, 0.008471, 0.009209], [0.00523, 0.000703, -0.003825, 0.007648, 0.00712, -0.001408], [-0.003842, 0.001028, -0.010102, -0.005232, -0.000361, -0.011491], [0.013822, 0.012869, 0.011916, 0.030963, 0.01001, 0.009057], [0.008965, 0.003904, -0.001157, 0.013783, 0.004722, 0.015661], [-0.004893, 0.004082, -0.002944, -0.005969, -0.000995, -0.00802], [0.006016, -0.004136, 0.001712, 0.01156, 0.013408, 0.003256], [0.006398, -0.00075, 0.008102, 0.004953, 0.009805, 0.002656], [-0.0088, -0.010972, -0.013143, -0.011315, -0.001486, -0.003658], [-0.005377, 0.003478, -0.003667, -0.010812, -0.001957, -0.009102], [0.008764, 0.0022, -0.008365, 0.00507, 0.014506, 0.007941], [0.009643, 0.003295, 0.008948, 0.0066, 0.016252, 0.009904], [0.012145, 0.013687, 0.01123, 0.016772, 0.018314, 0.019857], [-0.00598, 0.002726, -0.008568, -0.011862, -0.003156, -0.010449], [0.005219, -0.003676, -0.00057, 0.010536, 0.001642, 0.008748], [-0.013361, -0.002113, -0.010864, -0.011616, -0.016367, -0.021118], [-0.005016, -0.010617, -0.000219, -0.00582, -0.011421, -0.001023], [-0.006537, -0.008149, -0.009762, -0.011375, -0.012988, -0.014601], [0.007369, 0.010642, -0.002085, 0.001188, 0.004461, 0.007734], [-0.009757, -0.007801, -0.005845, -0.003889, -0.001934, -0.015978], [-0.01093, -0.006354, -0.001778, -0.013203, -0.008627, -0.020051], [0.007618, -0.000684, 0.007014, -0.001288, 0.00641, 0.014108], [-0.011491, -0.012872, -0.014253, -0.015633, -0.017014, -0.018395], [0.005728, -0.001586, 0.007101, -0.000213, 0.008473, 0.001159], [0.009413, 0.008827, 0.00824, 0.007654, 0.007068, 0.006481], [-0.002502, -0.003119, -0.003737, -0.004354, -0.004971, -0.005589], [-0.005999, -0.010389, 0.001222, -0.003167, -0.007557, -0.011946], [-0.008754, -0.00946, -0.010165, -0.010871, -0.011577, -0.012282], [-0.000218, 0.004092, -0.007598, -0.003288, 0.001022, 0.005332]], "events": [{"period": 45, "asset": 0, "surprise": 0.5}, {"period": 52, "asset": 5, "surprise": -2.0}, {"period": 59, "asset": 4, "surprise": 1.5}, {"period": 66, "asset": 3, "surprise": 1.0}, {"period": 73, "asset": 2, "surprise": -0.5}, {"period": 80, "asset": 1, "surprise": 2.0}, {"period": 87, "asset": 0, "surprise": 1.5}, {"period": 94, "asset": 5, "surprise": -1.0}, {"period": 101, "asset": 4, "surprise": 0.5}, {"period": 108, "asset": 3, "surprise": 2.0}, {"period": 115, "asset": 2, "surprise": -1.5}, {"period": 122, "asset": 1, "surprise": 1.0}, {"period": 129, "asset": 0, "surprise": 0.5}, {"period": 136, "asset": 5, "surprise": -2.0}, {"period": 143, "asset": 4, "surprise": 1.5}, {"period": 150, "asset": 3, "surprise": 1.0}, {"period": 157, "asset": 2, "surprise": -0.5}, {"period": 164, "asset": 1, "surprise": 2.0}, {"period": 171, "asset": 0, "surprise": 1.5}, {"period": 178, "asset": 5, "surprise": -1.0}, {"period": 185, "asset": 4, "surprise": 0.5}, {"period": 192, "asset": 3, "surprise": 2.0}, {"period": 199, "asset": 2, "surprise": -1.5}, {"period": 206, "asset": 1, "surprise": 1.0}, {"period": 213, "asset": 0, "surprise": 0.5}, {"period": 220, "asset": 5, "surprise": -2.0}, {"period": 227, "asset": 4, "surprise": 1.5}, {"period": 234, "asset": 3, "surprise": 1.0}, {"period": 241, "asset": 2, "surprise": -0.5}], "holds": [1, 5, 10], "estimation": 40, "replications": 400}],
    ["cointegrated-basket", "Cointegrated basket", "Fit the most mean-reverting basket of 2 to 8 names on earlier dates and trade it unchanged on later ones. Trying many baskets raises the chance of a false find. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [[-0.009994, -0.009992, -0.017986], [-0.007892, -0.001089, -0.001441], [0.006352, -0.00554, -4.1e-05], [0.001819, -0.006852, 0.005342], [0.001668, -0.000895, -0.001725], [-0.000681, -0.005505, -0.001481], [0.003894, 0.005092, 0.00875], [-0.006518, 0.005323, -0.000537], [-0.001644, -0.000612, 0.005852], [0.003313, 0.002794, -0.004908], [-0.006718, 0.000446, -0.000709], [-0.004299, 0.000533, -0.000684], [0.00138, 0.007958, -0.003673], [0.000487, 0.005253, 0.00089], [0.003899, -0.008748, -0.006272], [0.003045, 0.003982, 0.00786], [-0.002075, 0.008056, 0.005621], [0.008722, 0.008329, 0.01477], [-0.001185, -0.003088, 0.001434], [0.001319, -0.001352, -0.0039], [0.007247, -0.008985, 0.000299], [0.000773, -0.005143, -0.009991], [0.003869, -0.004171, -0.006858], [-0.00022, -0.00798, -0.004738], [0.004399, -0.003478, -0.004526], [-1e-06, -0.003079, -0.003539], [-0.007175, 0.006002, -0.004519], [-0.006923, 0.001716, -0.003191], [0.00578, -0.001673, 0.000407], [0.006447, 0.009969, 0.012511], [-0.006577, 0.008323, 0.007765], [-0.002192, -0.009021, 0.001686], [-0.009801, -0.005125, -0.001546], [0.003872, 0.005064, 0.008254], [-0.007188, 0.004446, -0.00247], [-0.004656, -0.001473, -0.012114], [0.009177, 0.004308, 0.000455], [-0.008489, -0.004947, -0.008103], [0.004026, -0.008582, -0.004822], [-0.005656, 0.001834, 0.004298], [0.008466, -0.002775, 0.004943], [0.002387, -0.003032, -0.004416], [0.005883, -0.006153, -0.000759], [0.009681, -0.002725, -0.002457], [-0.001981, -0.00259, -0.002504], [-0.00906, -0.007232, -0.003071], [0.008632, -0.005635, 0.000653], [-0.000117, -0.004768, 0.001379], [0.008138, 0.006027, 0.003982], [-0.007105, -0.004675, 0.000729], [-0.008169, -0.001451, -0.002889], [-0.002851, -0.008343, -0.006362], [-0.009659, -0.000323, -0.001294], [0.000577, 0.006908, -0.004532], [0.002221, 0.001366, -0.004548], [-0.008326, -0.003195, 0.003595], [0.004099, -0.000793, -0.000483], [-0.002884, -0.009925, -0.000385], [0.006311, -0.000978, -0.001158], [0.007999, 0.007384, 0.013799], [3.5e-05, 0.0062, 0.010074], [-0.00738, 0.005734, -0.008504], [-0.008384, 0.007497, -0.004454], [-0.002939, 0.003848, -0.001511], [0.008503, 0.004966, 0.009828], [0.009817, -0.004086, 0.002107], [0.003487, -0.006209, -0.002021], [-0.004624, 0.009338, -0.000303], [0.004862, 0.000204, 0.001517], [-0.000302, 0.002682, 0.005365], [0.001082, 0.001416, 0.002724], [-0.008472, 0.008921, 0.006307], [0.000544, 0.006865, -0.005198], [0.005269, -0.000802, 0.007576], [-0.005713, 0.00176, 0.002031], [0.007343, -0.007321, -0.004702], [0.006503, -0.006881, 0.004668], [-0.008657, 0.002526, -0.005584], [-0.000376, -0.005106, -0.001353], [-0.006996, 0.006236, -0.006942], [-0.000778, -0.004094, -0.006897], [0.007609, 0.006873, 0.013256], [-0.000473, 0.008612, -0.001499], [-0.003634, 0.006017, 0.002609], [-0.008215, 0.001565, 0.00237], [0.00489, -0.001298, 0.005959], [0.009652, -0.001225, 0.005936], [0.002804, 0.00982, -0.000232], [0.009235, 0.001307, 0.010921], [-0.003696, -0.003295, 0.000957], [-0.002276, 0.001639, -0.007181], [0.004192, -0.008365, -0.006511], [0.003129, -0.005138, -0.008469], [0.000647, 0.002385, -0.002808], [0.001467, -0.002697, 0.005284], [0.000325, 0.001964, -0.003793], [-0.006944, 0.004765, 0.000984], [-0.005058, 0.002616, 0.005208], [-0.001498, -0.009652, -0.008256], [-0.005535, 0.005069, -0.007232], [0.002523, -0.00747, -0.002693], [0.009331, 0.001433, 0.013156], [-0.006899, 0.000209, 0.000287], [-0.003296, -0.007387, -0.012811], [-0.009435, -0.006184, -0.010259], [0.001077, 0.004485, 0.009297], [-0.007007, -0.003009, -0.00523], [0.001123, -7e-05, 0.008614], [-0.004018, -0.005255, -0.009928], [-0.008971, 0.008269, 0.005361], [-0.008114, -0.007533, -0.014274], [0.00786, 0.005663, 0.002725], [0.003607, 0.000102, 0.00945], [-0.001414, 0.004305, 0.006954], [-9.8e-05, 0.009103, -0.001583], [0.007188, -0.004446, 0.001024], [-0.005764, 0.007847, -0.003321], [-0.00852, 0.007321, -0.003836], [-0.006552, -0.007029, -0.003549], [0.002818, -0.004007, 0.00204], [0.000752, 0.00406, 0.007152], [-0.00485, 0.009042, -0.001651], [0.00512, -0.005612, 0.006996], [0.005389, 0.005508, 0.000841], [-0.007721, 0.003749, -0.002769], [0.004478, -0.009528, -3e-06], [-0.003495, 0.001583, 0.001711], [0.005805, 0.006053, 0.001839], [-0.009925, 0.005483, -0.00809], [-0.007047, -0.001523, -0.010832], [0.005394, -0.008331, 0.003821], [0.008463, -0.008933, -0.005688], [-0.007094, -0.004661, 0.000836], [0.008364, 0.000168, 0.009585], [0.002188, 0.009015, -0.000792], [-0.003917, -0.000506, -0.008629], [-0.002367, -0.006173, -0.009144], [0.007258, 0.000261, 0.003486], [-0.006255, -0.003564, 0.003673], [-0.003461, 9e-05, -0.007123], [-0.001264, 0.004501, 0.009412], [-0.007554, -0.006801, -0.0116], [0.009759, 0.001992, 0.013743], [0.002614, 0.003418, 0.006272], [0.007936, 0.008839, 0.007532], [0.006854, -0.009498, 0.000379], [0.006377, -0.005507, -0.001139], [-0.004421, 0.000372, 1.2e-05], [-0.009748, -0.001978, -0.012821], [0.001085, 0.001419, 0.00308], [0.006975, -0.000109, 0.000798], [-0.009396, -0.004594, -6.9e-05], [-0.003696, -0.000217, -0.009097], [0.005471, 0.004077, 0.008191], [0.006546, -0.008362, -0.005361], [0.000758, -0.002085, -0.002601], [0.007775, 0.005552, 0.003376], [0.006627, 0.002512, 0.006585], [0.009586, -0.001311, 0.00808], [0.008914, -0.006805, 0.006081], [0.008536, 0.001932, 0.004142], [0.004614, 0.009111, 0.000118], [-0.008635, -0.009754, -0.008265], [-0.001501, 0.002652, -0.0026], [0.003451, -0.001641, -0.000928], [0.005791, 0.004496, 0.010015], [0.00959, -0.001306, 0.0078], [0.003276, 0.007361, 0.013354], [0.008818, -0.003853, 0.009638], [-0.007651, -0.008467, -0.008925], [-0.006413, -0.002232, -0.006072], [-0.002778, 0.005598, 0.007865], [-0.003237, -0.007309, -0.015092], [0.009047, -0.008169, -0.005852], [-0.003519, -0.009217, -0.007947], [0.005566, 0.007278, 0.013241], [0.007154, -0.006029, 0.005754], [-0.004205, 0.002193, -0.006183], [0.004427, -0.000364, -0.00089], [-0.007414, -0.002003, -0.012422], [-0.006108, -0.009526, -0.007923], [0.004243, 0.002472, 0.005524], [0.002816, -0.000933, 0.007269], [0.001123, -7.1e-05, 0.007616], [0.004125, -0.006914, 0.003219], [-0.00206, -0.00577, -0.012148], [-0.001107, 0.001629, 0.001762], [0.002862, 0.006819, 0.010757], [-0.001291, 0.009081, 0.005299], [-0.00114, 0.004663, 0.005593], [0.005266, 0.003809, 0.004207], [0.00582, -0.009313, -0.009995], [0.007844, -0.006666, -0.004056], [0.001023, 0.005954, 0.001412], [0.000976, -0.009493, -0.00854], [0.004588, 0.002923, 0.005571], [0.009896, -0.005521, 0.007474], [0.008715, 0.006781, 0.003476], [0.002302, 0.007625, 0.004911], [-0.004344, 0.008166, 0.005173], [-0.005885, 0.003073, -0.004128], [-0.009048, 0.000476, -0.000451], [0.005663, 0.004328, 0.006994], [0.006185, 0.006549, 0.002522], [-0.001158, -0.00613, -0.003189], [0.008157, 0.001436, 0.002535], [0.003298, -0.00338, 0.002201], [-0.000512, 0.002407, 0.003323], [0.004424, 0.005785, 0.009202], [0.00595, -0.007604, 0.001978], [0.001136, -5.3e-05, 0.005914], [0.004947, -0.002761, -0.007116], [0.003104, 0.00252, -0.00509], [-0.004242, 0.009837, -0.0002], [-0.006855, -0.001272, -0.010897], [-0.002636, 0.002706, 0.005312], [-0.004651, 0.009302, -0.000468], [-0.004673, 0.001582, -0.005176], [0.002982, -0.003793, 0.002997], [-0.007412, 0.004154, -0.001043], [-0.004598, -0.004474, 0.000484], [-0.009216, 0.007948, 0.004385], [-0.008818, 0.002315, -0.005904], [-0.00235, -0.007689, -0.005865], [-0.007925, -0.00421, -0.008382], [-0.00305, -0.00245, 0.003445], [0.009715, -0.008834, 0.000939], [0.008743, -0.002413, 0.003683], [0.002952, 0.008476, 0.005537], [0.001091, -0.003189, 0.001548], [0.002994, -0.002239, -0.005037], [0.006736, -0.001961, 0.004623], [-0.002858, 0.003956, -0.002614], [0.004029, -0.002423, 0.003705], [0.006213, -0.001106, -0.002272], [-0.001523, 0.002623, -0.003983], [0.008597, -0.007219, 0.004977], [-0.009467, 0.003005, 0.003908], [-0.005508, -0.005664, -0.003504], [-0.007429, -0.009714, -0.002894], [0.008188, -0.007754, 0.001149], [-0.003511, -0.003052, -0.000168], [-0.002769, -0.002082, 0.001088], [0.008434, 0.007952, 0.010741], [0.007679, -0.00842, -0.00155], [-0.008322, 0.007579, -0.007775], [0.006903, -0.000204, -0.002373], [-0.009689, -0.001901, -0.014058], [-0.005518, -0.007216, -0.013437], [0.008039, -0.00641, -0.001652], [-0.002782, 0.005592, 0.010041], [-0.000136, -0.004793, -0.000645], [-0.006296, -0.009772, -0.009999], [-0.007882, -0.00723, -0.013541], [-0.006074, -0.006404, -0.003058], [0.00431, -0.000518, -0.000491], [-0.002112, -0.002762, -0.00459], [-0.008701, 0.002468, -0.004034], [-0.005572, -0.004209, -0.006935], [0.005271, -0.003877, 0.003021], [0.007962, -0.00805, 0.003847], [-0.0052, -0.005261, -0.001312], [-0.004117, 0.006924, -0.005077], [0.009962, 0.006873, 0.013217], [0.009311, -0.003209, -0.004708], [-0.008419, 0.007452, -0.003193], [-0.005118, -0.00977, 0.000266], [0.003783, 0.000331, 0.009172], [-0.003451, -0.009128, -0.0087], [-0.002612, -0.008031, -0.006389], [-0.001072, -0.004479, -0.008036], [-0.007458, 0.004094, -0.001313], [0.000631, -0.000713, 0.007269], [0.00704, -0.001563, 0.005369], [-0.002237, 0.001689, -0.006424], [-0.003931, -0.006678, -0.003897], [0.005599, 0.002707, -0.003199], [-0.006989, -0.009139, 0.000506], [-0.001719, -0.005324, -0.009767], [0.004047, -0.007015, 0.004872], [0.001855, 0.008579, -0.00179], [-0.009919, -0.009895, -0.017322], [0.000655, -0.002221, -0.002107], [0.002748, 0.000517, 0.002955], [0.00137, -0.0059, -0.00029], [-0.006925, -0.007517, -0.004164], [-0.004485, 0.007981, 0.005968], [0.000113, -0.007545, -0.0046], [0.00126, 0.00011, 0.00866], [-0.005548, 0.009668, 0.007033], [-0.001248, -0.007786, 0.001044], [0.005027, -0.007273, -0.006289], [0.009284, 0.00291, 0.004221], [0.005003, -0.002688, -0.005442], [0.000278, 0.009594, -4.4e-05], [-0.003802, 0.002721, -0.00339], [0.003071, -0.008292, 0.003003], [0.009051, -0.006625, 0.005592], [-0.006624, -0.008662, -0.016095], [0.005603, -0.000365, 0.008501], [0.003273, -0.006489, -0.003025], [0.006944, 0.002927, 0.005561], [-0.00696, -0.002948, -0.00591], [-0.003652, 0.009071, 0.006996], [-0.005676, 0.006424, 0.001651], [-0.009241, 0.000224, -0.001437], [0.004114, 0.000765, 0.008357], [0.003571, 0.003132, -0.004561], [-0.003978, -0.002125, -0.005065], [0.00231, 0.006097, 0.009843], [0.008254, -0.001514, -0.003347], [0.005769, -0.000148, 0.007735], [-0.000525, -0.003763, -0.00778], [-0.005269, -0.003813, -0.007493], [0.002398, -0.003018, -0.004933], [0.009015, -0.008211, -0.004405], [0.005003, 0.008081, 0.007611], [-0.006075, 0.008979, 0.007869], [0.002799, 0.009815, 0.001214], [0.008292, -0.001465, -0.000647], [0.001922, 0.008667, 0.000549], [-0.001999, -0.002614, -0.00231], [-0.006149, -0.000348, -0.006871], [0.005695, -0.000245, 0.011032], [-0.006243, 0.00722, -0.002717], [-0.006111, -0.003376, 0.003763], [-0.007502, -0.003656, -0.006128], [0.002357, -0.006148, 0.006703], [0.0059, -0.001515, -0.002355], [-0.000949, -0.00278, 0.003492], [0.003869, 0.003521, -0.002118], [-0.006406, -0.000685, -0.009425], [0.003469, 0.009152, 0.009167], [0.007762, -0.000619, 0.008557], [0.001402, 0.000295, 0.008727], [-0.008332, -0.009358, -0.009837], [0.003154, 0.007202, 0.011612], [0.0051, 0.002054, -0.00591], [0.001515, 0.000443, 0.008415], [0.006031, 0.003271, -0.00344], [-0.004428, 0.000363, -0.000215], [0.000326, 0.00658, 0.010556], [-0.006497, 0.006889, -0.006667], [0.005732, 0.005957, 0.002002], [-0.003566, -0.009279, -0.008253], [-0.004539, -0.00132, -0.010546], [0.000731, -0.005197, -0.007468], [0.004694, -0.004631, 0.002676], [0.001198, -0.003048, 0.004621], [0.008918, -0.000645, 0.000646], [-0.005564, 0.009647, 0.009218], [0.007123, -0.002993, -0.004078], [0.008832, -0.002297, 0.006198], [0.009176, -0.006462, 0.006711], [0.003383, -0.009423, -0.007704], [-0.002352, 0.009232, 0.000138], [-0.005774, 0.001681, 0.003455], [0.003896, 0.00971, 0.009247], [-0.006284, -0.008218, -0.014616], [-0.006475, -0.003852, 0.001891], [-0.005655, 0.009528, 0.007662], [0.006339, 0.00829, 0.013897], [-0.007967, 0.003428, -0.004786], [0.004382, 0.001114, 0.008893], [0.005572, -0.005022, 0.00566], [-0.005153, 0.005569, -0.010217], [-0.002392, 0.006103, -0.007469], [-0.003712, 0.007453, -0.003908], [-0.00384, 0.001132, 0.002201], [0.002126, 0.001242, -0.005549], [0.004664, -0.001593, 0.00697], [0.006892, 0.001321, 0.011331], [-0.009318, 0.001661, -0.006795], [-0.006154, 0.005798, 0.000999], [-0.000544, -0.00225, 0.003703], [-0.008158, -0.007591, -0.014904], [-0.002485, -0.000172, -0.000671], [-0.001659, -0.00063, 0.006535], [0.001498, -0.00881, -0.008207], [-0.005386, 0.003726, -0.002901], [0.003611, -0.007585, 0.00308], [-0.002508, 0.009028, -0.002049], [0.008644, 0.006688, 0.003884], [-0.007662, 0.002289, 0.003342], [0.006762, -0.003465, -0.005901], [-0.007231, 0.002852, 0.00457], [-0.009348, -0.004533, -0.001209], [0.003287, -0.009547, -0.00933], [0.001059, -0.001693, -0.00327], [0.001291, -0.001388, -0.002286], [-0.002937, -0.008456, -0.006389], [-0.009979, -0.000742, -0.001876], [0.000339, 0.00352, 0.005879], [-0.008247, 0.009215, 0.00611], [-0.000563, 0.006956, 0.002193], [-0.008536, 0.001146, -0.000331], [-0.006014, 0.001366, -0.000208], [-0.008714, 0.00399, -0.012335], [0.008755, 0.000679, 0.00928], [0.007049, -0.001551, 0.004632], [-0.001807, -0.008517, -0.000377], [-0.005097, 0.004104, -0.003969], [0.008919, 0.002432, 0.003112], [-0.004837, 0.002906, 0.002926], [-0.002755, -0.005141, -0.003129], [0.008096, 0.004433, 0.00611], [0.001767, -0.003844, -0.008571], [-0.005306, 0.000754, -0.008332], [-0.00562, 0.008036, -0.003077], [0.003733, 0.004882, 0.009141], [-0.004609, 0.006281, -0.006041], [0.004749, -0.004559, 0.001499], [0.001227, -0.00455, -0.007048], [0.008134, -0.006286, -0.000501], [-0.0069, -0.004408, 0.001402], [-0.002321, 4.1e-05, 0.000365], [0.001984, 0.008748, -0.000628], [0.005723, 0.004406, 0.009264], [-0.004774, 0.004526, -0.000212], [-0.000738, -0.004042, -0.006362]], "simulations": 400}],
    ["volume-profile", "Volume profile", "Volume traded at each price and the narrowest run around the peak that holds most of it. It describes past trades and is not a forecast. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"prices": [50.008, 49.996, 50.011, 49.994, 50.009, 50.012, 50.0, 50.015, 49.998, 50.013, 50.016, 50.024, 50.007, 50.022, 50.005, 50.02, 50.028, 50.011, 50.026, 50.009, 50.024, 50.032, 50.035, 50.018, 50.033, 50.016, 50.036, 50.039, 50.022, 50.037, 50.02, 50.04, 50.043, 50.046, 50.029, 50.044, 50.032, 50.047, 50.05, 50.033, 50.048, 50.036, 50.051, 50.054, 50.057, 50.04, 50.06, 50.043, 50.058, 50.061, 50.044, 50.064, 50.047, 50.062, 50.065, 50.068, 50.056, 50.071, 50.054, 50.069, 50.072, 50.06, 50.075, 50.058, 50.073, 50.076, 50.084, 50.067, 50.082, 50.065, 50.08, 50.088, 50.071, 50.086, 50.069, 50.084, 50.092, 50.095, 50.078, 50.093], "sizes": [100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600, 500, 400, 300, 200, 100, 700, 600], "tick": 0.01}],
    ["lead-lag", "Lead and lag between two series", "Correlate two unevenly timed price series at a range of time shifts without filling gaps. A positive lag means the first series moves first. A lead may be too short to trade. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"first_times": [10, 11, 13, 15, 17, 18, 20, 22, 24, 25, 27, 29, 31, 32, 34, 36, 38, 39, 41, 43, 45, 46, 48, 50, 52, 53, 55, 57, 59, 60, 62, 64, 66, 67, 69, 71, 73, 74, 76, 78, 80, 81, 83, 85, 87, 88, 90, 92, 94, 95, 97, 99, 101, 102, 104, 106, 108, 109, 111, 113, 115, 116, 118, 120, 122, 123, 125, 127, 129, 130, 132, 134, 136, 137, 139, 141, 143, 144, 146, 148, 150, 151, 153, 155, 157, 158, 160, 162, 164, 165, 167, 169, 171, 172, 174, 176, 178, 179, 181, 183, 185, 186, 188, 190, 192, 193, 195, 197, 199, 200, 202, 204, 206, 207, 209, 211, 213, 214, 216, 218, 220, 221, 223, 225, 227, 228, 230, 232, 234, 235, 237, 239, 241, 242, 244, 246, 248, 249, 251, 253, 255, 256, 258, 260, 262, 263, 265, 267, 269, 270, 272, 274, 276, 277, 279, 281, 283, 284, 286, 288, 290, 291, 293, 295, 297, 298, 300, 302, 304, 305, 307, 309, 311, 312, 314, 316, 318, 319, 321, 323, 325, 326, 328, 330, 332, 333, 335, 337, 339, 340, 342, 344, 346, 347, 349, 351, 353, 354, 356, 358, 360, 361, 363, 365, 367, 368, 370, 372, 374, 375, 377, 379, 381, 382, 384, 386, 388, 389, 391, 393, 395, 396, 398, 400, 402, 403, 405, 407, 409, 410, 412, 414, 416, 417, 419, 421, 423, 424, 426, 428, 430, 431, 433, 435, 437, 438, 440, 442, 444, 445, 447, 449, 451, 452, 454, 456, 458, 459, 461, 463, 465, 466, 468, 470, 472, 473, 475, 477, 479, 480, 482, 484, 486, 487, 489, 491, 493, 494, 496, 498, 500, 501, 503, 505, 507, 508, 510, 512, 514, 515, 517, 519, 521, 522, 524, 526, 528, 529, 531, 533, 535, 536, 538, 540, 542, 543, 545, 547, 549, 550, 552, 554, 556, 557, 559, 561, 563, 564, 566, 568, 570, 571, 573, 575, 577, 578, 580, 582, 584, 585, 587, 589, 591, 592, 594, 596, 598, 599, 601, 603, 605, 606, 608, 610, 612, 613, 615, 617, 619, 620, 622, 624, 626, 627, 629, 631, 633, 634, 636, 638, 640, 641, 643, 645, 647, 648, 650, 652, 654, 655, 657, 659, 661, 662, 664, 666, 668, 669, 671, 673, 675, 676, 678, 680, 682, 683, 685, 687, 689, 690, 692, 694, 696, 697, 699, 701, 703, 704, 706, 708, 710, 711, 713, 715, 717, 718, 720, 722, 724, 725, 727, 729, 731, 732, 734, 736, 738, 739, 741, 743, 745, 746, 748, 750, 752, 753, 755, 757, 759, 760, 762, 764, 766, 767, 769, 771, 773, 774, 776, 778, 780, 781, 783, 785, 787, 788, 790, 792, 794, 795, 797, 799, 801, 802, 804, 806, 808, 809, 811, 813, 815, 816, 818, 820, 822, 823, 825, 827, 829, 830, 832, 834, 836, 837, 839, 841, 843, 844, 846, 848, 850, 851, 853, 855, 857, 858, 860, 862, 864, 865, 867, 869, 871, 872, 874, 876, 878, 879, 881, 883, 885, 886, 888, 890, 892, 893, 895, 897, 899, 900, 902, 904, 906, 907, 909, 911, 913, 914, 916, 918, 920, 921, 923, 925, 927, 928, 930, 932, 934, 935, 937, 939, 941, 942, 944, 946, 948, 949, 951, 953, 955, 956, 958, 960, 962, 963, 965, 967, 969, 970, 972, 974, 976, 977, 979, 981, 983, 984, 986, 988, 990, 991, 993, 995, 997, 998, 1000, 1002, 1004, 1005, 1007, 1009, 1011, 1012, 1014, 1016, 1018, 1019, 1021, 1023, 1025, 1026, 1028, 1030, 1032, 1033, 1035, 1037, 1039, 1040, 1042, 1044, 1046, 1047, 1049, 1051, 1053, 1054, 1056, 1058, 1060, 1061, 1063, 1065, 1067, 1068, 1070, 1072, 1074, 1075, 1077, 1079, 1081, 1082, 1084, 1086, 1088, 1089, 1091, 1093, 1095, 1096, 1098, 1100, 1102, 1103, 1105, 1107, 1109, 1110, 1112, 1114, 1116, 1117, 1119, 1121, 1123, 1124, 1126, 1128, 1130, 1131, 1133, 1135, 1137, 1138, 1140, 1142, 1144, 1145, 1147, 1149, 1151, 1152, 1154, 1156, 1158, 1159, 1161, 1163, 1165, 1166, 1168, 1170, 1172, 1173, 1175, 1177, 1179, 1180, 1182, 1184, 1186, 1187, 1189, 1191, 1193, 1194, 1196, 1198, 1200, 1201, 1203, 1205, 1207, 1208, 1210, 1212, 1214, 1215, 1217, 1219, 1221, 1222, 1224, 1226, 1228, 1229, 1231, 1233, 1235, 1236, 1238, 1240, 1242, 1243, 1245, 1247, 1249, 1250, 1252, 1254, 1256, 1257, 1259, 1261, 1263, 1264, 1266, 1268, 1270, 1271, 1273, 1275, 1277, 1278, 1280, 1282, 1284, 1285, 1287, 1289, 1291, 1292, 1294, 1296, 1298, 1299], "first_prices": [99.92535, 99.89015, 99.91255, 99.93127, 99.92583, 99.95677, 99.95156, 100.00215, 99.97875, 99.99757, 99.98986, 100.03716, 100.06087, 100.06382, 100.05878, 99.99955, 100.02904, 100.03907, 99.9728, 100.03133, 100.01197, 100.03402, 100.0389, 100.04621, 100.05439, 100.0291, 99.97505, 99.92056, 99.95094, 99.97678, 99.98018, 99.96159, 99.98046, 100.01745, 99.95145, 99.98773, 99.99317, 99.99353, 99.96815, 99.97752, 99.99304, 99.95677, 99.9888, 99.93574, 99.90329, 99.90467, 99.93154, 99.93279, 99.9226, 99.92682, 99.87388, 99.88285, 99.91689, 99.91523, 99.90463, 99.93777, 99.98227, 99.95384, 99.94371, 99.93256, 99.91572, 99.94811, 99.94548, 99.93753, 100.01312, 100.00628, 99.95285, 100.0275, 100.04758, 100.03462, 99.97884, 100.00629, 99.98175, 100.01423, 100.01517, 99.96943, 99.94812, 99.96661, 99.99127, 100.0482, 100.05459, 100.09167, 100.04207, 100.04711, 99.99057, 99.97593, 99.98377, 99.93532, 99.92513, 99.88804, 99.86769, 99.83026, 99.84762, 99.84028, 99.85062, 99.85894, 99.8429, 99.81275, 99.77866, 99.79167, 99.81031, 99.8449, 99.83887, 99.79098, 99.78944, 99.7957, 99.82825, 99.79543, 99.7934, 99.78114, 99.78622, 99.78391, 99.7351, 99.72155, 99.77986, 99.78077, 99.77008, 99.734, 99.68543, 99.65033, 99.6007, 99.62346, 99.67412, 99.65684, 99.70386, 99.66738, 99.6959, 99.71547, 99.72374, 99.75532, 99.78685, 99.81006, 99.87072, 99.90122, 99.96589, 99.96134, 99.997, 99.95796, 99.95824, 99.9312, 99.9186, 99.88759, 99.90951, 99.8705, 99.92077, 99.9347, 99.9357, 99.91377, 99.90382, 99.8792, 99.80665, 99.81784, 99.80498, 99.83839, 99.90592, 99.88617, 99.8207, 99.8094, 99.78859, 99.73931, 99.7827, 99.79231, 99.78284, 99.82014, 99.80883, 99.8482, 99.88401, 99.90706, 99.91196, 99.89027, 99.89092, 99.86346, 99.84594, 99.84984, 99.80891, 99.82811, 99.84511, 99.84646, 99.85719, 99.83648, 99.86948, 99.83244, 99.84524, 99.89253, 99.85616, 99.88682, 99.90857, 99.87811, 99.94333, 99.97984, 99.99389, 100.00694, 99.94959, 99.97322, 99.94109, 99.97096, 99.94235, 99.9027, 99.93458, 99.93975, 99.93561, 99.94481, 99.87182, 99.89301, 99.89499, 99.91178, 99.98577, 99.9937, 100.00113, 100.0219, 100.00812, 99.99467, 100.00673, 100.03207, 99.99593, 99.99261, 99.96819, 99.94492, 99.89639, 99.902, 99.95654, 99.93922, 99.92116, 99.89763, 99.9349, 99.90573, 99.88894, 99.91563, 99.94906, 99.97547, 99.95186, 99.98733, 100.03899, 100.03457, 100.07823, 100.02497, 99.9817, 99.99987, 100.01359, 100.02083, 100.03228, 99.99825, 100.0196, 100.00374, 100.01833, 100.03383, 100.00419, 100.0029, 100.01201, 99.99939, 99.93138, 99.93695, 99.92218, 99.95575, 99.94726, 99.98103, 99.98794, 99.97088, 99.99136, 100.05867, 100.05178, 100.04089, 100.07908, 100.08426, 100.04354, 100.0583, 100.12382, 100.1789, 100.22207, 100.19199, 100.20056, 100.23423, 100.26546, 100.25482, 100.23038, 100.28275, 100.31209, 100.34176, 100.31124, 100.29738, 100.34983, 100.38705, 100.36239, 100.33195, 100.35611, 100.39531, 100.39795, 100.3883, 100.43099, 100.46565, 100.53074, 100.54712, 100.54021, 100.55708, 100.56256, 100.51211, 100.46049, 100.50067, 100.49155, 100.43034, 100.39405, 100.43062, 100.36578, 100.32392, 100.32268, 100.30579, 100.2961, 100.29187, 100.28013, 100.2446, 100.20384, 100.25455, 100.21356, 100.18981, 100.18551, 100.18691, 100.21352, 100.22255, 100.21974, 100.24194, 100.20729, 100.23031, 100.26797, 100.31393, 100.3148, 100.35485, 100.32427, 100.30389, 100.35716, 100.36454, 100.37278, 100.42105, 100.41753, 100.45701, 100.42609, 100.40196, 100.37171, 100.35664, 100.39596, 100.41359, 100.36145, 100.35799, 100.39522, 100.35224, 100.36709, 100.40641, 100.39736, 100.33565, 100.36477, 100.40029, 100.41713, 100.45388, 100.42693, 100.44005, 100.39999, 100.41142, 100.4005, 100.41733, 100.4279, 100.39597, 100.4375, 100.41479, 100.36708, 100.35899, 100.30673, 100.27353, 100.27319, 100.31915, 100.30442, 100.29959, 100.34151, 100.38628, 100.43931, 100.40785, 100.39788, 100.42836, 100.37152, 100.37211, 100.38327, 100.40341, 100.41191, 100.44339, 100.41779, 100.37742, 100.44624, 100.42405, 100.36781, 100.44134, 100.4646, 100.4676, 100.46939, 100.46746, 100.41888, 100.44005, 100.44913, 100.42875, 100.41108, 100.42887, 100.37997, 100.37958, 100.35647, 100.31882, 100.3193, 100.27812, 100.26734, 100.27158, 100.25217, 100.24331, 100.24242, 100.22407, 100.15373, 100.18996, 100.16684, 100.14273, 100.14592, 100.10682, 100.16265, 100.13686, 100.19342, 100.15431, 100.18064, 100.15143, 100.14588, 100.17201, 100.10859, 100.11398, 100.19192, 100.1627, 100.12935, 100.14607, 100.1686, 100.11679, 100.13581, 100.09832, 100.12098, 100.09476, 100.07021, 100.03917, 100.03447, 100.05109, 100.07671, 100.10078, 100.12682, 100.14248, 100.13106, 100.09966, 100.13115, 100.20208, 100.20752, 100.18401, 100.21332, 100.22437, 100.2014, 100.20699, 100.17176, 100.20311, 100.21819, 100.18567, 100.13213, 100.10381, 100.14003, 100.15216, 100.13807, 100.15152, 100.14367, 100.17608, 100.17422, 100.15911, 100.18851, 100.19515, 100.16042, 100.2129, 100.2462, 100.25853, 100.27609, 100.31295, 100.27252, 100.23745, 100.23603, 100.28626, 100.34595, 100.37233, 100.40758, 100.36048, 100.40493, 100.44015, 100.40859, 100.3996, 100.42073, 100.45755, 100.4119, 100.40369, 100.42358, 100.42941, 100.40652, 100.34462, 100.2815, 100.28064, 100.29229, 100.26388, 100.27113, 100.24923, 100.19641, 100.20511, 100.15429, 100.15297, 100.14139, 100.1843, 100.13959, 100.17722, 100.17185, 100.18902, 100.18687, 100.16543, 100.17713, 100.18394, 100.2363, 100.24163, 100.26475, 100.23817, 100.19702, 100.16885, 100.21925, 100.23617, 100.26129, 100.23218, 100.28124, 100.26701, 100.28131, 100.31459, 100.26872, 100.29751, 100.28161, 100.30131, 100.29936, 100.3102, 100.31816, 100.34442, 100.39242, 100.42393, 100.42372, 100.40659, 100.4035, 100.42039, 100.44931, 100.41871, 100.42656, 100.41641, 100.41984, 100.4371, 100.36101, 100.35874, 100.40977, 100.42441, 100.40547, 100.35868, 100.38093, 100.3714, 100.40209, 100.44805, 100.44787, 100.41124, 100.41106, 100.49001, 100.47839, 100.45298, 100.46765, 100.45966, 100.45631, 100.48426, 100.51668, 100.53348, 100.52981, 100.53776, 100.56, 100.51549, 100.51702, 100.51565, 100.48871, 100.51983, 100.57648, 100.57451, 100.63295, 100.60483, 100.55094, 100.55259, 100.49127, 100.56471, 100.5633, 100.59919, 100.59128, 100.6288, 100.65226, 100.62332, 100.60748, 100.58778, 100.60926, 100.60442, 100.66277, 100.72562, 100.7753, 100.7396, 100.74661, 100.76853, 100.74145, 100.71741, 100.78235, 100.80898, 100.76658, 100.77698, 100.78223, 100.81023, 100.84627, 100.83055, 100.76755, 100.79904, 100.78217, 100.80104, 100.7701, 100.83157, 100.7698, 100.74002, 100.71759, 100.73171, 100.79477, 100.82289, 100.81631, 100.82115, 100.84629, 100.8378, 100.80831, 100.86471, 100.8888, 100.86571, 100.84184, 100.87392, 100.88856, 100.85925, 100.87301, 100.86171, 100.79218, 100.78804, 100.78649, 100.772, 100.74793, 100.7478, 100.75184, 100.70308, 100.63663, 100.66896, 100.66836, 100.65758, 100.64245, 100.66548, 100.72265, 100.75803, 100.76519, 100.80133, 100.81364, 100.78418, 100.76138, 100.75922, 100.80183, 100.74333, 100.74301, 100.73018, 100.77639, 100.7814, 100.79921, 100.80733, 100.76861, 100.74549, 100.70762, 100.67757, 100.69228, 100.70663, 100.73061, 100.73922, 100.75451, 100.75257, 100.77779, 100.76706, 100.77486, 100.83362, 100.84384, 100.87858, 100.81077, 100.84245, 100.85281, 100.83163, 100.88033, 100.86034, 100.81162, 100.78563, 100.77248, 100.76885, 100.76061, 100.72709, 100.75145, 100.76111, 100.73716, 100.76945, 100.76376, 100.72482, 100.70431, 100.7289, 100.71925, 100.72794, 100.72041, 100.74196, 100.75391, 100.71794, 100.72207, 100.7433, 100.72789, 100.6628, 100.7329, 100.69451, 100.71759, 100.68758, 100.71599, 100.72671, 100.7347, 100.76655, 100.74151, 100.72974, 100.78467, 100.79283, 100.77178, 100.7706, 100.73758, 100.76143, 100.73557, 100.732, 100.71751, 100.74082, 100.71682, 100.68046], "second_times": [15, 16, 17, 18, 26, 27, 28, 29, 37, 38, 39, 40, 48, 49, 50, 51, 59, 60, 61, 62, 70, 71, 72, 73, 81, 82, 83, 84, 92, 93, 94, 95, 103, 104, 105, 106, 114, 115, 116, 117, 125, 126, 127, 128, 136, 137, 138, 139, 147, 148, 149, 150, 158, 159, 160, 161, 169, 170, 171, 172, 180, 181, 182, 183, 191, 192, 193, 194, 202, 203, 204, 205, 213, 214, 215, 216, 224, 225, 226, 227, 235, 236, 237, 238, 246, 247, 248, 249, 257, 258, 259, 260, 268, 269, 270, 271, 279, 280, 281, 282, 290, 291, 292, 293, 301, 302, 303, 304, 312, 313, 314, 315, 323, 324, 325, 326, 334, 335, 336, 337, 345, 346, 347, 348, 356, 357, 358, 359, 367, 368, 369, 370, 378, 379, 380, 381, 389, 390, 391, 392, 400, 401, 402, 403, 411, 412, 413, 414, 422, 423, 424, 425, 433, 434, 435, 436, 444, 445, 446, 447, 455, 456, 457, 458, 466, 467, 468, 469, 477, 478, 479, 480, 488, 489, 490, 491, 499, 500, 501, 502, 510, 511, 512, 513, 521, 522, 523, 524, 532, 533, 534, 535, 543, 544, 545, 546, 554, 555, 556, 557, 565, 566, 567, 568, 576, 577, 578, 579, 587, 588, 589, 590, 598, 599, 600, 601, 609, 610, 611, 612, 620, 621, 622, 623, 631, 632, 633, 634, 642, 643, 644, 645, 653, 654, 655, 656, 664, 665, 666, 667, 675, 676, 677, 678, 686, 687, 688, 689, 697, 698, 699, 700, 708, 709, 710, 711, 719, 720, 721, 722, 730, 731, 732, 733, 741, 742, 743, 744, 752, 753, 754, 755, 763, 764, 765, 766, 774, 775, 776, 777, 785, 786, 787, 788, 796, 797, 798, 799, 807, 808, 809, 810, 818, 819, 820, 821, 829, 830, 831, 832, 840, 841, 842, 843, 851, 852, 853, 854, 862, 863, 864, 865, 873, 874, 875, 876, 884, 885, 886, 887, 895, 896, 897, 898, 906, 907, 908, 909, 917, 918, 919, 920, 928, 929, 930, 931, 939, 940, 941, 942, 950, 951, 952, 953, 961, 962, 963, 964, 972, 973, 974, 975, 983, 984, 985, 986, 994, 995, 996, 997, 1005, 1006, 1007, 1008, 1016, 1017, 1018, 1019, 1027, 1028, 1029, 1030, 1038, 1039, 1040, 1041, 1049, 1050, 1051, 1052, 1060, 1061, 1062, 1063, 1071, 1072, 1073, 1074, 1082, 1083, 1084, 1085, 1093, 1094, 1095, 1096, 1104, 1105, 1106, 1107, 1115, 1116, 1117, 1118, 1126, 1127, 1128, 1129, 1137, 1138, 1139, 1140, 1148, 1149, 1150, 1151, 1159, 1160, 1161, 1162, 1170, 1171, 1172, 1173, 1181, 1182, 1183, 1184, 1192, 1193, 1194, 1195, 1203, 1204, 1205, 1206, 1214, 1215, 1216, 1217, 1225, 1226, 1227, 1228, 1236, 1237, 1238, 1239, 1247, 1248, 1249, 1250, 1258, 1259, 1260, 1261, 1269, 1270, 1271, 1272, 1280, 1281, 1282, 1283, 1291, 1292, 1293, 1294], "second_prices": [49.955, 49.9632, 49.96698, 49.98133, 49.98545, 49.99762, 49.98605, 49.99557, 50.02318, 50.01262, 50.02343, 50.02631, 50.02314, 50.02892, 50.02673, 50.0118, 49.9721, 49.9739, 49.99241, 50.00787, 49.99962, 49.98727, 50.00213, 50.00888, 50.0071, 50.02161, 50.0014, 50.01043, 49.97169, 49.96175, 49.97114, 49.97846, 49.97409, 49.97344, 49.95697, 49.96728, 49.9719, 49.97994, 49.96604, 49.97618, 50.00788, 50.00348, 49.9838, 50.00612, 50.01071, 50.01042, 49.99927, 50.01777, 49.98652, 49.99584, 50.00984, 50.02618, 50.01488, 50.00232, 49.99802, 49.98376, 49.95096, 49.94249, 49.93194, 49.92793, 49.92467, 49.90971, 49.90053, 49.89515, 49.91937, 49.90877, 49.9169, 49.91326, 49.92634, 49.93951, 49.93286, 49.93699, 49.92057, 49.92795, 49.90901, 49.89033, 49.82924, 49.85066, 49.83898, 49.83947, 49.88046, 49.8738, 49.89226, 49.89016, 50.00033, 50.01443, 49.99802, 50.02014, 49.9653, 49.94779, 49.94026, 49.96302, 49.95699, 49.96041, 49.96857, 49.95594, 49.91697, 49.93212, 49.955, 49.94289, 49.86321, 49.87624, 49.87914, 49.88583, 49.9349, 49.93171, 49.95397, 49.95139, 49.92118, 49.9321, 49.93433, 49.91748, 49.93497, 49.92887, 49.92938, 49.93348, 49.94342, 49.95724, 49.95464, 49.97157, 50.02442, 50.02118, 50.00399, 49.9947, 49.97319, 49.97795, 49.99474, 49.98345, 49.96428, 49.96805, 49.96377, 49.97146, 50.01128, 50.018, 49.99536, 50.00622, 49.98431, 49.982, 49.96786, 49.96054, 49.95401, 49.94682, 49.93379, 49.93811, 49.97188, 49.98884, 49.99313, 49.97133, 50.02063, 50.01047, 49.98736, 49.98424, 49.987, 49.99919, 49.99386, 49.98753, 49.97118, 49.95835, 49.9748, 49.96584, 49.94881, 49.94588, 49.95539, 49.9608, 50.01805, 50.00544, 50.00377, 50.00477, 50.03397, 50.04065, 50.06089, 50.06385, 50.104, 50.0997, 50.1027, 50.09051, 50.12438, 50.12149, 50.13328, 50.14783, 50.16535, 50.1686, 50.15817, 50.14765, 50.23742, 50.24538, 50.23942, 50.25116, 50.20608, 50.21724, 50.20117, 50.18835, 50.12598, 50.13863, 50.13292, 50.13418, 50.07585, 50.09918, 50.10868, 50.11022, 50.08838, 50.09105, 50.09067, 50.08312, 50.12431, 50.13775, 50.13959, 50.14083, 50.16651, 50.16738, 50.17431, 50.18907, 50.18243, 50.17249, 50.16067, 50.15139, 50.16926, 50.17425, 50.15086, 50.14421, 50.14577, 50.16339, 50.18002, 50.18548, 50.17592, 50.18029, 50.1834, 50.16736, 50.21022, 50.20383, 50.19506, 50.18437, 50.13094, 50.15442, 50.14538, 50.14218, 50.1847, 50.1749, 50.18059, 50.1794, 50.18338, 50.2048, 50.18963, 50.20996, 50.18405, 50.17589, 50.19665, 50.21894, 50.21659, 50.19688, 50.20494, 50.20975, 50.1766, 50.17001, 50.18281, 50.17988, 50.12958, 50.13156, 50.13559, 50.12831, 50.07991, 50.08428, 50.08975, 50.07654, 50.06149, 50.067, 50.08752, 50.08289, 50.06133, 50.04325, 50.02863, 50.03502, 50.05183, 50.0557, 50.04188, 50.02411, 50.00725, 49.9959, 49.9798, 49.99148, 50.02886, 50.03621, 50.04446, 50.04273, 50.07624, 50.06903, 50.06428, 50.07758, 50.07304, 50.08631, 50.10031, 50.08746, 50.05824, 50.04607, 50.05592, 50.07072, 50.0849, 50.08589, 50.0974, 50.10241, 50.14774, 50.14775, 50.1609, 50.16985, 50.17816, 50.19036, 50.20164, 50.2212, 50.23336, 50.22466, 50.23482, 50.25142, 50.24139, 50.24269, 50.2461, 50.22365, 50.14599, 50.14334, 50.15048, 50.14512, 50.07614, 50.07354, 50.06362, 50.06902, 50.07695, 50.07639, 50.08167, 50.07189, 50.12058, 50.11505, 50.09719, 50.10312, 50.09579, 50.11248, 50.09335, 50.10763, 50.11592, 50.13555, 50.13085, 50.1222, 50.14427, 50.15824, 50.16885, 50.18196, 50.18925, 50.19295, 50.20762, 50.20609, 50.2018, 50.18035, 50.15817, 50.15691, 50.15876, 50.17779, 50.1671, 50.16321, 50.18774, 50.19339, 50.21518, 50.23802, 50.22776, 50.21812, 50.23156, 50.23908, 50.27492, 50.26118, 50.24942, 50.23884, 50.26245, 50.25959, 50.27717, 50.28437, 50.22749, 50.25028, 50.27406, 50.25602, 50.28391, 50.26342, 50.27507, 50.2748, 50.33915, 50.3508, 50.36747, 50.34644, 50.34929, 50.37018, 50.37632, 50.37988, 50.38902, 50.39847, 50.39519, 50.3802, 50.36061, 50.37537, 50.38729, 50.36773, 50.36607, 50.38327, 50.39279, 50.37286, 50.38673, 50.3985, 50.39245, 50.40793, 50.39109, 50.40795, 50.39575, 50.39879, 50.33875, 50.32987, 50.33195, 50.33297, 50.28647, 50.28326, 50.27225, 50.28074, 50.34711, 50.34601, 50.36726, 50.36617, 50.3538, 50.33886, 50.32278, 50.30558, 50.35318, 50.36054, 50.35107, 50.33361, 50.31617, 50.30556, 50.30825, 50.31319, 50.3379, 50.35478, 50.34492, 50.35222, 50.37207, 50.37716, 50.37094, 50.36487, 50.34243, 50.33441, 50.35024, 50.34049, 50.32837, 50.32046, 50.33472, 50.34952, 50.31188, 50.31842, 50.31635, 50.30205, 50.30586, 50.31601, 50.30149, 50.316, 50.28946, 50.28937, 50.28426, 50.30014, 50.30112, 50.32109, 50.32983, 50.32272, 50.30965, 50.30175, 50.29746, 50.2943], "lags": [-6, -4, -2, 0, 2, 4, 6], "replications": 200}],
    ["dispersion-trade", "Index against member volatility", "Compare the correlation implied by index and member volatility with a forecast tested on later dates, and size both sides so a proportional move in every volatility nets to zero. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [[-0.019969, -0.022963, -0.025957, -0.02895, -0.031943], [-0.006315, -0.002696, 0.002283, 0.008622, 0.016323], [-0.003728, 0.001232, 0.007813, 0.016016, -0.014159], [0.01399, 0.010159, 0.004593, -0.002707, -0.011741], [-0.000349, -0.001873, -0.00391, -0.006459, -0.009521], [-0.005469, 0.003988, 0.016481, -0.003992, 0.010571], [-0.003273, -0.00329, -0.003067, -0.002604, -0.001902], [0.002844, -0.002286, -0.009048, -0.017441, 0.012533], [-0.000138, -0.013205, 0.001935, -0.014719, 0.004833], [-0.006979, 0.005796, -0.009534, 0.007033, -0.012504], [-6.6e-05, 0.004754, 0.011006, 0.018692, -0.01219], [0.00358, 0.007643, 0.012673, -0.01733, -0.014368], [-0.006194, -0.002321, 0.002868, -0.026628, -0.022808], [0.00444, -0.005215, -0.017917, 0.002334, -0.012462], [0.007216, -0.014334, -0.010413, -0.005021, 0.001841], [0.01621, 0.019326, 0.022629, -0.009881, -0.010203], [-0.006739, -0.014554, 0.007657, -0.000106, -0.009843], [0.013197, 0.01489, 0.016503, 0.018039, 0.019495], [0.009077, -0.004751, 0.009041, -0.009548, 0.007483], [0.01379, 0.013909, 0.013493, 0.012543, 0.011059], [0.00719, -0.002781, -0.015998, 0.003538, -0.012172], [0.001654, -0.002016, -0.00687, -0.012907, -0.020127], [0.000905, -0.004829, 0.01983, 0.01488, 0.008322], [-0.01225, -0.005552, 0.003594, -0.020813, -0.010771], [0.003723, -0.001468, 0.023764, 0.019421, 0.013503], [0.006762, 0.00553, 0.003682, 0.001219, -0.00186], [-0.016037, -0.009224, 0.000225, -0.02369, -0.01297], [0.007454, 0.000679, -0.008368, 0.016312, 0.00672], [-0.004927, -0.010706, -0.017976, 0.009263, 0.003013], [0.002932, -0.007857, -0.021941, -0.003322, -0.019997], [-0.004239, -0.008198, -0.013177, -0.019177, -0.026196], [0.001868, -0.002836, -0.008907, 0.019657, 0.014856], [-0.001096, -0.012046, 0.005938, -0.007141, 0.016714], [-0.003388, -0.003427, -0.003227, -0.002789, -0.002112], [-0.000725, -0.006541, -0.01403, -0.023192, 0.005973], [-0.006938, 0.008144, -0.004136, 0.01622, 0.001212], [-0.002228, 0.008083, -0.010579, 0.001785, -0.022824], [-0.002726, -0.00095, 0.001535, 0.004728, 0.00863], [0.007892, -0.013528, -0.009469, -0.003932, 0.003084], [0.005584, 0.011489, 0.018893, -0.008205, -0.001806], [0.007527, 0.01465, 0.023524, -0.001849, 0.006529], [0.010247, 0.008228, 0.005125, 0.000939, -0.004332], [-0.006224, -0.001744, 0.004329, 0.011995, 0.021253], [-0.01062, 0.00713, -0.0016, -0.012812, -0.026505], [-0.010543, -0.01257, -0.014718, -0.016988, -0.01938], [0.00962, -0.001803, 0.015139, 0.000448, 0.022121], [-0.00082, 0.003242, 0.008451, -0.021194, -0.017692], [-0.002467, 0.007567, 0.020671, 0.000845, 0.016089], [0.001473, 0.013953, -0.001989, 0.013646, -0.007141], [0.004028, -0.007395, 0.009669, -0.004782, -0.022747], [-0.007789, -0.004454, 0.000225, 0.006247, 0.013613], [0.006979, -0.009784, 0.000355, 0.013395, -0.010663], [0.001509, -0.01945, -0.014541, -0.007766, 0.000877], [0.005532, 0.010583, 0.016901, 0.024486, -0.006664], [0.003207, 0.016864, 0.00235, 0.019665, 0.000809], [0.006758, -0.002683, 0.016902, 0.005513, -0.00885], [-0.004641, -0.008908, 0.017846, 0.015621, 0.012418], [-0.001813, -0.007225, 0.017954, 0.013726, 0.008089], [-0.002097, -0.007333, -0.014026, -0.022177, 0.008214], [0.009351, 0.010304, 0.011134, 0.011841, 0.012425], [0.002648, 0.007146, 0.012876, 0.019839, 0.028035], [-0.017131, -0.010528, -0.001302, -0.025453, -0.014981], [0.010754, -0.004439, 0.007544, -0.013297, 0.001039], [-0.00457, -0.014501, 0.004927, -0.006289, -0.020146], [0.002803, 0.001041, -0.001428, -0.004605, -0.008489], [0.005486, 0.01076, -0.014746, -0.011033, -0.006101], [0.014255, -0.004484, 0.002836, 0.012218, 0.02366], [-0.002459, 0.006964, -0.01282, -0.001812, 0.011989], [-0.00058, -0.004067, -0.008486, 0.022164, 0.019882], [-0.008377, -0.007455, -0.005937, -0.003821, -0.001109], [0.005762, 0.006869, 0.008044, 0.009284, 0.010591], [-0.005098, -0.007766, -0.010955, -0.014665, -0.018897], [0.005358, 0.010376, 0.016659, 0.024205, -0.006984], [0.016972, 0.001286, 0.012386, 0.026271, 0.002943], [0.005282, 0.011129, 0.018471, -0.008692, -0.002361], [-0.007683, -0.00494, -0.001129, 0.003748, -0.030307], [0.01246, 0.004959, -0.005218, 0.017927, 0.006396], [-0.008541, -0.015859, 0.00706, 0.000215, -0.008393], [-0.003845, 0.005925, 0.018748, -0.001375, 0.013556], [-0.015088, -0.008092, 0.00155, -0.022161, -0.011226], [0.002628, 0.000601, -0.002088, -0.005442, -0.009458], [0.007273, 0.007827, 0.008234, 0.008494, 0.008606], [-0.006827, -0.001619, 0.005407, 0.014249, -0.015092], [0.000965, 0.021555, 0.016075, 0.008525, -0.001094], [-0.014805, -0.010286, -0.003811, 0.004619, -0.024994], [0.014951, -0.001123, 0.009565, 0.023015, -0.000772], [-0.002161, 0.004175, -0.019664, -0.013679, -0.005868], [0.001385, 0.006715, -0.018552, -0.014416, -0.008876], [0.00485, 0.013991, -0.006455, 0.003514, 0.015898], [0.00494, 0.019774, 0.006688, 0.025682, 0.008757], [0.005732, -0.00475, 0.01355, 0.000634, 0.024501], [0.008775, -0.012475, -0.008236, -0.002509, 0.004708], [-0.003034, 0.018475, 0.014331, 0.008533, 0.001082], [-0.011939, 0.001338, -0.013037, 0.004936, -0.012744], [-0.010036, -0.000382, -0.01956, -0.00757, 0.007586], [-0.013654, -0.000706, -0.01543, 0.002173, -0.015896], [0.000574, -0.004992, -0.012216, -0.021099, 0.008361], [0.008767, 0.015285, 0.023337, -0.003076, 0.004047], [0.004947, -0.013662, -0.005903, 0.004226, -0.023276], [-0.000542, 0.006718, 0.016099, -0.008399, 0.001223], [0.009123, 0.017396, -0.004329, 0.003948, 0.014225], [0.005362, 0.0146, -0.005741, 0.004338, 0.016838], [-0.00103, 0.003605, 0.009661, 0.017139, 0.026038], [-0.010774, -0.015377, 0.011202, 0.008963, 0.005906], [-0.00776, -0.006951, -0.005491, -0.003382, -0.000622], [-0.001036, 0.001297, 0.004311, 0.008007, 0.012385], [-0.010838, -0.009545, -0.007453, -0.004561, -0.000869], [-0.002637, 0.009897, -0.005808, 0.010249, -0.009933], [0.00261, 0.002499, 0.002141, 0.001535, 0.000682], [-0.007752, -0.01093, -0.01466, -0.018942, 0.016224], [-0.009959, -0.011029, -0.011983, -0.012821, -0.013542], [-5e-06, 0.01219, -0.004054, 0.011263, -0.009859], [0.001355, -0.014801, -0.003658, 0.010784, -0.011475], [-0.005066, -0.002051, 0.002108, 0.00741, 0.013856], [-0.004827, 0.000765, 0.008198, 0.01747, -0.011417], [0.000724, 0.00654, 0.014028, 0.02319, -0.005975], [-0.00853, -0.000273, 0.010705, -0.011594, 0.000829], [0.010034, -0.005297, 0.006539, -0.014456, -0.000283], [-0.01026, 0.001653, -0.01453, 0.001191, 0.020817], [0.003925, 0.013731, -0.005827, 0.005249, 0.01896], [-0.002767, -0.000767, 0.001895, 0.005218, 0.009203], [-0.003665, 0.005526, -0.014504, -0.003756, 0.009771], [-0.001669, -0.009354, 0.012814, 0.004837, -0.005288], [0.004068, -0.009034, 0.005887, -0.011167, 0.007802], [-0.003563, -0.009924, -0.017991, 0.008236, 0.000758], [0.001685, -0.007887, 0.011739, 0.000565, -0.013411], [0.007857, 0.012742, -0.013356, -0.010439, -0.006506], [0.006285, -0.006392, 0.008981, -0.007596, 0.011876], [0.002553, -0.014216, -0.003904, 0.00949, -0.014035], [0.013564, 0.005431, -0.005597, 0.01648, 0.003661], [0.006558, -0.002077, 0.018542, 0.008417, -0.004454], [0.005051, 0.00771, 0.010889, 0.014589, 0.01881], [0.004087, -0.007324, 0.009751, -0.004687, -0.022638], [0.000215, 0.008464, -0.012925, -0.003954, 0.007378], [-0.001894, 0.002806, 0.008871, -0.019699, -0.014903], [-0.003003, 0.012836, 0.001358, -0.013439, 0.008446], [-0.005832, -0.009485, -0.013899, 0.016926, 0.014991], [0.002943, -0.001324, -0.00699, -0.014056, -0.022521], [0.008549, -0.002004, -0.016019, 0.002504, -0.014435], [-0.000577, 0.015729, 0.004744, -0.00953, 0.012906], [-0.004266, -0.001098, 0.003224, 0.008698, 0.015326], [-0.006979, -0.007476, -0.007823, -0.008019, -0.008065], [0.007639, 0.017315, -0.002562, 0.008007, 0.021024], [0.013913, 0.016587, 0.019422, 0.022418, 0.025574], [-0.006373, 0.007131, -0.007185, 0.01068, -0.007275], [0.005102, -0.00527, -0.018913, 0.000174, -0.01601], [-0.003594, 0.001391, 0.008, 0.016232, -0.013913], [0.002928, 0.006866, 0.011763, -0.018381, -0.015566], [-0.007581, -0.017246, 0.002643, -0.007914, -0.020918], [0.005775, 0.006885, 0.008061, 0.009305, 0.010615], [0.001438, -0.003118, -0.00909, -0.01648, -0.025287], [0.001062, -0.009473, 0.008951, -0.003664, 0.020681], [-0.001826, 0.014239, 0.003, -0.011544, 0.010608], [-0.004111, -0.005745, -0.007658, -0.009849, -0.012319], [0.004078, 0.008006, 0.012952, 0.018917, 0.0259], [0.010806, 0.010351, 0.009328, 0.007735, 0.005574], [-0.000457, 0.011652, -0.004684, 0.010535, 0.02931], [0.008812, 0.00713, 0.004625, 0.001297, -0.002854], [-0.002513, 0.003755, -0.020156, -0.014246, -0.006516], [-0.007937, 0.007798, -0.003611, -0.018164, 0.004139], [0.009746, 0.006787, 0.002506, -0.003094, -0.010016], [-0.006208, -0.004256, -0.001405, 0.002345, 0.006994], [0.002648, -0.011571, 0.001986, -0.016681, 0.000429], [0.009856, 0.000167, 0.019308, 0.00728, -0.007918], [-0.008094, -0.013025, 0.013026, 0.010057, 0.006071], [-0.002403, -0.003709, -0.005274, -0.007098, -0.009181], [-0.002492, 0.003781, -0.020126, -0.014212, -0.006476], [0.010671, 0.015253, -0.011347, -0.00913, -0.006097], [-0.015215, 0.001653, -0.008014, -0.020215, 0.00505], [0.007888, -0.005324, 0.0093, -0.008238, 0.01006], [-0.007673, -0.005772, -0.003035, 0.000538, 0.004947], [0.004904, -0.016246, -0.011721, -0.00552, 0.002355], [-0.010459, -0.015001, 0.011642, 0.009471, 0.006486], [0.008159, 0.011415, 0.015228, 0.019597, -0.015477], [0.003421, 0.013974, -0.004612, 0.007662, -0.017203], [-0.010373, -0.010679, -0.010642, -0.010262, -0.009541], [0.015928, 0.009093, -0.000378, 0.023514, 0.012769], [-0.011308, 0.005466, -0.00448, -0.017146, 0.007468], [-0.002894, -0.006826, -0.011717, 0.018435, 0.015628], [0.011611, 0.003103, -0.008323, 0.013333, 7.1e-05], [-0.001128, 0.010007, 0.02446, 0.006228, 0.023313], [-0.010644, -0.013534, -0.016778, -0.020376, -0.024328], [-0.002855, 0.00818, -0.009535, 0.004001, -0.019214], [-0.00264, 0.009893, -0.005813, 0.010243, -0.00994], [-0.006968, -0.015671, 0.005418, -0.003701, -0.015027], [-0.004194, -0.007532, -0.011612, -0.016435, 0.018001], [-0.012662, -0.012564, -0.011918, -0.010726, -0.008986], [0.008464, 0.012623, -0.014427, -0.012686, -0.010153], [-0.002565, -0.009578, -0.018517, 0.006619, -0.002171], [-0.003607, -0.000312, 0.004143, 0.00976, 0.016537], [-0.0052, -0.007044, -0.009179, -0.011605, -0.014322], [0.00021, 0.003395, 0.007553, 0.012685, 0.018791], [-0.005017, -0.001761, 0.002592, 0.008044, -0.025407], [-0.016706, -0.001813, -0.013934, 0.006932, -0.007217], [0.000889, 0.00758, 0.016177, -0.009319, -0.000909], [-0.008806, -0.011342, -0.014212, -0.017414, -0.02095], [-0.00271, 0.01403, 0.003685, -0.009742, 0.013747], [-0.011458, -0.000388, -0.017705, -0.003409, -0.0255], [-0.009903, 0.006298, -0.004437, -0.018106, 0.005289], [-0.009585, 0.01151, 0.007106, 0.001204, -0.006196], [0.01298, 0.007266, -0.000655, -0.010785, 0.016876], [0.00476, -0.015574, -0.010003, -0.002527, 0.006854], [-0.003088, -0.004525, -0.006229, -0.0082, -0.010438], [0.008306, -0.003982, 0.011803, -0.004339, 0.015591], [0.01599, 0.00096, 0.012935, -0.008085, 0.005901], [0.007728, 0.004381, -0.000311, -0.006346, -0.013726], [0.006477, 0.016773, -0.002265, 0.00936, 0.023651], [-0.009495, -0.008788, -0.007497, -0.005622, -0.003164], [-0.016451, -0.017925, -0.019127, -0.020057, -0.020714], [0.009517, 0.00145, -0.009327, 0.013185, 0.000985], [-0.002567, 0.00998, -0.005711, 0.01036, -0.009806], [-0.009358, -0.015989, -0.024162, 0.002123, -0.005133], [-0.008094, 0.004465, -0.011091, 0.005235, -0.014555], [-0.000427, 0.009387, -0.009983, 0.001463, 0.015724], [0.014589, 0.006653, -0.004166, 0.018131, 0.005545], [0.012427, -0.009808, -0.006976, -0.003074, 0.001896], [-0.002606, 0.00679, -0.013025, -0.002048, 0.011719], [-0.013796, 0.0025, -0.007953, -0.021155, 0.002895], [0.004795, 0.014769, -0.004612, 0.006651, 0.02056], [-0.001916, -0.007961, -0.015692, 0.010889, 0.003784], [0.000142, 0.014054, -1e-05, 0.017952, -6.2e-05], [-0.00906, -0.012489, -0.016486, 0.014951, 0.01382], [-0.009401, -0.016885, 0.005859, -0.001171, -0.009975], [0.009643, -0.006607, 0.004074, 0.017688, -0.005765], [0.000274, 0.002628, 0.005724, 0.009564, 0.014146], [0.00838, -0.004125, 0.011489, -0.004776, 0.015079], [0.003098, 0.018422, 0.006035, -0.010061, 0.010134], [0.009, 0.016406, -0.006419, 0.000525, 0.009237], [-0.00644, 0.010427, 0.000398, -0.012526, 0.011654], [-0.012039, -0.002769, -0.022355, -0.010797, 0.003906], [-0.010526, 0.012075, 0.00963, 0.006138, 0.001599], [-0.008451, -0.001867, 0.006977, -0.017917, -0.008552], [-0.004134, -0.01398, 0.005536, -0.005586, -0.019344], [0.010372, -0.006582, 0.003173, 0.015637, -0.009189], [-0.002619, -0.007955, -0.014754, -0.023017, 0.007256], [0.009737, 2.5e-05, 0.019142, 0.007089, -0.008136], [-0.009622, 0.005789, -0.005963, 0.015121, 0.001042], [0.01176, -0.005772, 0.003191, 0.014648, -0.011401], [-0.004703, 0.008277, -0.006773, 0.010145, -0.008969], [0.000456, -0.001144, -0.003201, -0.005716, -0.008687], [-0.011798, 0.003195, -0.009001, 0.011615, -0.002958], [0.005928, 0.020952, 0.008067, 0.027274, 0.010573], [-0.006123, -0.02034, -0.00642, -0.024363, -0.006168], [0.011665, 0.013063, 0.014365, 0.01557, 0.016679], [-0.014509, -3.7e-05, -0.012785, 0.007247, -0.007941], [0.011086, -0.004044, 0.008007, -0.012762, 0.001649], [0.001052, -0.003578, -0.009629, -0.017102, -0.025996], [-0.007266, -0.016871, 0.003082, -0.007407, -0.020339], [0.010628, 0.010983, 0.010998, 0.010674, 0.01001], [-0.003976, -0.000521, 0.004045, 0.00972, -0.023494], [0.004882, -0.016272, -0.011751, -0.005555, 0.002316], [-0.002568, 0.007447, 0.020531, 0.000683, 0.015904], [-0.002131, 0.008812, 0.02306, 0.004613, 0.02147], [-0.008725, -0.009558, -0.010261, -0.010833, -0.011275], [-0.007715, 0.004687, -0.010977, 0.005292, -0.014504], [-0.00352, -0.007572, -0.01259, 0.017426, 0.014477], [-0.011242, -0.013403, -0.015694, -0.018115, -0.020665], [-0.008775, -0.016138, 0.006733, -0.000163, -0.008824], [0.003572, 0.005102, 0.006905, 0.008981, 0.011329], [-0.016251, -0.011166, -0.003911, 0.005515, -0.022889], [-0.013002, 0.001759, -0.010682, 0.009674, -0.005172], [-0.003064, 0.010231, -0.004485, 0.012786, -0.005956], [0.007008, 0.015719, -0.005361, 0.003766, 0.015102], [-0.013434, 0.010296, 0.009409, 0.007904, 0.005781], [-0.012593, 0.004779, -0.004354, -0.01599, 0.00987], [0.010571, -0.004658, 0.007288, -0.013592, 0.000702], [0.003525, 0.001058, -0.002339, -0.006667, -0.011925], [0.00229, -0.013686, -0.002353, 0.01229, -0.009757], [0.003784, 0.014407, -0.004105, 0.008247, -0.016536], [0.00825, -0.008268, 0.00213, 0.015444, -0.008326], [0.001063, -0.001265, -0.004274, -0.007964, -0.012335], [-0.00216, -0.008252, -0.016033, 0.010496, 0.003335], [-0.005256, 0.006775, -0.009464, 0.006029, 0.025253], [-0.006832, 6.3e-05, 0.009237, -0.015309, -0.005576], [0.005936, -0.004507, 0.013836, 0.000963, 0.024877], [-0.005538, 0.005825, -0.011361, 0.002903, -0.019383], [0.01196, -0.002157, 0.011147, -0.008127, 0.00802], [0.002797, 0.001647, 6.7e-05, -0.001943, -0.004384], [-0.002379, -0.005368, -0.009078, -0.013509, 0.021339], [-0.00738, -0.016162, 0.004843, -0.004365, -0.015784], [-0.003666, 0.000694, 0.006398, -0.022554, -0.01816], [-0.019571, -0.022489, -0.025401, -0.028309, -0.031211], [0.010254, 0.009693, 0.008557, 0.006846, 0.00456], [0.005398, 0.004979, 0.004114, 0.002802, 0.001045], [-0.003782, 0.004543, -0.016586, -0.007169, 0.004794], [0.011754, -0.000715, 0.014698, -0.002008, 0.017167], [-0.010336, 0.010614, 0.006057, -7e-06, -0.007577], [-0.010477, -0.003438, 0.006068, -0.017956, -0.007512], [-0.001907, 0.010767, -0.004789, 0.011425, -0.008592], [0.001237, -0.001669, -0.005533, -0.010353, -0.01613], [0.006894, 0.003155, -0.001891, 0.027755, 0.024094], [-0.01078, -0.007176, -0.002032, 0.004653, 0.012878], [-0.010273, 0.011533, 0.008064, 0.00332, -0.002699], [-0.009061, -0.015635, -0.023747, 0.002603, -0.004586], [-0.002828, 0.003148, 0.010988, -0.015308, -0.007742], [-0.00916, 0.008027, -0.001481, -0.013685, 0.011416], [-0.012577, 0.005641, -0.002413, -0.012739, -0.025338], [-0.007204, 0.008671, -0.002588, -0.016983, 0.005486], [0.004739, 0.003962, 0.002777, 0.001185, -0.000815], [0.018751, 0.003406, 0.014869, -0.006863, 0.006212]], "weights": [0.3, 0.25, 0.2, 0.15, 0.1], "implied_volatilities": [0.12, 0.14, 0.16, 0.18, 0.2], "index_volatility": 0.125, "horizon": 10, "cost_points": 0.002}],
    ["volatility-target", "Volatility target", "Scale exposure to hold volatility near a target. The memory of the forecast is chosen on earlier dates, and later dates are compared with a constant share after costs. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [-0.005989, -0.000164, 0.001865, 0.000673, 0.002234, 0.003327, -0.004632, -0.00218, 0.00335, -0.000192, 0.002058, 0.005712, 0.004457, -0.003693, -0.002776, 0.005763, 0.005304, 0.003582, 0.003296, 0.001573, -0.003826, -0.000383, 0.004553, 0.003275, 0.005555, -0.000926, 0.003039, -0.00387, -0.003832, -0.005339, -0.001368, -0.005995, 0.001761, -0.004673, -0.003449, -0.004595, -0.009481, -0.007146, -0.00817, 0.013101, 0.018903, 0.008609, 0.003152, 0.005492, -0.012077, 0.007219, 0.016941, 0.01416, -0.01284, 0.019141, -0.002217, -0.002511, -0.00833, 0.009466, -0.007278, 0.01467, 0.019046, 0.015133, -0.009108, 0.007135, 0.006163, 0.008538, 0.00539, 0.008846, 0.007234, -0.014502, -0.00848, -0.013321, -0.014969, 0.001133, 0.004779, -0.009408, 0.00671, 0.003881, 0.009236, 0.006575, -0.010057, 0.01347, 0.009111, 0.007878, -0.005589, 0.003443, 0.004372, 0.005494, 0.000344, 0.002205, -0.009076, -0.011314, -0.008763, -0.001243, 0.007182, -0.005184, 0.007356, -0.010065, -0.010753, -0.011488, -0.006969, 0.012128, 0.002, 0.012175, -0.010398, -0.008339, 0.004001, 0.011294, -0.00935, 0.004277, 0.000847, -0.006263, 0.00635, -0.007187, -0.003511, -0.006515, -0.000807, -0.001199, 0.003733, 0.004981, 0.008244, 0.002047, -0.008575, -0.004297, 0.003389, -0.006591, 0.008661, 0.005395, -0.006438, 0.005574, -0.006887, 0.006533, -0.001795, -0.007262, 0.008077, 0.0058, 0.008611, -0.007805, 0.008646, -3.9e-05, -0.007804, -0.001495, -0.006431, 0.001207, -0.002, -0.005027, -0.010136, 0.018135, -0.01263, -0.016749, 0.007015, 0.020094, 0.010211, 0.007527, -0.005755, 0.009269, 0.001435, -0.009428, 0.004806, 0.001877, -0.017128, -0.004791, -0.014721, -0.002461, 0.005073, -0.0086, 0.007776, 0.016662, 0.017173, -0.007202, -0.014693, -0.017883, 0.00026, 0.014605, 0.006276, -0.009122, 0.018159, 0.018774, -0.007495, -0.004077, -0.008549, 0.000972, -0.01519, -0.015895, 0.016612, -0.013594, -0.00571, -0.012048, 0.011424, -0.01339, -0.003255, -0.015727, -0.014479, -0.000865, -0.008218, -0.000178, 0.01046, -0.007441, 0.012824, -0.011779, 0.003297, -0.008039, -0.000723, 0.005372, -0.005294, -0.00397, -0.006132, 0.01456, 0.006734, 0.001851, -0.005743, -0.000127, -0.01008, -0.014879, -0.008144, -0.010215, -0.001112, -0.006445, -0.008809, -0.005936, -0.007908, -0.00101, -0.005034, -0.007314, -0.004228, -0.010276, 0.010327, 0.000317, -0.002174, 0.001303, -0.000147, -0.010596, 0.001834, -0.010049, 0.007213, 0.006641, 0.005478, -0.00129, -0.005689, 0.008504, -0.002399, -0.002454, -0.007482, -0.003886, -0.00386, -0.000343, 0.002309, 0.005737, -0.005681, 0.001791, -0.001707, 0.002897, 0.001559, 0.004136, -0.002496, 0.004359, 0.005624, -0.001992, -0.005031, -0.005691, -0.003997, 0.00569, 0.00238, 0.000743, -0.002472, -0.003378, -0.004098, 0.005005, 0.001003, 0.001607, 0.001392, -0.000227, -0.001915, -0.000327, -0.002952, -0.003959, -0.005267, 0.004091, 0.003151, -0.001899, 0.003211, -0.001225, -0.004175, 0.003966, 0.017258, -0.018842, 0.001018, 0.013783, -0.018413, 0.017264, 0.00537, 0.012585, -0.013136, 0.001865, -0.01356, -0.002067, 0.009018, -0.017084, 0.010618, 0.003588, 0.006826, -0.001323, -0.001724, 0.007397, -0.009785, -0.002275, 0.002175, 0.010453, -0.001889, -0.00578, 0.001292, 0.000956, 0.017386, 0.017057, -0.000234, 0.00841, -0.006173, 0.009516, 0.008672, 0.011807, 0.009168, -0.000976, -0.011332, -5e-06, 0.012794, -0.008827, -0.007763, 0.005762, 0.011203, -0.009752, -0.000815, 0.003947, -0.008409, 0.008732, 0.002007, -0.008901, 0.004547, 0.012732, -0.008887, 0.006286, -0.011918, 0.005288, -0.008388, 0.009398, 0.012757, 0.005747, 0.010085, 0.010233, -0.004977, -0.00281, -0.001078, -0.000813, -0.011939, 0.002762, 0.000791, -0.003197, -0.00786, -0.000253, -0.005421, -0.001096, 0.005552, 0.003983, 0.000156, -0.007032, 0.000543, -7e-06, -0.00711, 0.00131, -0.007437, 0.008582, -0.002538, -0.004814, -0.007829, -0.003522, 0.000748, 0.006839, 0.006531, -0.002155, 0.006514, -0.003631, -0.005458, 0.0048, 0.008095, -0.001388, 0.004537, -0.001521, -0.004374, 0.001725, -0.004184, 0.007366, 0.009598, -0.014422, 0.003961, 0.005576, -0.003455, -0.011704, 0.005735, -0.013223, -0.017447, -0.001686, 0.012425, 0.000465, -0.017101, 0.015062, -0.019307, -0.001521, 0.007728, 0.020593, 0.001191, 0.005405, 0.005488, -0.006351, 0.02193, -0.018096, -0.01844, -0.000895, 0.001741, 0.015824, -0.0208, -0.012723, 0.020535, -0.007679, 0.000723, -0.008507, 0.008934, -0.013911, -0.009534, 0.001901, 0.014376, 0.00451, 0.012601, -0.008674, 0.006522, 0.003437, -0.016578, -0.012645, -0.004836, 0.004463, 0.004051, 0.004277, -0.005032, 0.010054, -0.012289, -0.014064, -0.016276, 0.015317, 0.0143, -0.013335, -0.003572, -0.004252, 0.005889, 0.016004, 0.006984, 0.006329, -0.012961, 0.006105, 0.001634, 0.013798, -0.007929, -0.00711, 0.008545, -0.003086, 0.001241, 0.009719, -0.011203, 0.004552, 0.005786, -0.010942, -0.007319, -0.003529, -0.000758, 0.004267, 0.008741, 0.009642, 0.000406, 0.007621, -0.008316, -0.007687, -0.006554, 0.00624, -0.007046, -0.00232, -0.003513, 0.003565, 0.004183, 0.004077, -0.008668, -0.010826, 0.008687, -0.004778, 0.010408, -0.001642, -0.003775, -0.006295, -0.001482, 0.005287, -7.3e-05, -0.003571, 0.005591, -0.003292, 0.000633, -0.005892, -0.004309, 0.000549, 0.000522, -0.003196, -0.000243, 0.002454, -0.000651, 0.001515, 0.004402, 0.004704, 0.004343, 0.001576, 0.004537, 0.003851, 0.004641, -0.002143, 0.004008, 7.1e-05, -0.003099, 0.003514, 0.000321, 0.004565, -0.004316, -0.00021, -0.004243, 0.00518, 0.002891, -0.003799, -0.005037, -0.015688, 0.017647, 0.001533, 0.007458, 0.017103, 0.007733, -0.015076, -0.007658, 0.01793, -0.002536, 0.009099, -0.015842, -0.010017, 0.004086, -0.008515, 0.010714, 0.007998, 0.005535, 0.000169, 0.016367, -0.002533, -0.000826, 0.014855, 0.015301, -0.011674, 0.012167, 0.002844, 0.007375, 0.002787, -0.006971, -0.018333, -0.012266, -0.001741, 0.011874, -0.006475, 0.008433, -0.004118, 0.011866, -0.011177, 0.000475, 0.01334, 0.004578, -0.010324, -0.002708, -0.002408, -0.003372, 0.007167, 0.004382, 0.013645, 0.001504, 0.010295, -0.003709, -0.011654, 0.00461, 0.002195, 0.011567, -0.004009, -0.007587, 0.002331, 0.012531, -0.01071, 0.007839, -0.006291, -0.001982, 0.008699, 0.011954, -0.010468, 1.8e-05, -0.004018, 0.00716, 0.000795, 0.000232, 0.001479, -0.003683, -0.005553, -0.002737, -0.00013, -0.000337, 0.007712, -0.004711, 0.000195, -0.003238, -0.005763, -0.0056, 0.006792, -0.0007, -0.00409, 0.002119, 0.002408, 0.007002, 0.007491, 0.005978, 0.004624, 0.008548, 0.006219, -0.007224, 0.00553, 0.001174, 0.002781, 0.006556, -0.001668, -0.000177, -0.000946, -0.017046, -0.021436, 0.012686, 0.004958, -0.010415, 0.00352, -0.013337, -0.002539, 0.019396, 0.009674, -0.003035, 0.010445, 0.000349, -0.017652, -0.003648, 0.017954, -0.000148, -0.007589, 0.019595, -0.02184, 0.000397, -0.009029, -0.021086, 0.002854, -0.010454, 0.010579, -0.017437, 0.003496, 0.003889, -0.006808, -0.014107, -0.019232, -0.012263, -0.00513, -0.012701, -0.006959, -0.004941, 0.012164, -0.005358, 0.002853, -0.011988, 0.002421, -0.012162, 0.014388, 0.016543, -0.007155, -0.012201, 0.013559, 0.015507, -0.009142, -0.006558, 0.013987, -0.014963, 0.005602, -0.000831, -0.002236, 0.01605, 0.003431, 0.006526, 0.009461, -0.006995, -0.001828, 0.010539, -0.001823, -0.002387, -0.016143, -0.006082, 0.011568, -0.016446, 0.014625], "target": 0.1, "replications": 400}],
    ["term-structure-carry", "Volatility futures carry", "Trade volatility-index futures against the slope of their curve, sized by a stated spike. The threshold is chosen on earlier dates and scored on later ones after costs. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"spot": [15.6027, 16.1105, 17.1578, 16.6999, 17.0568, 16.0926, 15.1411, 14.1542, 13.7504, 15.2318, 16.3017, 15.2076, 13.9977, 15.0196, 14.9857, 13.6966, 14.4085, 15.3462, 14.6648, 14.9616, 15.8346, 15.3894, 15.9695, 14.842, 15.6947, 15.3285, 14.2435, 15.483, 16.943, 17.3466, 16.653, 17.5935, 16.902, 15.9, 14.5648, 15.9766, 16.4004, 16.1608, 16.1286, 14.8452, 14.1349, 14.5222, 15.4318, 15.0395, 14.2203, 13.61, 12.6076, 12.1271, 12.6931, 13.0646, 13.571, 14.5762, 14.7477, 15.989, 16.8526, 16.8814, 17.9241, 18.4808, 17.2371, 17.6988, 18.5416, 17.2008, 15.8928, 15.6638, 16.0069, 15.4332, 15.6187, 15.7005, 17.1554, 17.4386, 17.9179, 16.7488, 17.8748, 19.1943, 17.7313, 18.7258, 19.4969, 20.1019, 19.1267, 17.9344, 17.0966, 17.3847, 18.4386, 18.1916, 18.851, 19.9459, 19.5296, 18.7629, 18.6436, 19.8651, 19.3141, 19.2011, 19.2479, 19.6506, 19.5513, 19.7897, 18.3729, 17.2543, 18.2708, 17.3671, 17.0094, 17.0221, 17.9188, 18.7159, 17.9226, 18.8061, 19.1325, 19.3306, 20.1533, 18.6414, 18.0329, 18.175, 19.1405, 19.2402, 20.3752, 21.5966, 20.8513, 19.2982, 19.1647, 19.2846, 19.9494, 19.7096, 20.222, 19.5408, 20.5767, 20.3179, 19.395, 18.948, 19.6392, 20.1208, 20.3087, 21.2624, 21.2106, 20.5656, 19.4618, 18.1712, 19.3856, 18.5351, 19.0078, 17.9509, 18.1797, 17.8534, 18.0221, 19.1814, 19.7318, 20.1847, 21.0399, 19.6522, 19.3133, 19.7, 18.7028, 18.1436, 17.0212, 16.3226, 17.0188, 16.9382, 17.0958, 16.4981, 16.2236, 15.0055, 14.9658, 14.835, 13.9597, 14.0628, 14.946, 14.4997, 14.3271, 13.6086, 12.9078, 12.5847, 13.4975, 13.6784, 14.715, 16.2188, 16.782, 16.5703, 17.7509, 16.8428, 18.0394, 18.431, 18.1156, 16.794, 17.4623, 17.7436, 17.8933, 16.4641, 16.409, 15.3946, 16.3847, 16.749, 15.9693, 16.3466, 17.6422, 18.7302, 17.5881, 16.4527, 15.6779, 16.3334, 15.2786, 15.2916, 14.1593, 14.6345, 14.1443, 14.1357, 13.0966, 12.9767, 13.628, 13.9903, 13.3894, 14.1713, 14.6235, 15.7409, 17.0257, 17.2138, 17.9058, 17.5012, 17.4761, 16.3653, 16.7009, 18.022, 18.8573, 20.0965, 20.5966, 21.4823, 21.2497, 19.8402, 18.3815, 17.6226, 16.8046, 16.6735, 17.2146, 16.0155, 15.8183, 16.6665, 15.468, 15.4854, 16.9576, 17.5296, 17.968, 17.2795, 18.4727, 19.7887, 18.5825, 19.1783, 20.0408, 18.6196, 17.6429, 17.4318, 17.655, 18.9758, 18.8809, 18.0779, 17.693, 17.2392, 17.4301, 18.5428, 17.4876, 18.1727, 18.7647, 19.6095, 20.5815, 21.0098, 20.6259, 21.3962, 20.5341, 19.0434, 18.9404, 19.9489, 20.3573, 21.1337, 19.9998, 21.1347, 21.0049, 19.7571, 19.2293, 19.8823, 18.885, 18.3543, 17.06, 17.2081, 16.1181, 14.7996, 14.782, 15.7348, 15.3557, 15.2466, 15.1958, 14.2613, 14.7665, 14.6783, 16.1548, 16.5864, 16.8139, 17.8477, 16.4263, 15.7714, 15.5318, 14.412, 14.2739, 13.1281, 13.3298, 13.0674, 13.7024, 14.1147, 13.5692, 13.9847, 15.3946, 14.1133, 15.6463, 14.4143, 13.8429, 12.7956, 12.3321, 13.3565, 13.7875, 15.323, 15.1392, 14.7883, 14.2568, 13.7105, 12.8265, 12.1094, 13.3836, 12.3248, 11.8214, 12.6966, 13.0994, 13.0937, 11.929, 11.5277, 10.5777, 11.8091, 11.5212, 11.0817, 11.8114, 11.2276, 10.6077, 9.8429, 10.6869, 10.3491, 9.4927, 10.8806, 10.332, 10.3044, 11.1416, 12.7788, 12.467, 13.3596, 13.4505, 13.2347, 13.2155, 12.1801, 11.7724, 10.8982, 10.8312, 11.7734, 10.6535, 10.6212, 10.83, 11.5862, 11.6074, 12.0125, 13.311, 14.8783, 15.8415, 15.2362, 15.509, 15.5875, 14.7415, 15.6235, 16.7751, 16.1011, 16.5695, 15.6795, 15.2784, 14.8176, 14.2068, 13.7938, 13.1402, 12.3469, 12.5287, 13.3141, 14.0548, 15.1773, 13.8767, 15.2074, 14.8449, 14.5365, 14.7191, 15.0004, 15.8942, 15.8513, 16.4964, 15.5025, 16.3934, 16.9942, 18.3018, 19.1555, 18.7942, 17.661, 18.7296, 17.7904, 17.7886, 16.8016, 18.1203, 18.1518, 18.0508, 16.6183, 16.1888, 15.1582, 14.8391, 15.6386, 15.4132, 16.8901, 17.1464, 16.4948, 15.5003, 14.9946, 14.3918, 13.7496, 13.8797, 12.8784, 14.0885, 13.7187, 14.8078, 14.7683, 15.4437, 15.9183, 16.7518, 16.2475, 16.7368, 17.0018, 18.1464, 19.1652, 18.526, 18.007, 17.6499, 16.3178, 16.1571, 15.9163, 15.4244, 15.9648, 15.9105, 15.8146, 15.9006, 16.6053, 16.3927, 15.7158, 16.1221, 16.587, 16.5584, 16.7086, 17.4818, 17.2391, 17.9627, 17.1983, 16.5882, 16.687, 16.3171, 15.3568, 15.2168, 13.9152, 14.7507, 15.4944, 16.1922, 17.3461, 17.8452, 19.1753, 18.4233, 17.1428, 18.2126, 17.0906, 17.4428, 17.1761, 17.0694, 17.5328, 17.9592, 17.2691, 17.5518, 17.508, 17.7514, 18.8567, 19.4165, 19.259, 17.8812, 18.584, 18.419, 18.1354, 18.8872, 19.0699, 20.038, 19.6093, 18.5048, 17.0775, 17.9639, 19.2956, 19.4041, 19.6176, 20.481, 19.6901], "front": [17.6604, 17.8725, 18.4024, 18.0834, 18.2359, 17.5921, 16.9257, 16.2042, 15.8303, 16.7117, 17.3584, 16.4983, 15.5045, 16.1433, 15.9994, 14.8363, 15.2654, 15.9212, 15.1807, 15.2937, 15.9721, 17.5445, 17.7941, 17.0866, 17.499, 17.2072, 16.4646, 17.1394, 17.9919, 18.1962, 17.672, 18.2555, 17.7086, 16.9033, 15.7988, 16.7736, 17.0168, 16.7257, 16.5957, 15.3418, 14.5283, 14.7102, 17.5675, 17.2775, 16.7334, 16.287, 15.5876, 15.1741, 15.3957, 15.5058, 15.7123, 16.2688, 16.2792, 17.0564, 17.6037, 17.5538, 18.2951, 18.6946, 17.6226, 17.9493, 18.6422, 17.367, 16.028, 17.6936, 17.8149, 17.4225, 17.4548, 17.4286, 18.2401, 18.3616, 18.6169, 17.8029, 18.4976, 19.3671, 18.3009, 18.981, 19.5352, 19.9965, 19.2154, 18.2037, 17.4302, 17.6092, 18.5131, 18.2385, 19.4258, 20.0033, 19.75, 19.2829, 19.1804, 19.8924, 19.5338, 19.4394, 19.447, 19.6974, 19.6151, 19.7712, 18.7216, 17.8363, 18.566, 17.7963, 17.4328, 17.366, 18.086, 18.7699, 17.9799, 19.4013, 19.5514, 19.6369, 20.0912, 19.1792, 18.7752, 18.8219, 19.4006, 19.4419, 20.1871, 21.0354, 20.5295, 19.4019, 19.2836, 19.358, 19.8788, 19.683, 20.1245, 19.5343, 20.4929, 20.2829, 19.7214, 19.4489, 19.8123, 20.0723, 20.1716, 20.7444, 20.7191, 20.3141, 19.5878, 18.6978, 19.5, 18.875, 19.1884, 18.364, 18.4947, 18.1886, 18.2768, 19.2274, 19.7048, 20.1299, 20.9772, 19.8612, 19.6518, 19.8468, 19.2479, 18.8829, 18.1583, 17.6642, 18.0405, 17.9275, 17.9712, 17.4948, 17.224, 16.2455, 16.1025, 15.8817, 15.0485, 14.9773, 15.5762, 15.0333, 14.7062, 13.8318, 16.1957, 15.9137, 16.3227, 16.3268, 16.842, 17.669, 17.9513, 17.753, 18.4621, 17.8003, 18.5651, 18.8007, 18.5324, 17.4876, 17.9343, 18.1, 18.1694, 16.8849, 16.7381, 15.6946, 16.501, 18.2834, 17.794, 17.9415, 18.6313, 19.232, 18.5039, 17.7454, 17.1809, 17.5296, 16.7434, 16.6569, 15.7495, 15.9728, 15.4803, 15.3354, 14.3524, 14.0723, 14.44, 14.5785, 13.8379, 14.3727, 17.1282, 17.6672, 18.3273, 18.3822, 18.7413, 18.451, 18.385, 17.6216, 17.7714, 18.597, 19.1331, 19.9903, 20.3566, 21.0393, 20.8932, 19.7908, 18.5763, 17.8836, 17.0913, 16.8788, 17.299, 17.8847, 17.7102, 18.1232, 17.3672, 17.3006, 18.1195, 18.4185, 18.6489, 18.152, 18.9016, 19.78, 18.909, 19.3138, 19.9472, 18.8384, 18.0188, 17.7848, 17.9116, 19.0298, 18.9227, 18.1291, 18.7964, 18.4995, 18.5571, 19.1549, 18.4924, 18.8604, 19.1904, 19.7012, 20.3244, 20.6158, 20.3614, 20.9187, 20.3107, 19.1917, 19.0891, 19.8785, 20.2227, 20.9104, 19.9441, 21.0096, 20.9435, 19.9182, 19.6052, 19.9504, 19.3538, 19.0083, 18.182, 18.2176, 17.4632, 16.5205, 16.4078, 16.9647, 16.6041, 16.4228, 16.2768, 15.4335, 15.6991, 15.4902, 16.6183, 16.8964, 17.0088, 17.9078, 18.108, 17.6841, 17.4785, 16.7533, 16.5795, 15.7845, 15.7936, 15.5076, 15.7987, 15.957, 15.4608, 15.6248, 16.5316, 15.4567, 16.5156, 15.4151, 14.7941, 13.7224, 13.0979, 13.8075, 14.0038, 17.5084, 17.3329, 17.0561, 16.663, 16.2441, 15.6006, 15.0309, 15.7103, 14.8924, 14.4074, 14.8548, 14.9924, 14.8398, 13.802, 13.2979, 12.321, 13.0993, 12.6238, 11.9815, 12.3768, 11.5423, 14.9457, 14.3905, 14.7257, 14.3911, 13.7335, 14.414, 13.92, 13.7364, 14.114, 15.0543, 14.6954, 15.1783, 15.1021, 14.7912, 14.6165, 13.6133, 13.0686, 12.0867, 11.7579, 12.3417, 10.9903, 14.953, 14.9389, 15.2367, 15.1227, 15.2334, 15.896, 16.7614, 17.2858, 16.8078, 16.8991, 16.8624, 16.1653, 16.7, 17.4733, 16.8708, 17.1532, 16.3246, 15.8627, 15.3171, 14.5948, 14.0099, 16.3221, 15.7816, 15.7722, 16.1149, 16.4491, 17.0339, 16.1354, 16.8794, 16.5503, 16.242, 16.2594, 16.3503, 16.899, 16.7734, 17.1797, 16.2926, 16.9195, 17.3419, 18.428, 19.1769, 18.8179, 18.779, 19.3276, 18.7618, 18.7164, 18.0841, 18.8285, 18.8074, 18.702, 17.717, 17.3584, 16.5643, 16.2351, 16.711, 16.4415, 17.4873, 17.6184, 17.004, 16.0541, 15.4751, 14.7661, 13.9673, 16.724, 16.0769, 16.6585, 16.3502, 16.8972, 16.7846, 17.1148, 17.3351, 17.8049, 17.398, 17.6605, 17.7798, 18.555, 19.2839, 18.7653, 18.3124, 17.9666, 16.7588, 16.5131, 16.1777, 15.5777, 17.8572, 17.7614, 17.6392, 17.6187, 17.9672, 17.775, 17.2849, 17.4657, 17.6964, 17.6081, 17.641, 18.1227, 17.8878, 18.373, 17.7281, 17.1682, 17.1642, 16.7582, 15.7986, 15.53, 14.1265, 17.1974, 17.5302, 17.8537, 18.4591, 18.7052, 19.4717, 18.9771, 18.12, 18.7659, 17.9677, 18.1508, 17.9043, 17.7631, 18.0473, 18.3225, 17.7174, 17.8848, 17.7848, 17.9366, 18.9003, 19.4163, 19.6475, 18.8562, 19.2127, 19.0829, 18.878, 19.2961, 19.3812, 19.9759, 19.6848, 18.9232, 17.8972, 18.4671, 19.4, 19.4649, 19.6181, 20.3076, 19.6667], "second": [18.8889, 19.0299, 19.3838, 19.1618, 19.2573, 18.8243, 18.3834, 17.9143, 17.6775, 18.2463, 18.6559, 18.1152, 17.5035, 17.9037, 17.8223, 17.1357, 17.4043, 17.7981, 17.3833, 17.4621, 17.8522, 18.8093, 18.9765, 18.4931, 18.7692, 18.5715, 18.0787, 18.5235, 19.0762, 19.2013, 18.8589, 19.2224, 18.8716, 18.3682, 17.6931, 18.2897, 18.4356, 18.2633, 18.1893, 17.4753, 17.0315, 17.1542, 18.8252, 18.6242, 18.254, 17.9549, 17.4918, 17.2253, 17.3801, 17.4603, 17.6015, 17.9637, 17.9743, 18.464, 18.8012, 18.7657, 19.2084, 19.4358, 18.7909, 18.9744, 19.3612, 18.6283, 17.8832, 18.9117, 18.9906, 18.7205, 18.7395, 18.7191, 19.2528, 19.325, 19.4825, 18.9479, 19.3855, 19.9245, 19.2418, 19.6526, 19.9765, 20.2356, 19.7463, 19.1327, 18.6733, 18.7709, 19.273, 19.106, 20.101, 20.4827, 20.296, 19.9677, 19.887, 20.3454, 20.0937, 20.0171, 20.0069, 20.1509, 20.0811, 20.1607, 19.4922, 18.9383, 19.3719, 18.9003, 18.6793, 18.6361, 19.0434, 19.4174, 18.9629, 20.0842, 20.1746, 20.2195, 20.5108, 19.8861, 19.6067, 19.6268, 19.9919, 20.0036, 20.4633, 20.9782, 20.6347, 19.9128, 19.8227, 19.8501, 20.1418, 20.003, 20.236, 19.871, 20.3866, 20.2369, 20.3039, 20.1047, 20.3381, 20.4981, 20.5477, 20.9089, 20.8709, 20.5857, 20.0976, 19.5133, 20.0084, 19.6006, 19.7808, 19.2608, 19.3289, 19.1342, 19.1757, 19.7157, 19.9685, 20.1824, 20.621, 20.3999, 20.243, 20.3615, 19.9442, 19.6886, 19.1987, 18.8676, 19.1078, 19.0282, 19.0497, 18.742, 18.5687, 17.9616, 17.8788, 17.7512, 17.2622, 17.2349, 17.598, 17.2991, 17.1316, 16.6682, 17.8833, 17.6944, 17.976, 17.9816, 18.328, 18.8751, 19.0559, 18.921, 19.3726, 18.9407, 19.418, 19.5542, 19.3753, 18.7252, 18.9905, 19.0813, 19.1126, 18.3571, 18.2732, 17.6876, 18.1448, 19.3166, 18.9764, 19.0718, 19.5299, 19.9213, 19.4273, 18.9209, 18.5491, 18.7719, 18.2665, 18.2128, 17.6472, 17.793, 17.4985, 17.4214, 16.8472, 16.7025, 16.939, 17.0391, 16.6432, 16.9675, 18.5235, 18.8899, 19.333, 19.3626, 19.5942, 19.3923, 19.3403, 18.8356, 18.9277, 19.449, 19.7767, 20.2977, 20.503, 20.8957, 20.777, 20.0893, 19.3519, 18.9363, 18.475, 18.3537, 18.5863, 19.0429, 18.9192, 19.1948, 18.6806, 18.6337, 19.1731, 19.3623, 19.5033, 19.1728, 19.6432, 20.1852, 19.6218, 19.8583, 20.2283, 19.5364, 19.0329, 18.8864, 18.9525, 19.5827, 19.5034, 19.0455, 19.6689, 19.4574, 19.4885, 19.8817, 19.4283, 19.663, 19.8685, 20.1873, 20.572, 20.7368, 20.5524, 20.878, 20.4746, 19.7666, 19.6877, 20.1416, 20.3204, 20.6919, 20.1052, 20.6773, 20.6024, 20.4391, 20.2112, 20.4316, 20.0154, 19.7722, 19.2144, 19.2305, 18.7326, 18.122, 18.0524, 18.4072, 18.1813, 18.0712, 17.9853, 17.4806, 17.65, 17.5366, 18.2024, 18.3637, 18.4268, 18.923, 19.1962, 18.9014, 18.7584, 18.2681, 18.153, 17.6289, 17.6411, 17.4614, 17.6571, 17.7648, 17.4574, 17.5692, 18.1384, 17.4841, 18.1339, 17.4807, 17.1271, 16.5228, 16.1931, 16.6261, 16.7634, 18.7846, 18.662, 18.4724, 18.2075, 17.9294, 17.5073, 17.1409, 17.5932, 17.0734, 16.7763, 17.0746, 17.174, 17.0926, 16.4729, 16.1912, 15.6362, 16.1302, 15.8856, 15.5551, 15.8213, 15.4017, 17.0251, 16.6558, 16.895, 16.6811, 16.2557, 16.7227, 16.4125, 16.3102, 16.572, 17.189, 16.974, 17.2902, 17.2548, 17.0774, 16.9873, 16.4066, 16.1121, 15.5741, 15.4273, 15.8016, 15.0963, 17.0301, 17.0297, 17.2408, 17.1726, 17.2556, 17.7027, 18.2757, 18.6173, 18.307, 18.3658, 18.3426, 17.9071, 18.2425, 18.7165, 18.3484, 18.5169, 18.0274, 17.7642, 17.4612, 17.069, 16.7667, 17.9701, 17.6043, 17.6033, 17.8392, 18.066, 18.4552, 17.8652, 18.3531, 18.1412, 17.9466, 17.9617, 18.0227, 18.3655, 18.2888, 18.5349, 18.0039, 18.3774, 18.6221, 19.2389, 19.6464, 19.4265, 19.6569, 20.022, 19.6271, 19.5871, 19.156, 19.6419, 19.6173, 19.5378, 18.8927, 18.6588, 18.1543, 17.9507, 18.2494, 18.0859, 18.7206, 18.7942, 18.4271, 17.8752, 17.5515, 17.1653, 16.7432, 18.246, 17.8056, 18.2033, 17.9973, 18.3648, 18.2903, 18.5074, 18.6493, 18.9492, 18.6841, 18.8467, 18.9161, 19.3893, 19.823, 19.4923, 19.208, 18.9933, 18.2839, 18.1446, 17.9593, 17.6341, 19.024, 18.9541, 18.8671, 18.8496, 19.0781, 18.9453, 18.619, 18.7342, 18.8794, 18.8181, 18.8343, 19.1304, 18.9768, 19.2663, 18.866, 18.5258, 18.5213, 18.2836, 17.7363, 17.595, 16.8313, 18.571, 18.7965, 19.0124, 19.4142, 19.5701, 20.0673, 19.7286, 19.1595, 19.5682, 19.0475, 19.1563, 18.994, 18.8997, 19.0672, 19.2249, 18.8532, 18.9452, 18.879, 18.9581, 19.4908, 19.7575, 20.2532, 19.7006, 19.9323, 19.8334, 19.6853, 19.9511, 19.9936, 20.3658, 20.16, 19.6571, 18.9961, 19.3457, 19.9116, 19.9335, 20.0072, 20.3974, 19.9934], "days_to_expiry": [21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5], "replications": 400}],
    ["variance-carry", "Selling variance against a forecast", "Sell variance only when the quote is dear against a forecast made from past data, in separate periods sized by a stated stress. The later record must also absorb the worst period in the history. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"returns": [-0.005989, -0.000164, 0.001865, 0.000673, 0.002234, 0.003327, -0.004632, -0.00218, 0.00335, -0.000192, 0.002058, 0.005712, 0.004457, -0.003693, -0.002776, 0.005763, 0.005304, 0.003582, 0.003296, 0.001573, -0.003826, -0.000383, 0.004553, 0.003275, 0.005555, -0.000926, 0.003039, -0.00387, -0.003832, -0.005339, -0.001368, -0.005995, 0.001761, -0.004673, -0.003449, -0.004595, -0.009481, -0.007146, -0.00817, 0.013101, 0.018903, 0.008609, 0.003152, 0.005492, -0.012077, 0.007219, 0.016941, 0.01416, -0.01284, 0.019141, -0.002217, -0.002511, -0.00833, 0.009466, -0.007278, 0.01467, 0.019046, 0.015133, -0.009108, 0.007135, 0.006163, 0.008538, 0.00539, 0.008846, 0.007234, -0.014502, -0.00848, -0.013321, -0.014969, 0.001133, 0.004779, -0.009408, 0.00671, 0.003881, 0.009236, 0.006575, -0.010057, 0.01347, 0.009111, 0.007878, -0.005589, 0.003443, 0.004372, 0.005494, 0.000344, 0.002205, -0.009076, -0.011314, -0.008763, -0.001243, 0.007182, -0.005184, 0.007356, -0.010065, -0.010753, -0.011488, -0.006969, 0.012128, 0.002, 0.012175, -0.010398, -0.008339, 0.004001, 0.011294, -0.00935, 0.004277, 0.000847, -0.006263, 0.00635, -0.007187, -0.003511, -0.006515, -0.000807, -0.001199, 0.003733, 0.004981, 0.008244, 0.002047, -0.008575, -0.004297, 0.003389, -0.006591, 0.008661, 0.005395, -0.006438, 0.005574, -0.006887, 0.006533, -0.001795, -0.007262, 0.008077, 0.0058, 0.008611, -0.007805, 0.008646, -3.9e-05, -0.007804, -0.001495, -0.006431, 0.001207, -0.002, -0.005027, -0.010136, 0.018135, -0.01263, -0.016749, 0.007015, 0.020094, 0.010211, 0.007527, -0.005755, 0.009269, 0.001435, -0.009428, 0.004806, 0.001877, -0.017128, -0.004791, -0.014721, -0.002461, 0.005073, -0.0086, 0.007776, 0.016662, 0.017173, -0.007202, -0.014693, -0.017883, 0.00026, 0.014605, 0.006276, -0.009122, 0.018159, 0.018774, -0.007495, -0.004077, -0.008549, 0.000972, -0.01519, -0.015895, 0.016612, -0.013594, -0.00571, -0.012048, 0.011424, -0.01339, -0.003255, -0.015727, -0.014479, -0.000865, -0.008218, -0.000178, 0.01046, -0.007441, 0.012824, -0.011779, 0.003297, -0.008039, -0.000723, 0.005372, -0.005294, -0.00397, -0.006132, 0.01456, 0.006734, 0.001851, -0.005743, -0.000127, -0.01008, -0.014879, -0.008144, -0.010215, -0.001112, -0.006445, -0.008809, -0.005936, -0.007908, -0.00101, -0.005034, -0.007314, -0.004228, -0.010276, 0.010327, 0.000317, -0.002174, 0.001303, -0.000147, -0.010596, 0.001834, -0.010049, 0.007213, 0.006641, 0.005478, -0.00129, -0.005689, 0.008504, -0.002399, -0.002454, -0.007482, -0.003886, -0.00386, -0.000343, 0.002309, 0.005737, -0.005681, 0.001791, -0.001707, 0.002897, 0.001559, 0.004136, -0.002496, 0.004359, 0.005624, -0.001992, -0.005031, -0.005691, -0.003997, 0.00569, 0.00238, 0.000743, -0.002472, -0.003378, -0.004098, 0.005005, 0.001003, 0.001607, 0.001392, -0.000227, -0.001915, -0.000327, -0.002952, -0.003959, -0.005267, 0.004091, 0.003151, -0.001899, 0.003211, -0.001225, -0.004175, 0.003966, 0.017258, -0.018842, 0.001018, 0.013783, -0.018413, 0.017264, 0.00537, 0.012585, -0.013136, 0.001865, -0.01356, -0.002067, 0.009018, -0.017084, 0.010618, 0.003588, 0.006826, -0.001323, -0.001724, 0.007397, -0.009785, -0.002275, 0.002175, 0.010453, -0.001889, -0.00578, 0.001292, 0.000956, 0.017386, 0.017057, -0.000234, 0.00841, -0.006173, 0.009516, 0.008672, 0.011807, 0.009168, -0.000976, -0.011332, -5e-06, 0.012794, -0.008827, -0.007763, 0.005762, 0.011203, -0.009752, -0.000815, 0.003947, -0.008409, 0.008732, 0.002007, -0.008901, 0.004547, 0.012732, -0.008887, 0.006286, -0.011918, 0.005288, -0.008388, 0.009398, 0.012757, 0.005747, 0.010085, 0.010233, -0.004977, -0.00281, -0.001078, -0.000813, -0.011939, 0.002762, 0.000791, -0.003197, -0.00786, -0.000253, -0.005421, -0.001096, 0.005552, 0.003983, 0.000156, -0.007032, 0.000543, -7e-06, -0.00711, 0.00131, -0.007437, 0.008582, -0.002538, -0.004814, -0.007829, -0.003522, 0.000748, 0.006839, 0.006531, -0.002155, 0.006514, -0.003631, -0.005458, 0.0048, 0.008095, -0.001388, 0.004537, -0.001521, -0.004374, 0.001725, -0.004184, 0.007366, 0.009598, -0.014422, 0.003961, 0.005576, -0.003455, -0.011704, 0.005735, -0.013223, -0.017447, -0.001686, 0.012425, 0.000465, -0.017101, 0.015062, -0.019307, -0.001521, 0.007728, 0.020593, 0.001191, 0.005405, 0.005488, -0.006351, 0.02193, -0.018096, -0.01844, -0.000895, 0.001741, 0.015824, -0.0208, -0.012723, 0.020535, -0.007679, 0.000723, -0.008507, 0.008934, -0.013911, -0.009534, 0.001901, 0.014376, 0.00451, 0.012601, -0.008674, 0.006522, 0.003437, -0.016578, -0.012645, -0.004836, 0.004463, 0.004051, 0.004277, -0.005032, 0.010054, -0.012289, -0.014064, -0.016276, 0.015317, 0.0143, -0.013335, -0.003572, -0.004252, 0.005889, 0.016004, 0.006984, 0.006329, -0.012961, 0.006105, 0.001634, 0.013798, -0.007929, -0.00711, 0.008545, -0.003086, 0.001241, 0.009719, -0.011203, 0.004552, 0.005786, -0.010942, -0.007319, -0.003529, -0.000758, 0.004267, 0.008741, 0.009642, 0.000406, 0.007621, -0.008316, -0.007687, -0.006554, 0.00624, -0.007046, -0.00232, -0.003513, 0.003565, 0.004183, 0.004077, -0.008668, -0.010826, 0.008687, -0.004778, 0.010408, -0.001642, -0.003775, -0.006295, -0.001482, 0.005287, -7.3e-05, -0.003571, 0.005591, -0.003292, 0.000633, -0.005892, -0.004309, 0.000549, 0.000522, -0.003196, -0.000243, 0.002454, -0.000651, 0.001515, 0.004402, 0.004704, 0.004343, 0.001576, 0.004537, 0.003851, 0.004641, -0.002143, 0.004008, 7.1e-05, -0.003099, 0.003514, 0.000321, 0.004565, -0.004316, -0.00021, -0.004243, 0.00518, 0.002891, -0.003799, -0.005037, -0.015688, 0.017647, 0.001533, 0.007458, 0.017103, 0.007733, -0.015076, -0.007658, 0.01793, -0.002536, 0.009099, -0.015842, -0.010017, 0.004086, -0.008515, 0.010714, 0.007998, 0.005535, 0.000169, 0.016367, -0.002533, -0.000826, 0.014855, 0.015301, -0.011674, 0.012167, 0.002844, 0.007375, 0.002787, -0.006971, -0.018333, -0.012266, -0.001741, 0.011874, -0.006475, 0.008433, -0.004118, 0.011866, -0.011177, 0.000475, 0.01334, 0.004578, -0.010324, -0.002708, -0.002408, -0.003372, 0.007167, 0.004382, 0.013645, 0.001504, 0.010295, -0.003709, -0.011654, 0.00461, 0.002195, 0.011567, -0.004009, -0.007587, 0.002331, 0.012531, -0.01071, 0.007839, -0.006291, -0.001982, 0.008699, 0.011954, -0.010468, 1.8e-05, -0.004018, 0.00716, 0.000795, 0.000232, 0.001479, -0.003683, -0.005553, -0.002737, -0.00013, -0.000337, 0.007712, -0.004711, 0.000195, -0.003238, -0.005763, -0.0056, 0.006792, -0.0007, -0.00409, 0.002119, 0.002408, 0.007002, 0.007491, 0.005978, 0.004624, 0.008548, 0.006219, -0.007224, 0.00553, 0.001174, 0.002781, 0.006556, -0.001668, -0.000177, -0.000946, -0.017046, -0.021436, 0.012686, 0.004958, -0.010415, 0.00352, -0.013337, -0.002539, 0.019396, 0.009674, -0.003035, 0.010445, 0.000349, -0.017652, -0.003648, 0.017954, -0.000148, -0.007589, 0.019595, -0.02184, 0.000397, -0.009029, -0.021086, 0.002854, -0.010454, 0.010579, -0.017437, 0.003496, 0.003889, -0.006808, -0.014107, -0.019232, -0.012263, -0.00513, -0.012701, -0.006959, -0.004941, 0.012164, -0.005358, 0.002853, -0.011988, 0.002421, -0.012162, 0.014388, 0.016543, -0.007155, -0.012201, 0.013559, 0.015507, -0.009142, -0.006558, 0.013987, -0.014963, 0.005602, -0.000831, -0.002236, 0.01605, 0.003431, 0.006526, 0.009461, -0.006995, -0.001828, 0.010539, -0.001823, -0.002387, -0.016143, -0.006082, 0.011568, -0.016446, 0.014625], "implied": [0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.058847, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.194049, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.143726, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.085001, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.220814, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.171103, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.111156, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.062972, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.060222, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.20734, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.198479, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.13731, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.09096, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.086987, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.235939, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.225856, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.163464, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.118947, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.113753, 0.121544, 0.121544, 0.121544, 0.121544, 0.121544, 0.121544, 0.121544, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.064347, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.061597, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.189619, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.20291, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.146935, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.140518, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.150143, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.092946, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.088973, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.215773, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.230897, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.174922, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.167284, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741, 0.178741], "replications": 400}],
    ["smile-outliers", "Option quotes out of line", "Fit each expiry without one strike at a time and flag bids above or asks below the fit. Stale quotes also look out of line. Research estimate on the inputs you supply; no order, allocation or trading approval.", {"slices": [{"ttm": 0.25, "log_moneyness": [-0.3, -0.25, -0.2, -0.15, -0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3], "bid_volatilities": [0.2647, 0.249875, 0.2368, 0.223475, 0.2285, 0.204075, 0.198, 0.193675, 0.1891, 0.188275, 0.1872, 0.189875, 0.1943], "ask_volatilities": [0.2687, 0.253875, 0.2408, 0.227475, 0.2325, 0.208075, 0.202, 0.197675, 0.1931, 0.192275, 0.1912, 0.193875, 0.1983]}, {"ttm": 0.5, "log_moneyness": [-0.3, -0.25, -0.2, -0.15, -0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3], "bid_volatilities": [0.2747, 0.259875, 0.2468, 0.233475, 0.2239, 0.214075, 0.208, 0.203675, 0.1875, 0.198275, 0.1972, 0.199875, 0.2043], "ask_volatilities": [0.2787, 0.263875, 0.2508, 0.237475, 0.2279, 0.218075, 0.212, 0.207675, 0.1915, 0.202275, 0.2012, 0.203875, 0.2083]}]}],
  ];
  // END GENERATED QUANT ANALYTICS
  const boundedKind = (key) => `workspace-research-family-${key}`;
  const isBoundedKind = (kind) => kind.startsWith("workspace-research-family-");
  for (const [key] of boundedFamilies) workspaceActions[boundedKind(key)] = "research-model";
  workspaceActions["workspace-options-overlay-replay"] = "options-overlay-replay";
  Object.assign(workspaceActions, { "workspace-economic-research": "economic-research", "workspace-economic-replay": "economic-replay", "workspace-microstructure-admit": "microstructure-admit", "workspace-microstructure-research": "microstructure-research", "workspace-microstructure-replay": "microstructure-replay", "workspace-funded-risk": "funded-risk", "workspace-funded-risk-replay": "funded-risk-replay", "workspace-funded-loss-screen": "funded-loss-screen", "workspace-funded-delta-bands": "funded-delta-bands" });
  for (const operation of ["initialize", "register", "reserve", "dispatch", "fill", "cancel", "mark", "settle", "state", "replay", "period"]) workspaceActions["workspace-funded-" + operation] = "funded-account";
  Object.assign(workspaceActions, { "workspace-lifecycle-configure": "funded-lifecycle", "workspace-lifecycle-split": "funded-lifecycle", "workspace-lifecycle-dividend": "funded-lifecycle", "workspace-lifecycle-apply": "funded-lifecycle", "workspace-lifecycle-state": "funded-lifecycle", "workspace-lifecycle-replay": "funded-lifecycle", "workspace-statement-admit": "statement-admit", "workspace-statement-reconcile": "statement-reconcile", "workspace-statement-replay": "statement-replay", "workspace-observed-fetch": "observed-reference", "workspace-observed-admit": "observed-reference", "workspace-observed-research": "observed-reference", "workspace-observed-replay": "observed-reference" });
  workspaceActions["workspace-observed-evaluate"] = "observed-reference";
  workspaceActions["workspace-observed-evaluation-replay"] = "observed-reference";
  workspaceActions["workspace-lifecycle-accrue"] = "funded-lifecycle";
  workspaceActions["workspace-lifecycle-dividend-revise"] = "funded-lifecycle";
  workspaceActions["workspace-lifecycle-dividend-cancel"] = "funded-lifecycle";
  workspaceActions["workspace-funded-factor-risk"] = "funded-risk";
  for (const operation of ["fetch", "admit", "replay"]) workspaceActions["workspace-equity-" + operation] = "equity-reference";
  workspaceActions["workspace-compare-outcomes"] = "research-strategy";
  workspaceActions["workspace-exit-capacity"] = "research-strategy";
  workspaceActions["workspace-compare-outcomes-replay"] = "research-strategy";
  workspaceActions["workspace-schedule-outcome-replay"] = "research-strategy";
  workspaceActions["workspace-schedule-recovery"] = "research-strategy";
  workspaceActions["workspace-schedule-outcome"] = "research-strategy";
  workspaceActions["workspace-ensemble-schedule"] = "research-strategy";
  workspaceActions["workspace-funded-fx-rates"] = "observed-reference";
  workspaceActions["workspace-funded-translation"] = "funded-account";
  workspaceActions["workspace-model-holdout"] = "research-signals";
  workspaceActions["workspace-model-overlap"] = "research-signals";
  workspaceActions["workspace-model-trials"] = "research-signals";
  workspaceActions["workspace-model-deletion"] = "research-signals";
  workspaceActions["workspace-model-budget"] = "research-signals";
  const nominatedRuns = new Map();
  const workflowReferences = { prior_outcome_id: null, matched_id: null, earlier_path_id: null, latest_path_id: null, xbrl_base_record_id: null, xbrl_latest_record_id: null, financial_investigation_id: null, calculator_covariance_id: null, calculator_record_id: null, financial_snapshot_id: null, financial_passage_id: null, financial_verification_id: null, financial_document_id: null, financial_base_document_id: null, financial_record_id: null, financial_watch_id: null, equity_snapshot_id: null, lifecycle_action_hash: null, statement_hash: null, statement_report_id: null, observed_snapshot_id: null, observed_report_id: null, observed_evaluation_id: null, funded_snapshot_id: null, funded_risk_id: null, economic_report_id: null, microstructure_snapshot_id: null, route_report_id: null, microstructure_report_id: null, checkpoint_id: null, overlay_id: null, dataset_id: null, run_id: null, allocation_id: null, pair_run_id: null, options_snapshot_id: null, options_run_id: null, signal_id: null, screen_id: null, findings_id: null, monitor_id: null, enrichment_id: null, scan_id: null, structures_id: null, link_id: null, strategy_id: null, size_id: null, cost_id: null, rebalance_id: null, exposure_id: null, factor_rebalance_id: null, attribution_id: null, cycle_id: null, schedule_id: null, tick_id: null, prepared_client_ids: [] };
  const comparisonResults = [];

  workspaceActions["workspace-depth"] = "depth";
  const state = { section: sections[0], mode: "local", payload: null, rows: [], columns: [], sort: null, request: null, chart: null, points: [], projected: [], angle: -.55, tilt: .40, zoom: 1, dimension: 3, drag: null };
  const motionPreference = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: true };
  state.orbit = !motionPreference.matches;
  let orbitFrame = null, orbitLast = null;
  const numberFormat = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 7 });
  const ACRONYMS = { var: "VaR", es: "ES", nav: "NAV", pnl: "P&L", usd: "USD", id: "ID", ml: "ML", etf: "ETF", ols: "OLS", adf: "ADF", sma: "SMA", ema: "EMA", vwap: "VWAP", rsi: "RSI", macd: "MACD", atr: "ATR", api: "API", url: "URL", utc: "UTC", gi: "GI" };
  const human = (value) => String(value).replace(/_/g, " ").replace(/\b\w+/g, (word) => ACRONYMS[word.toLowerCase()] || word.charAt(0).toUpperCase() + word.slice(1));
  const METRIC_LABELS = {
    historical_var_95_currency: ["Historical VaR (95%)", "One-day loss quantile · currency units"],
    historical_es_95_currency: ["Historical ES (95%)", "Mean loss beyond VaR · currency units"],
    synthetic_nav: ["Synthetic NAV", "Notional portfolio value · currency units"],
    holding_period_days: ["Holding period", "Days"],
    smoothed_uses_future_observations: ["Smoother uses future data", "Offline diagnostic only; not a tradable signal"],
    kalman_log_likelihood: ["Kalman log-likelihood", null],
  };
  const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
  function scalarTag(value) {
    if (!isObject(value) || Object.keys(value).length !== 1) return null;
    if (typeof value.$integer === "string" && /^-?\d+$/.test(value.$integer)) return value.$integer;
    if (typeof value.$decimal === "string" && /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(value.$decimal)) return value.$decimal;
    return null;
  }
  function exactNumericOrder(left, right) {
    // Compare tagged decimals/integers by sign, decimal order, and significand.
    // Exponents are compared as BigInt; no expanded zero strings or binary64
    // conversion can round an identity or allocate an exponent-sized buffer.
    const parts = (value) => {
      const tagged = scalarTag(value);
      const text = tagged !== null ? tagged : typeof value === "number" && Number.isFinite(value) ? String(value) : null;
      if (text === null) return null;
      const match = /^([+-]?)(\d*)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(text);
      if (!match) return null;
      const digits = (match[2] + (match[3] || "")).replace(/^0+/, "");
      if (!digits) return { sign: 0, digits: "", order: 0n };
      const exponent = BigInt(match[4] || "0") - BigInt((match[3] || "").length);
      return { sign: match[1] === "-" ? -1 : 1, digits, order: BigInt(digits.length) + exponent };
    };
    const a = parts(left), b = parts(right);
    if (!a || !b) return null;
    if (a.sign !== b.sign) return a.sign < b.sign ? -1 : 1;
    if (!a.sign) return 0;
    if (a.order !== b.order) return (a.order < b.order ? -1 : 1) * a.sign;
    for (let index = 0; index < Math.max(a.digits.length, b.digits.length); index++) {
      const x = a.digits[index] || "0", y = b.digits[index] || "0";
      if (x !== y) return (x < y ? -1 : 1) * a.sign;
    }
    return 0;
  }
  function validContract(payload) {
    if (!isObject(payload) || payload.schema_version !== "1" || !validStates.has(payload.state) || !isObject(payload.provenance)) return false;
    if (typeof payload.provenance.source !== "string" || typeof payload.provenance.classification !== "string") return false;
    const hasData = ["AVAILABLE", "STALE"].includes(payload.state);
    if (hasData ? !isObject(payload.data) : payload.data !== null) return false;
    if (payload.state === "STALE" && typeof payload.provenance.as_of !== "string") return false;
    if (payload.state === "ERROR" && (!isObject(payload.error) || typeof payload.error.code !== "string" || typeof payload.error.message !== "string")) return false;
    if (payload.state === "AVAILABLE" && payload.error !== null) return false;
    return true;
  }
  function printable(value) {
    if (value === null || value === undefined) return "Unknown";
    if (typeof value === "number") return Number.isFinite(value) ? (Object.is(value, -0) ? "−0" : numberFormat.format(value)) : "Invalid numeric value";
    if (typeof value === "boolean") return value ? "Yes" : "No";
    if (scalarTag(value) !== null) return scalarTag(value);
    if (typeof value === "object") return JSON.stringify(value);
    return String(value);
  }
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function nav() {
    const fragment = document.createDocumentFragment();
    sections.forEach((section) => {
      const link = el("a", "nav-link");
      link.href = `#${section.id}`;
      link.title = section.label;
      link.setAttribute("aria-label", section.label);
      const icon = el("span", "nav-icon");
      icon.setAttribute("aria-hidden", "true");
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("viewBox", "0 0 24 24");
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", section.icon);
      svg.append(path);
      icon.append(svg);
      link.append(icon, el("span", "", section.label));
      fragment.append(link);
    });
    $("section-nav").append(fragment);
    const mark = $("nav-count");
    if (mark) mark.textContent = `01—${String(sections.length).padStart(2, "0")}`;
  }
  function selectSection() {
    const id = location.hash.slice(1);
    state.section = sections.find((section) => section.id === id) || sections[0];
    document.querySelectorAll(".nav-link").forEach((link) => {
      if (link.hash === `#${state.section.id}`) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    $("section-title").textContent = state.section.label;
    $("breadcrumb").textContent = state.section.label;
    $("section-description").textContent = state.section.description;
    document.title = `${state.section.label} · GIG Quant Terminal`;
    const intelligence = state.section.id === "global-intelligence";
    const charts = state.section.id === "charts";
    const observatory = state.section.id === "observatory";
    const marketFlow = state.section.id === "market-flow";
    $("content").dataset.workspace = intelligence ? "intel" : charts ? "charts" : observatory ? "observatory" : marketFlow ? "market-flow" : "terminal";
    $("content").dataset.section = state.section.id;
    if (window.GIGIntel) window.GIGIntel.show(intelligence);
    if (window.GIGCharts) window.GIGCharts.show(charts);
    if (window.GIGObservatory) window.GIGObservatory.show(observatory);
    if (window.GIGMarketFlow) window.GIGMarketFlow.show(marketFlow);
    if (window.GIGModels) window.GIGModels.show(state.section.id);
    if (intelligence || charts || observatory || marketFlow) {
      if (state.request) state.request.abort();
      return;
    }
    $("workbench").classList.remove("hidden");
    if (state.section.id === "options") $("analytics-kind").value = "options";
    else if (state.section.id === "models") $("analytics-kind").value = "kalman";
    else if (state.section.id === "markets") $("analytics-kind").value = "workspace-bars";
    else if (state.section.id === "news") $("analytics-kind").value = "workspace-news";
    else if (state.section.id === "research") $("analytics-kind").value = "workspace-research";
    else if (state.section.id === "execution") $("analytics-kind").value = "workspace-simulate";
    loadExample();
    state.sort = null;
    $("table-search").value = "";
    loadSection();
  }
  async function loadSection() {
    if (state.section.id === "charts") { if (window.GIGCharts) window.GIGCharts.reload(); return; }
    if (state.section.id === "market-flow") { if (window.GIGMarketFlow) window.GIGMarketFlow.reload(); return; }
    if (state.section.id === "global-intelligence" || state.section.id === "observatory") return;
    $("universe-id").disabled = state.mode !== "local" || $("analysis-engine").value !== "provider";
    $("universe-control").classList.toggle("hidden", state.mode !== "local" || $("analysis-engine").value !== "provider");
    $("depth-control").classList.toggle("hidden", state.mode !== "local" || $("analysis-engine").value !== "depth");
    $("depth-panel").classList.toggle("hidden", !["markets", "execution", "command-center"].includes(state.section.id));
    renderDepth(null);
    if (state.request) state.request.abort();
    const controller = new AbortController();
    state.request = controller;
    $("refresh").disabled = true;
    $("state-badge").textContent = "LOADING";
    $("state-badge").removeAttribute("data-state");
    $("source-label").textContent = "Fetching backend evidence…";
    $("asof-label").textContent = "As of —";
    $("metrics").replaceChildren();
    $("context-content").replaceChildren();
    $("error-panel").classList.add("hidden");
    state.rows = [];
    state.tables = {};
    $("evidence-table-view").replaceChildren();
    $("evidence-table-control").classList.add("hidden");
    state.chart = null;
    renderTable();
    renderChart();
    const timeout = setTimeout(() => controller.abort("timeout"), 20000);
    try {
      let query = `mode=${encodeURIComponent(state.mode)}`;
      if (state.mode === "local") {
        const maximumAge = $("freshness-policy").value;
        if (!["3600", "86400", "604800"].includes(maximumAge)) throw new Error("Unsupported freshness policy.");
        query += `&max_age_seconds=${maximumAge}`;
        const engine = $("analysis-engine").value || "default";
        if (!["default", "sequence", "finbert", "provider", "execution-engine", "persisted", "accounting", "allocation", "depth", "pairs", "options-research", "signals-research", "options-overlay", "funded-account", "funded-risk", "economic-research", "microstructure-research", "funded-lifecycle", "independent-statement", "observed-reference", "observed-equity"].includes(engine)) throw new Error("Unsupported local evidence view.");
        if (engine !== "default") query += `&engine=${encodeURIComponent(engine)}`;
        const universe = $("universe-id").value;
        if (engine === "provider" && universe) {
          if (universe.length > 128) throw new Error("Universe identity exceeds supported length.");
          query += `&universe_id=${encodeURIComponent(universe)}`;
        }
        const depthInstrument = $("depth-instrument").value;
        if (engine === "depth" && depthInstrument) query += `&instrument_id=${encodeURIComponent(depthInstrument)}`;
        // The server admits aware timestamps. Keep the original text so
        // browser Date parsing cannot truncate nanosecond point-in-time data.
        const cutoff = $("replay-asof").value;
        if (cutoff !== "") query += `&as_of=${encodeURIComponent(cutoff)}`;
      }
      const response = await fetch(`/api/v1/terminal/${encodeURIComponent(state.section.id)}?${query}`, { signal: controller.signal, cache: "no-store", headers: { Accept: "application/json" } });
      const payload = await response.json();
      if (state.request !== controller) return;
      if (!validContract(payload) || (!response.ok && payload.state !== "ERROR")) throw new Error("Backend returned an unsupported truth-state contract.");
      state.payload = payload;
      renderPayload(payload);
    } catch (error) {
      if (state.request !== controller) return;
      state.payload = null;
      renderPayload({ state: "ERROR", data: null, provenance: { source: "Backend request", classification: "UNAVAILABLE", as_of: null }, error: { code: controller.signal.reason === "timeout" ? "REQUEST_TIMEOUT" : "REQUEST_FAILED", message: controller.signal.reason === "timeout" ? "Backend request timed out. Refresh to retry." : "The backend response could not be loaded. Check the local service and retry." } });
    } finally {
      clearTimeout(timeout);
      if (state.request === controller) $("refresh").disabled = false;
    }
  }
  function renderPayload(payload) {
    const provenance = isObject(payload.provenance) ? payload.provenance : {};
    const data = isObject(payload.data) ? payload.data : {};
    const classification = provenance.classification || "UNKNOWN";
    const synthetic = String(classification).toUpperCase() === "SYNTHETIC" || data.input_classification === "SYNTHETIC";
    $("truth-strip").classList.toggle("synthetic", synthetic);
    $("state-badge").textContent = payload.state;
    $("state-badge").dataset.state = payload.state;
    $("source-label").textContent = `${printable(provenance.source)} · ${classification}`;
    $("asof-label").textContent = `As of ${provenance.as_of === null || provenance.as_of === undefined ? "unknown" : String(provenance.as_of)}`;
    $("truth-notice").textContent = `${payload.state === "STALE" ? "STALE · Historical snapshot; freshness requirement is not satisfied. " : ""}${synthetic ? "SYNTHETIC INPUTS · Demonstration and research only · No broker-observed performance" : provenance.evidence_state === "CALLER_SUPPLIED_NOT_VENDOR_VERIFIED" ? "Caller-supplied provenance · Vendor authenticity unverified · Research only" : "Research output requires review before any trading use."}`;
    if (isObject(data.overlay_financing) && data.overlay_financing.state === "UNKNOWN") $("truth-notice").textContent += " Hypothetical options financing UNKNOWN · Modeled overlay value is not funded NAV.";
    if (typeof data.funding_scope === "string" || typeof data.account?.funding_scope === "string" || isObject(data.funding) || isObject(data.account?.funding)) $("truth-notice").textContent += " SIMULATED cash account · Funding is limited to the explicitly supported contract, cash and reservation rules; no global funding certification.";
    if (isObject(data.account) && typeof data.account.mark_state === "string" && data.account.mark_state !== "AVAILABLE") $("truth-notice").textContent += ` Mark valuation ${data.account.mark_state} · Missing or stale marks do not establish reconciled NAV.`;
    if (isObject(data.account) && Object.hasOwn(data.account, "dividend_receivable")) $("truth-notice").textContent += " Dividend receivables are modeled entitlements, not spendable cash; payment converts the recognized balance without earning the income twice.";
    if (typeof data.scoring_family === "string") $("truth-notice").textContent += ` ${human(data.scoring_family)} scoring · ${data.fit_diagnostics?.coverage_state === "PARTIAL" ? "Partial model coverage; missing folds are excluded explicitly. " : ""}Calibration diagnostics are not approved trading confidence.`;
    if ($("analysis-engine").value === "observed-reference") $("truth-notice").textContent += " Reference-rate observations have DATE precision only · Intraday time, volume and historical publication availability are UNKNOWN · Retrospective model research is not executable-price evidence.";
    if ($("analysis-engine").value === "observed-equity") $("truth-notice").textContent += " Weekly historical archive · Source labels are not permanent security identities · Currency, corporate actions, universe membership and historical publication vintages are UNKNOWN or UNAVAILABLE · Not eligible for funded allocation.";
    if (typeof data.reconciliation_state === "string") $("truth-notice").textContent += ` Independent offline statement comparison: ${data.reconciliation_state} · ${data.reconciliation_state === "MATCH" ? "Fixture agreement only; external account reconciliation remains unverified." : "Unresolved or unavailable evidence; the account is not reconciled."}`;
    if (data.historical_publication_state === "UNKNOWN" || data.historical_availability === "UNKNOWN") $("truth-notice").textContent += " Historical publication availability UNKNOWN · Retrospective research is not a past trading decision.";
    if (typeof data.risk_scope === "string") $("truth-notice").textContent += " Scoped simulated-account model risk · Unavailable liquidity and historical tail estimates remain explicit; no trading approval.";
    if (typeof data.economically_validated === "boolean" && data.economically_validated === false && (data.report_id || data.experiments)) $("truth-notice").textContent += " Economic research diagnostics do not establish profitable alpha or production suitability.";
    if (data.title) $("section-title").textContent = String(data.title);
    if (data.description) $("section-description").textContent = String(data.description);
    const errorMessage = payload.error && (payload.error.message || payload.error.code);
    if (errorMessage) {
      $("error-panel").textContent = `${payload.error.code || payload.state}: ${errorMessage}`;
      $("error-panel").classList.remove("hidden");
    } else if (["UNAVAILABLE", "UNKNOWN"].includes(payload.state)) {
      $("error-panel").textContent = "No admissible data satisfies this view and its time/freshness policy. Admit supported local evidence in the workbench, adjust the explicit cutoff, or select the synthetic research demo.";
      $("error-panel").classList.remove("hidden");
    }
    renderMetrics(data.metrics);
    $("metrics").classList.toggle("depth-metrics", isObject(data.depth));
    const context = [
      ["Source identity", provenance.source],
      ["Data classification", classification],
      ["Evidence state", payload.state],
      ["Source timestamp", provenance.as_of],
      ["Trading authority", "Research only. No trading approval is implied."],
    ];
    if (data.description) context.push(["Method & scope", data.description]);
    if (data.notes) context.push(["Research notes", Array.isArray(data.notes) ? data.notes.join("\n") : data.notes]);
    if (data.warnings) context.push(["Limitations", Array.isArray(data.warnings) ? data.warnings.join("\n") : data.warnings]);
    Object.entries(provenance).filter(([key]) => !["source", "classification", "as_of"].includes(key)).forEach(([key, value]) => context.push([human(key), value]));
    const extra = Object.entries(data).filter(([key]) => !["title", "description", "metrics", "rows", "chart", "notes", "warnings"].includes(key));
    extra.forEach(([key, value]) => context.push([human(key), value]));
    $("context-content").replaceChildren(...context.map(([label, value]) => {
      const entry = el("div", "context-entry");
      const content = el("div", "context-value", printable(value));
      if (isObject(value) || Array.isArray(value) || printable(value).length > 300) {
        content.setAttribute("tabindex", "0");
        content.setAttribute("role", "region");
        content.setAttribute("aria-label", "Scrollable " + label);
      }
      entry.append(el("div", "context-label", label), content);
      return entry;
    }));
    state.tables = { observations: Array.isArray(data.rows) ? data.rows.filter(isObject) : [] };
    const addTable = (name, rows) => { if (Array.isArray(rows) && rows.length) state.tables[name] = rows.filter(isObject); };
    if (Array.isArray(data.folds)) addTable("pair_screening", data.folds.flatMap((fold, index) => Array.isArray(fold.screening) ? fold.screening.map(row => ({ fold: index, ...row })) : []));
    addTable("allocation_proposals", data.proposals);
    addTable("model_diagnostics", data.diagnostics);
    addTable("term_structure", data.term_structure);
    addTable("skew", data.skew);
    if (isObject(data.vts)) addTable("term_slope", data.vts.rows);
    if (isObject(data.scenarios)) addTable("modeled_scenarios", data.scenarios.scenarios);
    if (isObject(data.portfolio_exposure)) addTable("simulated_greek_exposures", data.portfolio_exposure.positions);
    if (isObject(data.account)) addTable("cash_reservations", data.account.reservations);
    addTable("funded_order_lifecycle", data.orders);
    addTable("cash_settlements", data.settlements);
    addTable("best_quote_flow", data.ofi_rows);
    if (isObject(data.kyle_lambda)) addTable("signed_volume_intervals", data.kyle_lambda.intervals);
    if (Array.isArray(data.experiments)) addTable("oos_economic_periods", data.experiments.flatMap(experiment => Array.isArray(experiment.periods) ? experiment.periods.map(row => ({ run_id: experiment.run_id, ...row })) : []));
    if (Array.isArray(data.scenarios)) addTable("funded_risk_scenarios", data.scenarios);
    addTable("liquidity_diagnostics", data.liquidity);
    addTable("lifecycle_events", data.lifecycle_events);
    addTable("trade_settlement_schedule", data.trade_settlements);
    addTable("pending_corporate_actions", data.pending_corporate_actions);
    addTable("corporate_actions", data.actions);
    addTable("cash_entitlements", data.entitlements);
    addTable("dividend_receivables", data.dividend_receivables);
    if (isObject(data.account)) addTable("dividend_receivables", data.account.dividend_receivables);
    if (isObject(data.fit_diagnostics)) addTable("model_fit_diagnostics", data.fit_diagnostics.folds);
    addTable("variance_scoring_observations", data.score_rows);
    if (Array.isArray(data.date_scores)) addTable("ranking_quality_by_date", data.date_scores.map(row => ({ observation_date: row.observation_date, model_ndcg: row.model?.ndcg, model_spearman_ic: row.model?.spearman_ic, model_ic_state: row.model?.ic_state, uniform_tied_ndcg: row.uniform_tied_scores?.ndcg, training_mean_rank_ndcg: row.training_mean_return_rank?.ndcg, training_baseline_evidence: row.training_baseline_evidence })));
    addTable("excluded_ranking_dates", data.excluded_dates);
    addTable("excluded_model_predictions", data.excluded_rows);
    if (isObject(data.comparisons)) addTable("paired_baseline_comparisons", Object.entries(data.comparisons).map(([baseline, comparison]) => ({ baseline, ...(isObject(comparison) ? comparison : { value: comparison }) })));
    if (typeof data.scoring_family === "string" && isObject(data.metrics)) addTable("model_appropriate_scores", Object.entries(data.metrics).map(([metric, value]) => ({ metric, ...(isObject(value) && scalarTag(value) === null ? value : { value }) })));
    addTable("unsettled_trade_cash", data.unsettled_trades);
    addTable("statement_discrepancies", data.discrepancies);
    addTable("independent_statement_positions", data.statement_positions);
    if (isObject(data.sector_factor_risk)) {
      addTable("assumed_sector_budgets", Object.entries(data.sector_factor_risk.sector_delta_gross_usd || {}).map(([sector, delta_gross_usd]) => ({ sector, delta_gross_usd, evidence: "CALLER_DECLARED_NOT_INDEPENDENTLY_VALIDATED" })));
      addTable("assumed_factor_budgets", Object.entries(data.sector_factor_risk.factor_abs_budget_usd || {}).map(([factor, absolute_budget_usd]) => ({ factor, absolute_budget_usd, current_signed_exposure_usd: data.sector_factor_risk.current_signed_factor_exposure_usd?.[factor], calibrated_factor_model: false })));
    }
    if (isObject(data.lifecycle)) { addTable("cash_entitlements", data.lifecycle.entitlements); addTable("unsettled_trade_cash", data.lifecycle.unsettled_trades); }
    if (!state.tables.observations.length) {
      const candidate = Object.keys(state.tables).find(key => key !== "observations" && state.tables[key].length);
      if (candidate) delete state.tables.observations;
    }
    const keys = Object.keys(state.tables), tableView = $("evidence-table-view");
    tableView.replaceChildren(...keys.map(key => { const option = el("option", "", human(key)); option.value = key; return option; }));
    tableView.value = keys[0];
    $("evidence-table-control").classList.toggle("hidden", keys.length <= 1);
    state.rows = state.tables[keys[0]];
    state.chart = isObject(data.chart) ? data.chart : analyticalChart(data) || researchChart(state.rows);
    $("analysis-grid").classList.toggle("no-chart", !state.chart && ["AVAILABLE", "STALE"].includes(payload.state));
    renderDepth(data.depth || null, payload.state);
    renderTable();
    renderChart();
  }
  function analyticalChart(data) {
    if (data.scoring_family === "CROSS_SECTIONAL_RANKING" && Array.isArray(data.date_scores)) {
      return { kind: "ranking-quality", title: "Saved ranking quality by observation date · no portfolio return", axes: [
        { key: "date_index", label: "Observation date", unit: "ordered index; exact dates retained in table" },
        { key: "model_ndcg", label: "Model ranking quality", unit: "NDCG; higher is better" },
        { key: "baseline_ndcg", label: "Training-only baseline quality", unit: "NDCG; missing baseline remains unknown" }],
        points: data.date_scores.map((row, date_index) => ({ observation_date: row.observation_date, date_index, model_ndcg: row.model?.ndcg, baseline_ndcg: row.training_mean_return_rank?.ndcg })) };
    }
    if (data.scoring_family === "CONDITIONAL_VARIANCE" && Array.isArray(data.score_rows)) {
      return { kind: "variance-calibration", title: "Saved variance forecasts versus noisy squared-innovation proxy", axes: [
        { key: "observation_index", label: "Reference observation", unit: "ordered index; exact dates retained in table" },
        { key: "forecast_variance", label: "Forecast conditional variance", unit: "squared fractional reference return" },
        { key: "innovation_squared_proxy", label: "Squared innovation proxy", unit: "squared return; not observed latent volatility" }],
        points: data.score_rows.map((row, observation_index) => ({ ...row, observation_index })) };
    }
    if (typeof data.risk_scope === "string" && Array.isArray(data.scenarios)) {
      return { kind: "scenario-comparison", title: "Actual simulated positions · current and asynchronous stress P&L", axes: [
        { key: "scenario_index", label: "Explicit stress scenario", unit: "index; names retained in table" },
        { key: "current_model_pnl", label: "Current-position modeled P&L", unit: "USD" },
        { key: "worst_async_model_pnl", label: "Worst asynchronous modeled P&L", unit: "USD" }],
        points: data.scenarios.map((row, scenario_index) => ({ ...row, scenario_index })) };
    }
    if (Array.isArray(data.experiments) && Array.isArray(data.rows)) {
      const points = data.rows.map(row => ({ cost_bps: row.cost_bps, slippage_bps: row.slippage_bps, compounded_return: row.performance?.compounded_return, scenario_id: row.scenario_id }));
      return { kind: "cost-sensitivity", title: "Saved OOS cost and slippage sensitivity · research only", axes: [
        { key: "cost_bps", label: "Transaction cost assumption", unit: "bps of turnover" },
        { key: "slippage_bps", label: "Slippage assumption", unit: "bps of turnover" },
        { key: "compounded_return", label: "Modeled OOS return", unit: "arithmetic fraction; no profitability validation" }], points };
    }
    if (isObject(data.kyle_lambda) && Array.isArray(data.kyle_lambda.intervals)) {
      return { kind: "print-impact", title: "Admitted print-volume and quote-price changes · not executable capacity", axes: [
        { key: "signed_volume", label: "Estimated signed print volume", unit: "underlying units" },
        { key: "interval_index", label: "Nonoverlapping quote interval", unit: "index" },
        { key: "price_change", label: "Midquote price change", unit: "USD" }],
        points: data.kyle_lambda.intervals.map((row, interval_index) => ({ ...row, interval_index })) };
    }
    if (typeof data.overlay_id === "string" && Array.isArray(data.rows)) {
      const points = data.rows.map(row => ({ ...row, approximate_combined_pnl: typeof row.combined_model_pnl === "string" && row.combined_model_pnl.trim() !== "" ? Number(row.combined_model_pnl) : NaN }));
      return { kind: "risk-surface", title: "Hypothetical equity and options scenario P&L", axes: [
        { key: "spot_shock", label: "Spot shock", unit: "arithmetic fraction" },
        { key: "volatility_shock", label: "Volatility shock", unit: "annualized decimal" },
        { key: "approximate_combined_pnl", label: "Combined modeled P&L", unit: "USD; approximate plot, exact table" }], points };
    }
    if (isObject(data.surface) && Array.isArray(data.surface.points) && ["options", "models", "research"].includes(state.section.id)) {
      return { kind: "volatility-surface", title: "Admitted CALL coordinates · modeled midpoint IV", axes: [
        { key: "log_forward_moneyness", label: "Log forward moneyness", unit: "log(K/F)" },
        { key: "ttm", label: "Time to expiry", unit: "ACT/365F years" },
        { key: "volatility", label: "Modeled IV", unit: "annualized decimal" }], points: data.surface.points };
    }
    if (state.section.id === "risk" && isObject(data.scenarios) && Array.isArray(data.scenarios.scenarios)) {
      return { kind: "risk-surface", title: "Simulated options scenario P&L", axes: [
        { key: "spot_shock", label: "Spot shock", unit: "arithmetic fraction" },
        { key: "volatility_shock", label: "Volatility shock", unit: "annualized decimal" },
        { key: "model_pnl", label: "Modeled scenario P&L", unit: "quote currency" }], points: data.scenarios.scenarios };
    }
    const pairs = Array.isArray(data.rows) ? data.rows.filter(row => [row.innovation_zscore, row.kalman_beta, row.fold].every(value => typeof value === "number" && Number.isFinite(value))) : [];
    if (pairs.length) return { kind: "pair-diagnostics", title: "Causal hedge and standardized innovation", axes: [
      { key: "fold", label: "Validation fold", unit: "index" },
      { key: "kalman_beta", label: "Dynamic hedge beta", unit: "level-price hedge units" },
      { key: "innovation_zscore", label: "Innovation z-score", unit: "predicted standard deviations" }], points: pairs };
    return null;
  }
  function researchChart(rows) {
    const supported = new Set(["FORWARD_RETURN_ESTIMATE", "CROSS_SECTIONAL_RANK_SCORE", "NEXT_OBSERVATION_RETURN_ESTIMATE", "FILTERED_RETURN_STATE"]);
    const points = rows.filter(row => supported.has(row.prediction_kind) && [row.prediction, row.target, row.fold].every(value => typeof value === "number" && Number.isFinite(value)));
    if (!points.length) return null;
    return { kind: "model-validation", title: "Walk-forward predictions & outcomes", axes: [
      { key: "prediction", label: "Model output", unit: points[0].prediction_kind === "CROSS_SECTIONAL_RANK_SCORE" ? "ranking score" : "arithmetic return" },
      { key: "fold", label: "Validation fold", unit: "index" },
      { key: "target", label: "Realized forward return", unit: "arithmetic return" }], points };
  }
  function renderDepth(depth, availability = "UNAVAILABLE") {
    const usable = isObject(depth) && ["AVAILABLE", "STALE"].includes(availability) && Array.isArray(depth.bids) && Array.isArray(depth.asks);
    $("depth-state").textContent = usable ? `${availability} · ${depth.instrument_id}` : ["ERROR", "UNKNOWN"].includes(availability) ? availability : "UNAVAILABLE";
    $("depth-empty").classList.toggle("hidden", usable);
    $("depth-content").classList.toggle("hidden", !usable);
    $("depth-levels").replaceChildren();
    $("depth-summary").replaceChildren();
    $("depth-chart").replaceChildren();
    $("depth-provenance").textContent = usable ? `${depth.source} · ${depth.classification} · ${depth.feed} · Known ${depth.available_at}` : "No admitted depth snapshot selected. No order book is inferred from bars.";
    if (!usable) return;
    $("depth-summary").append(el("span", "", `Observation ${depth.event_at}`), el("span", "", `Sequence ${depth.sequence} · ${depth.bids.length} bid / ${depth.asks.length} ask levels`));
    const quantity = row => row && typeof row.quantity === "string" && Number.isFinite(Number(row.quantity)) ? Number(row.quantity) : 0;
    const maximum = Math.max(...depth.bids.map(quantity), ...depth.asks.map(quantity), 1);
    for (let index = 0; index < Math.max(depth.bids.length, depth.asks.length); index++) {
      const bid = depth.bids[index], ask = depth.asks[index];
      const tr = el("tr");
      for (const [value, side, row] of [[bid?.quantity, "bid", bid], [bid?.price, "bid", bid], [ask?.price, "ask", ask], [ask?.quantity, "ask", ask]]) {
        const cell = el("td", "depth-" + side, value === undefined ? "Unknown" : String(value));
        cell.title = value === undefined ? "Unknown" : String(value);
        cell.style.setProperty("--depth-width", `${Math.min(100, quantity(row) / maximum * 100)}%`);
        cell.style.setProperty("--depth-fill", `color-mix(in srgb,var(--${side === "bid" ? "green" : "red"}) 10%,transparent)`);
        tr.append(cell);
      }
      $("depth-levels").append(tr);
    }
    const cumulative = levels => { let total = 0; return levels.map(row => ({ price: Number(row.price), cumulative: total += quantity(row) })); };
    const bids = cumulative(depth.bids), asks = cumulative(depth.asks);
    const lo = Math.min(...bids.map(row => row.price)), hi = Math.max(...asks.map(row => row.price));
    const top = Math.max(bids[bids.length-1].cumulative, asks[asks.length-1].cumulative, 1);
    const x = price => 35 + (hi === lo ? .5 : (price-lo)/(hi-lo)) * 530;
    const y = volume => 218 - volume/top*175;
    for (const [levels, name] of [[bids, "buy"], [asks, "sell"]]) {
      const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
      const steps = [[x(levels[0].price), 218]];
      levels.forEach((row, index) => { if (index) steps.push([x(row.price), y(levels[index-1].cumulative)]); steps.push([x(row.price), y(row.cumulative)]); });
      steps.push([x(levels[levels.length-1].price), 218]);
      line.setAttribute("points", steps.map(row => row.join(",")).join(" "));
      line.setAttribute("class", "depth-" + name + "-area");
      $("depth-chart").append(line);
    }
    for (const [value, position] of [[depth.bids[depth.bids.length-1].price, 35], [depth.asks[depth.asks.length-1].price, 480]]) {
      const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
      label.setAttribute("x", String(position)); label.setAttribute("y", "249"); label.setAttribute("class", "depth-chart-label"); label.textContent = value;
      $("depth-chart").append(label);
    }
    $("depth-legend").textContent = `${depth.currency} price · Displayed quantity · Observed levels only; no interpolated quotes. Exact source values remain in the table.`;
  }
  function orbitControls() {
    $("orbit-toggle").textContent = state.orbit ? "Pause orbit" : "Resume orbit";
    $("orbit-toggle").setAttribute("aria-pressed", String(state.orbit));
    $("orbit-toggle").disabled = !state.points.length || state.dimension !== 3;
    $("motion-state").textContent = state.dimension === 2 ? "2D projection · orbit paused" : state.orbit ? "Slow orbit · 0.045 rad/s" : motionPreference.matches ? "Reduced motion · camera paused" : "Camera paused";
  }
  function setOrbit(enabled) {
    state.orbit = enabled; orbitLast = null;
    if (orbitFrame !== null && typeof window.cancelAnimationFrame === "function") window.cancelAnimationFrame(orbitFrame);
    orbitFrame = null;
    renderChart();
  }
  function orbitTick(stamp) {
    orbitFrame = null;
    if (!state.orbit || !state.points.length || state.dimension !== 3) return;
    if (orbitLast !== null) state.angle += Math.min((stamp-orbitLast)/1000, .05) * .045;
    orbitLast = stamp;
    renderChart();
  }
  function renderMetrics(metrics) {
    const entries = isObject(metrics) ? Object.entries(metrics) : Array.isArray(metrics) ? metrics.map((item, index) => [item.label || `Metric ${index + 1}`, item]) : [];
    const shown = entries.slice(0, 12);
    $("metrics").dataset.count = String(shown.length);
    $("metrics").replaceChildren(...shown.map(([key, metric]) => {
      const item = isObject(metric) && scalarTag(metric) === null ? metric : { value: metric };
      const value = printable(item.value);
      const [knownLabel, knownDetail] = METRIC_LABELS[key] || [];
      const card = el("article", "metric-card");
      const label = el("div", "metric-label");
      label.append(el("span", "", item.label || knownLabel || human(key)), el("span", "metric-marker"));
      const textValue = typeof item.value === "string" && !Number.isFinite(Number(item.value));
      const valueElement = el("div", `metric-value${value.length > 15 ? " long-value" : ""}${textValue ? " text-value" : ""}`, value);
      const detail = [item.unit, item.state, item.description || item.note].filter((part) => part !== null && part !== undefined && part !== "").join(" · ");
      card.append(label, valueElement, el("div", "metric-detail", detail || knownDetail || "Backend research metric"));
      return card;
    }));
  }
  function visibleRows() {
    const term = $("table-search").value.toLocaleLowerCase();
    const rows = state.rows.filter((row) => !term || Object.values(row).some((value) => printable(value).toLocaleLowerCase().includes(term)));
    if (state.sort) {
      const { key, direction } = state.sort;
      rows.sort((a, b) => {
        const x = a[key], y = b[key];
        if (x === null || x === undefined) return y === null || y === undefined ? 0 : 1;
        if (y === null || y === undefined) return -1;
        const exact = exactNumericOrder(x, y);
        const comparison = exact === null ? printable(x).localeCompare(printable(y)) : exact;
        return comparison * direction;
      });
    }
    return rows;
  }
  function renderTable() {
    const columns = [];
    state.rows.forEach((row) => Object.keys(row).forEach((key) => { if (!columns.includes(key)) columns.push(key); }));
    state.columns = columns;
    const header = el("tr");
    columns.forEach((key) => {
      const th = el("th");
      th.scope = "col";
      const sorted = state.sort && state.sort.key === key;
      if (sorted) th.setAttribute("aria-sort", state.sort.direction === 1 ? "ascending" : "descending");
      const button = el("button", "table-sort", `${human(key)}${sorted ? state.sort.direction === 1 ? " ↑" : " ↓" : ""}`);
      button.addEventListener("click", () => { state.sort = { key, direction: sorted ? -state.sort.direction : 1 }; renderTable(); });
      th.append(button);
      header.append(th);
    });
    $("observations-table").querySelector("thead").replaceChildren(header);
    const rows = visibleRows();
    $("observations-table").querySelector("tbody").replaceChildren(...rows.slice(0, 500).map((row) => {
      const tr = el("tr");
      columns.forEach((key) => {
        const value = row[key];
        const td = el("td", value === null || value === undefined ? "unknown" : typeof value === "number" ? "numeric" : "", printable(value));
        td.title = printable(value);
        tr.append(td);
      });
      return tr;
    }));
    $("row-count").textContent = numberFormat.format(state.rows.length);
    $("table-empty").classList.toggle("hidden", rows.length !== 0);
    $("table-wrap").classList.toggle("hidden", rows.length === 0);
    $("table-empty").textContent = state.rows.length ? "No observations match this filter." : "No supported observations in this response.";
    $("table-summary").textContent = `Showing ${Math.min(rows.length, 500)} of ${rows.length} matching observations · ${state.rows.length} total`;
    $("export-csv").disabled = !rows.length;
  }
  function exportCsv() {
    // Spreadsheet formulas are text-escaped; all exported fields are quoted.
    const csvValue = (value) => {
      let text = value === null || value === undefined ? "" : scalarTag(value) !== null ? scalarTag(value) : typeof value === "object" ? JSON.stringify(value) : String(value);
      if (scalarTag(value) !== null || (typeof value === "string" && (/^[\s\u0000-\u001f]*[=+\-@]/.test(text) || /^[\t\r]/.test(text)))) text = `'${text}`;
      return `"${text.replace(/"/g, '""')}"`;
    };
    const rows = visibleRows();
    const csv = [state.columns.map(csvValue).join(","), ...rows.map((row) => state.columns.map((key) => csvValue(row[key])).join(","))].join("\r\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const link = el("a");
    link.href = url;
    link.download = `gig-${state.section.id}-${state.mode}.csv`;
    link.setAttribute("aria-label", "Download visible research observations as CSV");
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function axisSpecs(chart) {
    const kind = String(chart.kind || "").replace(/_/g, "-");
    const definitions = kind.includes("volatility") ? [{ key: "strike", label: "Strike", unit: "currency" }, { key: "tenor_years", label: "Tenor", unit: "years" }, { key: "iv", label: "Implied volatility", unit: "annualized decimal" }] : kind.includes("risk") ? [{ key: "equity_shock", label: "Equity shock", unit: "decimal" }, { key: "volatility_shock", label: "Volatility shock", unit: "decimal" }, { key: "pnl", label: "Scenario P&L", unit: "model units" }] : [{ key: "x", label: "Factor X", unit: "standardized units" }, { key: "y", label: "Factor Y", unit: "standardized units" }, { key: "z", label: "Factor Z", unit: "standardized units" }];
    if (Array.isArray(chart.axes)) chart.axes.slice(0, 3).forEach((axis, index) => { if (typeof axis === "string") definitions[index].label = axis; else if (isObject(axis)) Object.assign(definitions[index], axis); });
    else if (isObject(chart.axes)) ["x", "y", "z"].forEach((axis, index) => { const supplied = chart.axes[axis]; if (typeof supplied === "string") definitions[index].label = supplied; else if (isObject(supplied)) Object.assign(definitions[index], supplied); });
    return definitions;
  }
  function project(x, y, z, width, height) {
    const scale = Math.min(width * .29, height * .33) * state.zoom;
    if (state.dimension === 2) return { x: width * .48 + x * scale, y: height * .51 - z * scale, depth: y };
    const a = state.angle, b = state.tilt;
    const horizontal = x * Math.cos(a) - y * Math.sin(a);
    const depth = x * Math.sin(a) + y * Math.cos(a);
    return { x: width * .48 + horizontal * scale, y: height * .51 - (z * Math.cos(b) - depth * Math.sin(b)) * scale, depth };
  }
  function renderChart() {
    const canvas = $("analytics-chart");
    const context = canvas.getContext("2d");
    if (!context) return;
    const bounds = canvas.getBoundingClientRect();
    const width = Math.max(bounds.width, 1), height = Math.max(bounds.height, 1);
    const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * pixelRatio);
    canvas.height = Math.round(height * pixelRatio);
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, width, height);
    const style = getComputedStyle(document.documentElement);
    const muted = style.getPropertyValue("--muted").trim();
    const grid = style.getPropertyValue("--grid").trim();
    const accent = style.getPropertyValue("--accent").trim();
    $("chart-tooltip").classList.add("hidden");
    state.projected = [];
    const chart = state.chart;
    const axes = chart ? axisSpecs(chart) : [];
    const rawPoints = chart && Array.isArray(chart.points) ? chart.points : [];
    const points = rawPoints.filter((point) => isObject(point) && axes.every((axis) => typeof point[axis.key] === "number" && Number.isFinite(point[axis.key]))).slice(0, 1600);
    state.points = points;
    orbitControls();
    $("chart-empty").classList.toggle("hidden", points.length !== 0);
    $("chart-title").textContent = chart && chart.title ? String(chart.title) : chart && chart.kind ? human(chart.kind) : `${state.section.label} analytical view`;
    if (!points.length) { $("chart-legend").textContent = "Only finite backend observations are plotted."; return; }
    $("chart-legend").textContent = axes.map((axis) => `${axis.label} (${axis.unit || "unspecified units"})`).join(" · ") + (state.dimension === 2 ? ` · 2D projection: ${axes[0].label} vs ${axes[2].label}; ${axes[1].label} retained in tooltips` : "") + (rawPoints.length > 1600 ? " · Plot limited to 1,600 observations; table retains rows" : "");
    const ranges = axes.map((axis) => {
      let lo = Infinity, hi = -Infinity;
      points.forEach((point) => { lo = Math.min(lo, point[axis.key]); hi = Math.max(hi, point[axis.key]); });
      return [lo, hi];
    });
    const normalize = (value, index) => ranges[index][0] === ranges[index][1] ? 0 : 2 * (value - ranges[index][0]) / (ranges[index][1] - ranges[index][0]) - 1;
    const line = (from, to, color = grid, lineWidth = 1) => {
      const a = project(...from, width, height), b = project(...to, width, height);
      context.beginPath(); context.strokeStyle = color; context.lineWidth = lineWidth; context.moveTo(a.x, a.y); context.lineTo(b.x, b.y); context.stroke();
    };
    for (let index = 0; index <= 4; index++) {
      const tick = -1 + index / 2;
      line([-1, tick, -1], [1, tick, -1]);
      line([tick, -1, -1], [tick, 1, -1]);
      if (state.dimension === 2) line([-1, -1, tick], [1, -1, tick]);
    }
    const origin = [-1, -1, -1];
    const endpoints = [[1.12, -1, -1], [-1, 1.12, -1], [-1, -1, 1.12]];
    const axisColors = [accent, style.getPropertyValue("--amber").trim(), style.getPropertyValue("--green").trim()];
    const halo = document.documentElement.dataset.theme === "light" ? "rgba(255,255,255,0.9)" : "rgba(5,6,8,0.9)";
    // Every axis starts at the shared origin corner, so labels try several
    // offsets and are skipped rather than drawn over an already placed label.
    const placed = [], labelLog = [];
    const place = (text, x, y, color, font, offsets, required = false) => {
      context.font = font;
      const w = context.measureText(text).width, h = parseInt(font, 10) || 11;
      for (const [dx, dy] of offsets) {
        const left = Math.max(4, Math.min(x + (dx === "left" ? -w - 6 : dx), width - w - 4));
        const base = Math.max(h + 2, Math.min(y + dy, height - 4));
        const box = [left - 2, base - h - 1, left + w + 2, base + 3];
        if (placed.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue;
        placed.push(box); labelLog.push({ text, box });
        context.lineJoin = "round"; context.lineWidth = 3; context.strokeStyle = halo; context.strokeText(text, left, base);
        context.fillStyle = color; context.fillText(text, left, base);
        return true;
      }
      if (required) { const [dx, dy] = offsets[0]; context.fillStyle = color; context.fillText(text, Math.max(4, x + (dx === "left" ? -w - 6 : dx)), y + dy); }
      return false;
    };
    const visibleAxes = [0, 1, 2].filter((index) => !(state.dimension === 2 && index === 1));
    visibleAxes.forEach((index) => line(origin, endpoints[index], axisColors[index], 1.2));
    state.chartLabels = { place };
    visibleAxes.forEach((index) => {
      const labelPoint = project(...endpoints[index], width, height);
      const label = axes[index].label;
      place(label.length > 24 ? `${label.slice(0, 22)}…` : label, labelPoint.x, labelPoint.y, axisColors[index], "12px 'SFMono-Regular', Consolas, monospace",
        [[7, -5], [7, 14], ["left", -5], ["left", 14]], true);
    });
    visibleAxes.forEach((index) => {
      const far = [...origin]; far[index] = 1;
      const farPoint = project(...far, width, height);
      place(printable(ranges[index][1]), farPoint.x, farPoint.y, muted, "11px 'SFMono-Regular', Consolas, monospace", [[4, index === 2 ? -7 : 13], [4, index === 2 ? 13 : -7], ["left", 13], ["left", -7]]);
    });
    const originPoint = project(...origin, width, height);
    visibleAxes.forEach((index) => {
      const near = project(...endpoints[index].map((v, i) => (i === index ? -1 + 0.18 : v)), width, height);
      const dx = near.x - originPoint.x, dy = near.y - originPoint.y;
      const ox = dx >= 0 ? 4 : "left", oy = dy >= 0 ? 15 : -6;
      place(printable(ranges[index][0]), near.x, near.y, muted, "11px 'SFMono-Regular', Consolas, monospace",
        [[ox, oy], [ox, -oy + 9], [ox === 4 ? "left" : 4, oy], [ox === 4 ? "left" : 4, -oy + 9], [4, 28], ["left", 28]]);
    });
    const projected = points.map((point, index) => {
      const coordinates = axes.map((axis, axisIndex) => normalize(point[axis.key], axisIndex));
      return { ...project(...coordinates, width, height), point, index, coordinates };
    });
    if (String(chart.kind).includes("surface")) {
      // Connect only observations sharing an actual sampled axis value; no interpolation.
      for (let direction = 0; direction < 2; direction++) {
        const groups = new Map();
        projected.forEach((point) => { const key = point.point[axes[direction].key]; if (!groups.has(key)) groups.set(key, []); groups.get(key).push(point); });
        groups.forEach((group) => {
          group.sort((a, b) => a.point[axes[1 - direction].key] - b.point[axes[1 - direction].key]);
          for (let index = 1; index < group.length; index++) line(group[index - 1].coordinates, group[index].coordinates, grid, 1);
        });
      }
    }
    projected.sort((a, b) => a.depth - b.depth);
    projected.forEach((point) => {
      const colorPosition = Math.max(0, Math.min(1, (point.coordinates[2] + 1) / 2));
      context.fillStyle = `hsl(${195 + colorPosition * 30} 65% ${document.documentElement.dataset.theme === "light" ? 40 : 55 + colorPosition * 17}%)`;
      context.beginPath();
      context.arc(point.x, point.y, String(chart.kind).includes("surface") ? 2.7 : 3.7, 0, Math.PI * 2);
      context.fill();
    });
    if (points.length <= 25) {
      projected.filter((point) => point.point.symbol).sort((a, b) => b.depth - a.depth).forEach((point) => {
        state.chartLabels.place(String(point.point.symbol), point.x, point.y, muted, "10px 'SFMono-Regular', Consolas, monospace", [[6, -5], ["left", -5], [6, 12], ["left", 12]]);
      });
    }
    state.projected = projected;
    canvas.dataset.labels = JSON.stringify(labelLog);
    canvas.setAttribute("aria-label", `${$("chart-title").textContent}. ${points.length} backend observations. ${axes.map((axis) => `${axis.label}, ${axis.unit || "units unspecified"}`).join("; ")}. ${state.dimension}D view. Underlying observations also available in the table. Drag or use arrow keys to rotate; plus and minus zoom.`);
    if (state.orbit && state.dimension === 3 && orbitFrame === null && typeof window.requestAnimationFrame === "function") orbitFrame = window.requestAnimationFrame(orbitTick);
  }
  function chartPointer(event) {
    const bounds = $("analytics-chart").getBoundingClientRect();
    const x = event.clientX - bounds.left, y = event.clientY - bounds.top;
    if (state.drag) { state.angle += (event.clientX - state.drag.x) / 180; state.tilt = Math.max(-1.2, Math.min(1.2, state.tilt + (event.clientY - state.drag.y) / 220)); state.drag = { x: event.clientX, y: event.clientY }; renderChart(); return; }
    let selected = null, distance = 12;
    state.projected.forEach((point) => { const d = Math.hypot(point.x - x, point.y - y); if (d < distance) { selected = point; distance = d; } });
    const tooltip = $("chart-tooltip");
    tooltip.classList.toggle("hidden", selected === null);
    if (selected) {
      tooltip.textContent = Object.entries(selected.point).slice(0, 10).map(([key, value]) => `${human(key)}: ${printable(value)}`).join("\n");
      tooltip.style.left = `${Math.max(4, Math.min(x + 15, bounds.width - 225))}px`;
      tooltip.style.top = `${Math.max(4, Math.min(y + 12, bounds.height - 140))}px`;
    }
  }
  const examples = {
    options: { spot: 100, strike: 100, rate: 0.05, div: 0, vol: 0.2, ttm: 1, call: true },
    kalman: { observations: [[1], [2], [1.5], [2.2], [2.4]], transition: [[1]], observation: [[1]], process_covariance: [[0.1]], observation_covariance: [[1]], initial_mean: [0], initial_covariance: [[1]], smooth: true },
    garch: { returns: [0.01, -0.015, 0.007, 0.02, -0.025, 0.012, -0.008, 0.009, -0.018, 0.013, 0.005, -0.009, 0.014, -0.021, 0.011, 0.008, -0.012, 0.017, -0.006, 0.009, -0.013, 0.004, 0.016, -0.008, 0.012, -0.019, 0.007, 0.015, -0.01, 0.006], max_iterations: 100 },
    hmm: { observations: [-0.02, -0.01, 0.01, 0.02, -0.01, 0.03, 0.02, -0.02], states: 2, max_iterations: 50 },
    microstructure: { quotes: [{ timestamp_ns: 100, bid: 99, ask: 101, bid_size: 10, ask_size: 12, instrument: "SYN001", source: "deterministic-demo", data_kind: "SYNTHETIC" }], trades: [{ timestamp_ns: 101, price: 101, size: 5, instrument: "SYN001", source: "deterministic-demo", data_kind: "SYNTHETIC" }] },
  };
  examples.calendar = { calendar: "XNYS", start: "2026-11-23", end: "2026-11-30", as_of: "2026-11-27T18:00:00+00:00", last_bar_close: "2026-11-25T21:00:00+00:00", max_missed_sessions: 0, grace_seconds: 0 };
  examples["corporate-actions"] = { source: "authored-synthetic-action-fixture", classification: "SYNTHETIC", currency: "USD", as_of: "2026-09-29T20:00:00+00:00", mode: "SPLIT_ADJUSTED", rows: [ { instrument_id: "SYN001", timestamp: "2026-09-28T20:00:00+00:00", available_at: "2026-09-28T20:00:00+00:00", open: 100, high: 101, low: 99, close: 100, volume: 1000000 }, { instrument_id: "SYN001", timestamp: "2026-09-29T20:00:00+00:00", available_at: "2026-09-29T20:00:00+00:00", open: 50, high: 50.5, low: 49.5, close: 50, volume: 2000000 } ], actions: [ { action_id: "authored-split-1", instrument_id: "SYN001", source: "authored-synthetic-action-fixture", kind: "SPLIT", effective_at: "2026-09-29T13:30:00+00:00", available_at: "2026-09-27T21:00:00+00:00", ratio_new: 2, ratio_old: 1 } ] };
  const engineRatio = (n, d = "1") => ({numerator: n, denominator: d});
  const engineValues = {best_bid: engineRatio("99"), best_ask: null, spread: null,
    midpoint: null, microprice: null, top_imbalance: null, bid_depth: engineRatio("10"),
    ask_depth: engineRatio("0"), depth_imbalance: null};
  examples["engine-book-metrics"] = {wire_json: JSON.stringify({schema: "gig.metric_result", version: "1.0",
    data: {kind: "book", result: {depth: "1", source: {run_id: "GIG-authored-fixture", journal_prefix: "2",
      revision: "1", session: {epoch: "0", session: "fixture"}, rules: {instrument: "1", venue: "1",
        tick_size: engineRatio("1", "100"), lot_size: engineRatio("1"), minimum_price: "1",
        maximum_price: "100000", maximum_quantity: "1000"}},
      metrics: Object.fromEntries(Object.entries(engineValues).map(([key, value]) =>
        [key, {unavailable: value === null ? (key === "depth_imbalance" ? "3" : "2") : "0", value}]))}}})};
  const nextBook = JSON.parse(examples["engine-book-metrics"].wire_json);
  nextBook.data.result.source.journal_prefix = "3";
  nextBook.data.result.source.revision = "2";
  const nextMetrics = {best_ask: engineRatio("103"), spread: engineRatio("4"), midpoint: engineRatio("101"),
    microprice: engineRatio("101"), top_imbalance: engineRatio("0"), ask_depth: engineRatio("10"), depth_imbalance: engineRatio("0")};
  for (const [key, value] of Object.entries(nextMetrics)) nextBook.data.result.metrics[key] = {unavailable: "0", value};
  examples["workspace-engine-book-comparison"] = {operation: "save", kind: "engine-book-comparison",
    inputs: {earlier: examples["engine-book-metrics"], later: {wire_json: JSON.stringify(nextBook)}}};
  examples["cost-evidence"] = { currency: "USD", benchmark_source: "authored-tape", as_of: "2026-09-30T21:00:00+00:00", match_tolerance_seconds: 1, max_participation: "0.25",
    estimates: [{ estimate_id: "authored-estimate-1", instrument: "SYN001", side: "BUY", quantity: "100", reference_price: "50", spread_bps: "4", commission_bps: "1", impact_eta: "0.1", adv_value: "5000000" }],
    fills: [
      { fill_id: "authored-sim-1", instrument: "SYN001", side: "BUY", quantity: "100", price: "50.03", fees: "1.00", executed_at: "2026-09-30T14:00:05+00:00", knowledge_at: "2026-09-30T14:00:05+00:00", evidence_class: "SIMULATED", source: "offline-simulator", arrival: { bid: "49.98", ask: "50.02", observed_at: "2026-09-30T14:00:00+00:00", knowledge_at: "2026-09-30T14:00:00+00:00", source: "authored-quote" }, post_trade: { mid: "50.04", observed_at: "2026-09-30T14:05:00+00:00", knowledge_at: "2026-09-30T14:05:00+00:00", source: "authored-quote" } },
      { fill_id: "authored-hist-1", instrument: "SYN002", side: "SELL", quantity: "200", price: "20.00", fees: "0.50", executed_at: "2026-09-30T15:00:00+00:00", knowledge_at: "2026-09-30T16:00:00+00:00", evidence_class: "OBSERVED_HISTORICAL", source: "authored-execution-report", arrival: { bid: "20.01", ask: "20.03", observed_at: "2026-09-30T14:59:59+00:00", knowledge_at: "2026-09-30T14:59:59+00:00", source: "authored-quote" } } ],
    prints: [
      { print_id: "authored-print-1", instrument: "SYN002", price: "20.00", size: "200", observed_at: "2026-09-30T15:00:00.400+00:00", knowledge_at: "2026-09-30T15:00:00.400+00:00", source: "authored-tape" },
      { print_id: "authored-print-2", instrument: "SYN002", price: "20.02", size: "600", observed_at: "2026-09-30T14:59:59.500+00:00", knowledge_at: "2026-09-30T14:59:59.500+00:00", source: "authored-tape" } ] };
  examples.provenance = { record_id: "UCI_DOW_JONES_WEEKLY_2011", as_of: "2026-11-04T00:00:00+00:00", purpose: "point_in_time_research" };
  const fixtureTimestamp = (day) => `2026-09-${String(day).padStart(2, "0")}T20:00:00+00:00`;
  examples["cost-evidence"].fills[0].execution_quote = {
    instrument: "SYN001", bid: "50.00", ask: "50.04", observed_at: "2026-09-30T14:00:04.999Z",
    knowledge_at: "2026-09-30T14:00:05Z", max_age_ms: 1, source: "authored-quote"
  };
  examples["workspace-bars"] = { source: "authored-synthetic-workbench-v1", classification: "SYNTHETIC", corporate_action_policy: "RAW", currency: "USD", rows: Array.from({ length: 28 }, (_, index) => ["SYN001", "SYN002"].map((instrument_id, instrument) => { const close = instrument ? 50 - index * .2 : 100 + index * .5; return { instrument_id, timestamp: fixtureTimestamp(index + 1), available_at: fixtureTimestamp(index + 1), open: close - .2, high: close + 1, low: close - 1, close, volume: 1000000 }; })).flat() };
  examples["workspace-news"] = { as_of: fixtureTimestamp(28), aliases: { "SYN001": "SYN001" }, articles: [{ source: "authored-synthetic-workbench-v1", article_id: "synthetic-fixture-news-1", url: "", license: "Authored synthetic research fixture", title: "SYN001 reports profit growth", body: "This authored synthetic example mentions SYN001. Profit growth is a lexical research input, not an observed article or validated signal.", published_at: fixtureTimestamp(28), available_at: fixtureTimestamp(28), symbols: ["SYN001"] }] };
  examples["workspace-research"] = { source: "authored-synthetic-workbench-v1", classification: "SYNTHETIC", model: "ridge", min_train: 10, test_size: 5, embargo: 1, rows: Array.from({ length: 28 }, (_, index) => ({ timestamp: fixtureTimestamp(index + 1), available_at: fixtureTimestamp(index + 1), label_end: fixtureTimestamp(index + 2), features: { authored_factor: Math.sin(index / 3), lagged_feature: Math.cos(index / 4) }, target: .01 * Math.sin((index + 1) / 3) })) };
  examples["workspace-simulate"] = { source_id: "authored-synthetic-workbench-v1", classification: "SYNTHETIC", currency: "USD", run_id: "authored-synthetic-rehearsal-1", asof: fixtureTimestamp(28), now: fixtureTimestamp(28), scores: { SYN001: 1, SYN002: -1 }, prices: { SYN001: 113.5, SYN002: 44.6 }, sectors: { SYN001: "Authored sector A", SYN002: "Authored sector B" }, nav: 1000000, n_long: 1, n_short: 1 };
  const fixtureInstrument = { instrument_id: "SYN001", symbol: "SYN001", calendar: "XNYS", currency: "USD" };
  examples["workspace-ingest"] = { provider: "alpaca_iex", mode: "OFFLINE_FIXTURE", job_id: "authored-synthetic-iex-protocol-v1", instruments: [fixtureInstrument], start: "2026-09-28T14:30:00Z", end: "2026-09-28T14:31:00Z", timeframe: "1Min", now: "2026-09-28T14:32:00Z", pages: [{ observed_at: "2026-09-28T14:32:00Z", body: { bars: { SYN001: [{ t: "2026-09-28T14:30:00Z", o: 100, h: 101, l: 99, c: 100.5, v: 1000 }] }, next_page_token: null } }] };
  examples["workspace-universe"] = { universe_id: "authored-synthetic-universe", source: "authored-synthetic-workbench-v1", effective_at: fixtureTimestamp(28), available_at: fixtureTimestamp(28), members: [fixtureInstrument] };
  const sequenceStamp = hour => new Date(Date.UTC(2026, 10, 1, hour)).toISOString();
  examples["workspace-train-sequence"] = { source: "authored-synthetic-sequence-workbench-v1", classification: "SYNTHETIC", sequence_length: 4, train_size: 24, hidden_size: 4, epochs: 4, learning_rate: .02, seed: 17, rows: Array.from({ length: 32 }, (_, index) => ({ timestamp: sequenceStamp(index), available_at: sequenceStamp(index), label_end: sequenceStamp(index + 1), features: { momentum: Math.sin(index / 3), reversal: Math.cos(index / 4) }, target: .5 * Math.sin(index / 3) - .3 * Math.cos(index / 4) })) };
  examples["workspace-predict-sequence"] = { model_id: "0".repeat(64), rows: examples["workspace-train-sequence"].rows.map(({ timestamp, available_at, features }) => ({ timestamp, available_at, features })) };
  examples["workspace-treasury"] = { provider: "us_treasury", mode: "PUBLIC_OBSERVED", year: 2025 };
  examples["workspace-depth"] = { instrument_id: "SYN101", source: "authored-depth-workbench-v1", classification: "SYNTHETIC", feed: "CALLER_SUPPLIED", currency: "USD", sequence: 1, event_at: "2026-11-02T15:49:00Z", available_at: "2026-11-02T15:49:00Z", bids: Array.from({ length: 16 }, (_, index) => ({ price: (110-index*.02).toFixed(2), quantity: String(120+index*25) })), asks: Array.from({ length: 16 }, (_, index) => ({ price: (110.04+index*.02).toFixed(2), quantity: String(90+index*30) })) };
  examples["workspace-finbert"] = examples["workspace-news"];
  examples["workspace-execution-engine"] = { operation: "prepare", now: fixtureTimestamp(28), client_id: "authored-synthetic-offline-intent-1", symbol: "SYN001", side: "buy", quantity: "1", reference_price: "100", price_asof: fixtureTimestamp(28), max_notional: "1000", max_position_quantity: "10" };
  const pipelineStamp = index => new Date(Date.UTC(2026, 10, 2, 14, 30 + index)).toISOString();
  const pipelineSymbols = ["SYN101", "SYN102"];
  const pipelineMetadata = Object.fromEntries(pipelineSymbols.map(symbol => [symbol, { sector: "Authored sector", factors: { market: 1 } }]));
  const pipelineLimits = { max_gross: 1, max_abs_net: .5, max_name_weight: .3, max_sector_gross: 1, max_factor_exposure: { market: .5 }, min_cash: "0" };
  examples["workspace-pipeline-bars"] = { source: "authored-pipeline-workbench-v1", classification: "SYNTHETIC", corporate_action_policy: "RAW", currency: "USD", rows: Array.from({ length: 80 }, (_, index) => pipelineSymbols.map((instrument_id, instrument) => { const close = (100 + instrument * 30) * Math.exp(.001 * index + .018 * Math.sin(index / (3 + instrument)) + .007 * Math.cos(index * 1.73 + instrument)); return { instrument_id, timestamp: pipelineStamp(index), available_at: pipelineStamp(index), open: close, high: close, low: close, close, volume: 1000 + 7 * index + instrument }; })).flat() };
  examples["workspace-pipeline-universe"] = { universe_id: "authored-pipeline-universe-v1", source: "authored-universe-workbench-v1", effective_at: "2026-11-01T00:00:00Z", available_at: "2026-11-01T00:00:00Z", members: pipelineSymbols.map(instrument_id => ({ instrument_id, symbol: instrument_id, calendar: "XNYS", currency: "USD" })) };
  examples["workspace-research-dataset"] = { source: "authored-pipeline-workbench-v1", classification: "SYNTHETIC", currency: "USD", universe_id: "authored-pipeline-universe-v1", start: pipelineStamp(0), end: pipelineStamp(79), as_of: pipelineStamp(79), decision_delay_seconds: 0, horizon: 1, lookback: 5, adjustment: "RAW" };
  examples["workspace-financial-wti"] = { operation: "ingest-wti-reference" };
  examples["workspace-financial-reference"] = { operation: "ingest-reference" };
  examples["workspace-financial-search"] = { operation: "search", query: "10-year Treasury yield 2023-01-03", as_of: new Date().toISOString(), limit: 3, expand: true };
  examples["workspace-financial-answer"] = { ...examples["workspace-financial-search"], operation: "answer" };
  examples["workspace-financial-latent"] = { ...examples["workspace-financial-answer"], retrieval_mode: "latent", latent_dimensions: 8 };
  examples["workspace-financial-hybrid"] = { ...examples["workspace-financial-answer"], retrieval_mode: "hybrid", latent_dimensions: 8, extract_facts: true };
  examples["workspace-financial-facts"] = { ...examples["workspace-financial-answer"], extract_facts: true };
  examples["workspace-financial-entity-protocol"] = { operation: "admit-authored", source_id: "gig-authored-entity-protocol-v2", title: "GIG authored entity syntax protocol", license: "GIG-AUTHORED", text: "GIG AUTHORED SYNTHETIC entity syntax protocol. NYSE:BRK.B and NASDAQ:AAPL are source mention examples only. NYSE:BRK.BOGUS is an unsupported whole candidate. Issuer identity, exchange membership and historical eligibility are UNKNOWN. No market observations or trading approval are supplied." };
  examples["workspace-financial-entities"] = { ...examples["workspace-financial-answer"], query: "entity syntax protocol", extract_facts: true, nlp_profile: "v2" };
  const authoredFileTypes = {
    "workspace-financial-pdf": {field: "pdf_base64", label: "Authored PDF · up to 48 KiB", accept: ".pdf,application/pdf", maxBytes: 48*1024},
    "workspace-financial-ocr": {field: "png_base64", label: "Authored grayscale PNG · up to 32 KiB", accept: ".png,image/png", maxBytes: 32*1024}
  };
  examples["workspace-financial-ocr"] = {operation: "admit-scan", source_id: "authored-scan", title: "Authored financial scan", license: "GIG-AUTHORED", png_base64: ""};
  examples["workspace-financial-pdf"] = {operation: "admit-pdf", source_id: "authored-report", title: "Authored financial report", license: "GIG-AUTHORED", pdf_base64: ""};
  examples["workspace-financial-html"] = { operation: "admit-html", source_id: "gig-authored-northwind-fy2024", title: "Northwind Synthetic Co FY2024 results (GIG authored fixture)", license: "GIG-AUTHORED", html: "<html><body><h1>Northwind Synthetic Co FY2024 annual results</h1><p>GIG AUTHORED SYNTHETIC fixture, not an issuer filing. Revenue grew as subscription demand improved.</p><table><caption>Summary financial statements (USD millions)</caption><tr><th></th><th>FY2023</th><th>FY2024</th></tr><tr><td>Revenue</td><td>1,000</td><td>1,120</td></tr><tr><td>Cost of revenue</td><td>(600)</td><td>(650)</td></tr><tr><td>Gross profit</td><td>400</td><td>470</td></tr><tr><td>Operating income</td><td>150</td><td>190.5</td></tr><tr><td>Net income</td><td>(50)</td><td>80</td></tr><tr><td>Diluted EPS</td><td>(0.50)</td><td>0.78</td></tr><tr><td>Net cash provided by operating activities</td><td>120</td><td>210</td></tr><tr><td>Capital expenditures</td><td>(40)</td><td>(60)</td></tr><tr><td>Total assets</td><td>2,000</td><td>2,290</td></tr><tr><td>Total liabilities</td><td>1,200</td><td>1,350</td></tr><tr><td>Total shareholders' equity</td><td>800</td><td>940</td></tr></table><p>Management expects capital expenditures to moderate.</p></body></html>" };
  examples["workspace-financial-peer-admit"] = { ...examples["workspace-financial-html"], source_id: "gig-authored-eastgate-fy2024", title: "Eastgate Synthetic Co FY2024 results (GIG authored fixture)", html: "<html><body><h1>Eastgate Synthetic Co FY2024 annual results</h1><p>GIG AUTHORED SYNTHETIC fixture, not an issuer filing.</p><table><caption>Summary financial statements (USD millions)</caption><tr><th></th><th>FY2023</th><th>FY2024</th></tr><tr><td>Revenue</td><td>640</td><td>656</td></tr><tr><td>Gross profit</td><td>330</td><td>320</td></tr><tr><td>Operating income</td><td>96</td><td>82</td></tr><tr><td>Net income</td><td>61</td><td>58</td></tr><tr><td>Net cash provided by operating activities</td><td>88</td><td>41</td></tr><tr><td>Capital expenditures</td><td>(30)</td><td>(52)</td></tr><tr><td>Total assets</td><td>900</td><td>1,010</td></tr><tr><td>Total liabilities</td><td>400</td><td>505</td></tr><tr><td>Total shareholders' equity</td><td>500</td><td>505</td></tr></table></body></html>" };
  examples["workspace-financial-peers"] = { operation: "peer-comparison", period: "FY2024", as_of: null, companies: [{ company: "Northwind Synthetic", document_ids: ["0".repeat(64)] }, { company: "Eastgate Synthetic", document_ids: ["0".repeat(64)] }] };
  examples["workspace-financial-brief"] = { operation: "company-brief", company: "Northwind Synthetic", document_ids: ["0".repeat(64)], as_of: null };
  examples["workspace-financial-statements"] = { operation: "statements", document_id: "0".repeat(64) };
  examples["workspace-financial-xbrl-admit"] = { operation: "admit-authored", source_id: "gig-authored-xbrl-instance", title: "GIG-authored SYNTHETIC XBRL declarations", license: "GIG-AUTHORED", text: `<?xml version="1.0" encoding="UTF-8"?>
<x:xbrl xmlns:x="http://www.xbrl.org/2003/instance" xmlns:g="urn:gig:authored:taxonomy" xmlns:i="http://www.xbrl.org/2003/iso4217" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<x:context id="c"><x:entity><x:identifier scheme="urn:gig:authored">GIG Authored Entity</x:identifier></x:entity><x:period><x:startDate>2024-01-01</x:startDate><x:endDate>2024-12-31</x:endDate></x:period></x:context>
<x:unit id="USD"><x:measure>i:USD</x:measure></x:unit>
<g:Revenue contextRef="c" unitRef="USD" decimals="2">1234.50</g:Revenue>
<g:Income contextRef="c" unitRef="USD" decimals="2">-10.05</g:Income>
<g:Missing contextRef="c" unitRef="USD" xsi:nil="true"/></x:xbrl>` };
  const instantContext = (key, day) => `<x:context id="${key}"><x:entity><x:identifier scheme="urn:gig:authored">GIG Authored Entity</x:identifier></x:entity><x:period><x:instant>${day}</x:instant></x:period></x:context>`;
  const flowContext = (id, from, to) => `<x:context id="${id}"><x:entity><x:identifier scheme="urn:gig:authored">GIG Authored Entity</x:identifier></x:entity><x:period><x:startDate>${from}</x:startDate><x:endDate>${to}</x:endDate></x:period></x:context>`;
  examples["workspace-financial-quarter-admit"] = {...examples["workspace-financial-xbrl-admit"],
    title: "GIG authored SYNTHETIC revenue reconciliation", source_id: "gig-authored-quarter-revenue",
    text: examples["workspace-financial-xbrl-admit"].text.replace("<x:unit ",
      flowContext("nine", "2024-01-01", "2024-09-30") + flowContext("q4", "2024-10-01", "2024-12-31") +
      "<x:unit ").replace("</x:xbrl>", `
<g:Revenue contextRef="nine" unitRef="USD" decimals="2">930.00</g:Revenue>
<g:Revenue contextRef="q4" unitRef="USD" decimals="2">304.52</g:Revenue>
</x:xbrl>`)};
  examples["workspace-financial-xbrl-quarter"] = {operation: "xbrl-quarter-check", prior_id: "nine",
    cumulative_id: "c", instance_id: null, concept: "urn:gig:authored:taxonomy}Revenue",
    unit: "{http://www.xbrl.org/2003/iso4217}USD", as_of: ""};
  examples["workspace-financial-ttm-admit"] = {...examples["workspace-financial-xbrl-admit"],
    title: "GIG authored SYNTHETIC trailing revenue", source_id: "gig-authored-trailing-revenue",
    text: examples["workspace-financial-xbrl-admit"].text.replace("<x:unit ",
      flowContext("prior", "2024-01-01", "2024-06-30") + flowContext("current", "2025-01-01", "2025-06-30") +
      "<x:unit ").replace("</x:xbrl>", `
<g:Income contextRef="prior" unitRef="USD" decimals="2">-15.00</g:Income>
<g:Income contextRef="current" unitRef="USD" decimals="2">12.50</g:Income>
<g:Revenue contextRef="prior" unitRef="USD" decimals="2">480.00</g:Revenue>
<g:Revenue contextRef="current" unitRef="USD" decimals="2">530.25</g:Revenue>
</x:xbrl>`)};
  examples["workspace-financial-xbrl-ttm"] = { operation: "xbrl-trailing-flow", prior_id: "prior",
    current_id: "current", annual_id: "c", instance_id: null, concept: "urn:gig:authored:taxonomy}Revenue",
    unit: "{http://www.xbrl.org/2003/iso4217}USD", as_of: "" };
  examples["workspace-financial-xbrl-margin"] = { operation: "xbrl-trailing-ratio", prior_id: "prior",
    current_id: "current", annual_id: "c", instance_id: null, numerator: "urn:gig:authored:taxonomy}Income",
    denominator: "urn:gig:authored:taxonomy}Revenue", unit: "{http://www.xbrl.org/2003/iso4217}USD", as_of: "" };
  examples["workspace-financial-bridge-admit"] = {...examples["workspace-financial-xbrl-admit"],
    title: "GIG authored SYNTHETIC cash movements", source_id: "gig-authored-cash-bridge",
    text: examples["workspace-financial-xbrl-admit"].text.replace("<x:unit ", instantContext("start", "2023-12-31") +
      instantContext("end", "2024-12-31") + "<x:unit ").replace("</x:xbrl>", `
<g:Cash contextRef="start" unitRef="USD" decimals="2">90.00</g:Cash>
<g:Cash contextRef="end" unitRef="USD" decimals="2">105.03</g:Cash>
<g:Receipts contextRef="c" unitRef="USD" decimals="2">20.00</g:Receipts>
<g:Paid contextRef="c" unitRef="USD" decimals="2">5.00</g:Paid>
</x:xbrl>`)};
  examples["workspace-financial-xbrl-bridge"] = {operation: "xbrl-balance-bridge",
    instance_id: "0".repeat(64), duration_id: "c", balance: "urn:gig:authored:taxonomy}Cash",
    movements: {"urn:gig:authored:taxonomy}Receipts": 1, "urn:gig:authored:taxonomy}Paid": -1},
    unit: "{http://www.xbrl.org/2003/iso4217}USD", as_of: ""};
  examples["workspace-financial-xbrl-period"] = {operation: "xbrl-period-change",
    ratio: { numerator: "urn:gig:authored:taxonomy}Income", denominator: "urn:gig:authored:taxonomy}Revenue",
      unit: "{http://www.xbrl.org/2003/iso4217}USD" }, base_record_id: "0".repeat(64),
    comparison_record_id: "0".repeat(64), base_context_id: "", comparison_context_id: "", as_of: ""};
  examples["workspace-financial-xbrl-compare"] = { operation: "xbrl-compare", base_record_id: "0".repeat(64), comparison_record_id: "0".repeat(64) };
  examples["workspace-financial-xbrl"] = { operation: "xbrl-instance", document_id: "0".repeat(64) };
  examples["workspace-financial-digest"] = { operation: "synthesize", query: "revenue capital expenditures", as_of: new Date().toISOString(), per_document: 2 };
  examples["workspace-financial-watch"] = { operation: "watch-create", query: "capital expenditures", as_of: new Date().toISOString(), limit: 5 };
  examples["workspace-financial-watch-history"] = { operation: "watch-history", check_ids: ["0".repeat(64)] };
  examples["workspace-financial-watch-check"] = { operation: "watch-check", watch_id: "0".repeat(64), as_of: new Date().toISOString() };
  examples["workspace-financial-investigate"] = { operation: "investigate", title: "Northwind synthetic fixture review", questions: ["revenue", "capital expenditures", "net income"], as_of: new Date().toISOString() };
  examples["workspace-financial-call"] = {"operation": "admit-authored", "source_id": "gig-authored-northwind-q4-call", "title": "Northwind Synthetic Co Q4 2024 earnings call (GIG authored fixture)", "license": "GIG-AUTHORED", "text": "Northwind Synthetic Co fourth quarter 2024 earnings call (GIG authored synthetic fixture)\nPrepared Remarks\nOperator: Good morning and welcome to the Northwind Synthetic fourth quarter call.\nJane Doe - Chief Executive Officer: Thank you. Revenue grew 12% to 1,120 million. We expect full-year 2025 revenue growth of approximately 8% to 10%.\nMargins improved on mix. We will keep investing in the platform.\nRaj Patel, Chief Financial Officer: Operating income was 190.5 million. Capital expenditures could rise if demand holds. Free cash flow was 135 million.\nQuestion-and-Answer Session\nOperator: Our first question comes from Alex Kim.\nAlex Kim (Analyst, Example Securities): Can you size the 2025 capital expenditures? And what drives the margin outlook?\nRaj Patel: We plan to spend roughly 120 million. Pricing is stable.\nJane Doe: Mix should continue to help.\nOperator: The next question comes from Maria Silva.\nMaria Silva (Analyst, Sample Bank): Is there any change to the dividend?\nOperator: That concludes the call.\n"};
  examples["workspace-financial-transcript"] = { operation: "transcript", document_id: "0".repeat(64) };
  examples["workspace-financial-call-revision"] = { ...examples["workspace-financial-call"],
    text: examples["workspace-financial-call"].text.replace("8% to 10%", "6.25% to 8.75%") };
  examples["workspace-financial-guidance-history"] = { operation: "guidance-history", document_id: null, as_of: null };
  examples["workspace-financial-guidance"] = { operation: "guidance-change", base_document_id: "0".repeat(64),
    revised_document_id: "0".repeat(64), as_of: null };
  examples["workspace-financial-compare"] = { operation: "compare", base_document_id: "0".repeat(64), revised_document_id: "0".repeat(64) };
  examples["workspace-financial-mention-diff"] = { operation: "mention-diff", base_document_id: "0".repeat(64), revised_document_id: "0".repeat(64), nlp_profile: "v1" };
  examples["workspace-financial-supply-document"] = {operation: "admit-authored", license: "GIG-AUTHORED",
    title: "Authored synthetic supply declarations", source_id: "gig-authored-supply-claims",
    text: "NYSE:SYNA supplies NASDAQ:SYNB.\nNASDAQ:SYNB does not buy from NYSE:SYNA.\nNYSE:SYNC may supply NASDAQ:SYNB."};
  examples["workspace-financial-dependency-stress"] = {operation: "dependency-stress", path_record_id: null, removed_mentions: []};
  examples["workspace-financial-dependency-changes"] = {operation: "dependency-changes",
    base_record_id: "0".repeat(64), comparison_record_id: "0".repeat(64)};
  examples["workspace-financial-paths"] = {operation: "dependency-paths", document_ids: ["0".repeat(64)],
    focus: "NASDAQ:SYNB", direction: "UPSTREAM", max_hops: 3, as_of: pipelineStamp(79)};
  examples["workspace-financial-supply-claims"] = {operation: "supply-claims", document_ids: ["0".repeat(64)], as_of: pipelineStamp(79)};
  examples["workspace-financial-entity-graph"] = { operation: "entity-graph", document_ids: ["0".repeat(64)], nlp_profile: "v1" };
  examples["workspace-financial-record-replay"] = { operation: "research-replay", record_id: "0".repeat(64) };
  examples["workspace-financial-source-review"] = { operation: "investigation-source-review", record_id: "0".repeat(64) };
  examples["workspace-financial-replay"] = { operation: "replay", snapshot_id: "0".repeat(64) };
  examples["workspace-financial-verify"] = { operation: "verify-citation", snapshot_id: "0".repeat(64), passage_id: "0".repeat(64) };
  examples["workspace-research-rf"] = { dataset_id: "0".repeat(64), model: "random_forest", min_train: 20, test_size: 10, embargo: 1, seed: 17 };
  examples["workspace-research-xt"] = { ...examples["workspace-research-rf"], model: "extra_trees" };
  examples["workspace-research-knn"] = { ...examples["workspace-research-rf"], model: "knn" };
  examples["workspace-research-bayes"] = { ...examples["workspace-research-rf"], model: "bayesian_ridge" };
  examples["workspace-research-gam"] = { ...examples["workspace-research-rf"], model: "additive_spline", min_train: 30 };
  examples["workspace-research-glm"] = { ...examples["workspace-research-rf"], model: "binomial_glm" };
  examples["workspace-research-svr"] = { ...examples["workspace-research-rf"], model: "svr" };
  for (const [key, , , minTrain] of boundedFamilies) examples[boundedKind(key)] = { ...examples["workspace-research-rf"], model: key, min_train: minTrain, seed: 42 };
  for (const [key, , , example] of quantAnalytics) examples[key] = example;
  examples["workspace-calculator-save"] = { operation: "save", kind: "track-record-length", inputs: { sharpe: .1, benchmark: 0, skew: -.5, kurtosis: 5, confidence: .95 } };
  examples["workspace-calculator-replay"] = { operation: "replay", record_id: "0".repeat(64) };
  examples["workspace-calculator-dataset"] = { operation: "from-dataset", dataset_id: "0".repeat(64), kind: "stationary-bootstrap", instrument_id: "US:AAA", field: "return_1", inputs: { mean_block: 5, replications: 100, seed: 1, confidence: .95 } };
  examples["workspace-calculator-covariance"] = { operation: "from-record", record_id: "0".repeat(64), kind: "hierarchical-risk-parity", inputs: {} };
  examples["workspace-calculator-panel-beta"] = { operation: "from-record", record_id: "0".repeat(64), kind: "factor-neutral", factor_source: "SAVED_PANEL_EQUAL_WEIGHT_BETA", decision_at: new Date().toISOString(), inputs: { factor_targets: [1], max_weight: 0.75 } };
  examples["workspace-calculator-factor-neutral"] = { operation: "from-record", record_id: "0".repeat(64), kind: "factor-neutral", factor_exposures_by_instrument: { SYN101: [1], SYN102: [-1] }, inputs: { max_weight: 0.75 } };
  examples["workspace-calculator-size"] = { operation: "from-size", size_id: "0".repeat(64), kind: "historical-var-components", field: "return_1", inputs: { confidence: .95 } };
  examples["workspace-calculator-screen"] = { operation: "from-screen", screen_id: "0".repeat(64), record_id: "0".repeat(64), kind: "risk-parity", inputs: {}, regime_short_bars: 20, regime_long_bars: 60 };
  examples["workspace-calculator-options"] = { operation: "from-options", options_run_id: "0".repeat(64), kind: "svi-smile", inputs: {} };
  examples["workspace-calculator-local-vol"] = { operation: "from-options", options_run_id: "0".repeat(64), kind: "dupire-local-vol", inputs: {} };
  examples["workspace-calculator-size-record"] = { operation: "from-size-record", size_id: "0".repeat(64), record_id: "0".repeat(64), kind: "conditional-stress", inputs: { shocked_assets: [0], shocks: [-0.05] } };
  const screenAllocation = (kind, inputs) => ({ operation: "from-screen", screen_id: "0".repeat(64), record_id: "0".repeat(64), kind, alpha_scale: 0.01, inputs });
  examples["workspace-calculator-market-neutral"] = screenAllocation("market-neutral", { max_gross: 1, max_name: 0.25, risk_aversion: 5 });
  examples["workspace-calculator-multi-period"] = screenAllocation("multi-period-allocation", { linear_costs: [0.001, 0.001], horizon: 6, half_life: 3, risk_aversion: 5, max_name: 0.5 });
  examples["workspace-calculator-robust"] = screenAllocation("robust-allocation", { confidence: 0.9, risk_aversion: 5, max_weight: 1 });
  examples["workspace-calculator-reverse-stress"] = { operation: "from-size-record", size_id: "0".repeat(64), record_id: "0".repeat(64), kind: "reverse-stress", inputs: { target_loss: 0.05 } };
  examples["workspace-calculator-hedge"] = { operation: "from-size-record", size_id: "0".repeat(64), record_id: "0".repeat(64), kind: "hedge-overlay", inputs: { hedge_exposures: [[0.01, 0.01]] } };
  examples["workspace-calculator-model-weights"] = { operation: "from-signal", signal_id: "0".repeat(64), kind: "online-weights", inputs: { switch_rate: 0.02, max_weight: 0.8 } };
  examples["workspace-calculator-surface"] = { operation: "from-options", options_run_id: "0".repeat(64), kind: "ssvi-surface", inputs: {} };
  examples["workspace-calculator-volatility"] = { operation: "from-dataset", dataset_id: "0".repeat(64), kind: "volatility-premium", instrument_id: "US:AAA", field: "return_1", inputs: { implied: [{ days: 5, volatility: 0.3 }, { days: 21, volatility: 0.27 }] } };
  const datasetStudy = (kind, inputs, instruments = ["US:AAA", "US:BBB"], field = "features") => ({ operation: "from-dataset", dataset_id: "0".repeat(64), kind, instruments, field, inputs });
  examples["workspace-calculator-factors"] = { operation: "from-bars", kind: "factor-discovery", request: { source: "your-admitted-source", classification: "SYNTHETIC", currency: "USD", universe_id: "your-universe", start: "2026-01-02T20:00:00+00:00", end: "2026-12-01T20:00:00+00:00", as_of: "2026-12-02T20:00:00+00:00", adjustment: "RAW" }, inputs: { windows: [5, 10, 20], max_selected: 5 } };
  for (const step of Object.keys(alphaTeam)) examples["workspace-alpha-team-" + step] = step === "study"
    ? { operation: step, request: { ...examples["workspace-calculator-factors"].request }, settings: { windows: [5, 10, 20], horizon: 1, cost_bps: 5, max_gross: 1, max_name: 0.25, shortfall_limit: 0.02, drawdown_limit: 0.1, notional: 1000000 } }
    : ["list", "review-all"].includes(step) ? { operation: step } : { operation: step, study_id: "0".repeat(64), ...(step === "simulate" ? { terms: { capital: 1000000, max_participation: 0.05, spread_bps: 4, impact: 0.5, fee_bps: 0.5, borrow_bps: 50 } } : {}) };
  const barStudy = (kind, inputs) => ({ operation: "from-bars", kind, request: { ...examples["workspace-calculator-factors"].request }, inputs });
  const barEvents = () => [{ instrument_id: "US:AAA", timestamp: "2026-04-28T21:05:00+00:00", surprise: 0.04 }, { instrument_id: "US:BBB", timestamp: "2026-05-05T12:30:00+00:00", surprise: -0.02 }];
  examples["workspace-calculator-events"] = barStudy("event-study-panel", { events: barEvents(), before: 5, after: 10 });
  examples["workspace-calculator-event-drift"] = barStudy("event-drift", { events: barEvents(), holds: [1, 5, 10, 20], cost_bps: 5 });
  examples["workspace-calculator-basket"] = { ...barStudy("cointegrated-basket", { entry: 2, leave: 0.5, stop: 4 }), instruments: ["US:AAA", "US:BBB"] };
  examples["workspace-calculator-dispersion"] = { ...barStudy("dispersion-trade", { weights: [0.6, 0.4], implied_volatilities: [0.28, 0.34], index_volatility: 0.25, horizon: 21, cost_points: 0.005 }), instruments: ["US:AAA", "US:BBB"] };
  const barStudyKinds = ["workspace-calculator-factors", "workspace-calculator-events", "workspace-calculator-event-drift", "workspace-calculator-basket", "workspace-calculator-dispersion"];
  examples["workspace-calculator-tuning"] = datasetStudy("model-tuning", { model: "RIDGE", trials: 16, seed: 0 });
  examples["workspace-calculator-contribution"] = datasetStudy("feature-contribution", {});
  examples["workspace-calculator-retraining"] = datasetStudy("retraining-policy", { intervals: [5, 21] });
  examples["workspace-calculator-drift"] = datasetStudy("feature-drift", { recent_periods: 5 });
  const datasetStudyKinds = ["workspace-calculator-tuning", "workspace-calculator-contribution", "workspace-calculator-retraining", "workspace-calculator-drift"];
  const screenAllocationKinds = ["workspace-calculator-market-neutral", "workspace-calculator-multi-period", "workspace-calculator-robust"];
  const sizeRiskKinds = ["workspace-calculator-reverse-stress", "workspace-calculator-hedge"];
  examples["workspace-research-gpr"] = { dataset_id: "0".repeat(64), model: "gaussian_process", min_train: 20, test_size: 10, embargo: 1, seed: 17 };
  examples["workspace-research-model"] = { dataset_id: "0".repeat(64), model: "ridge", min_train: 20, test_size: 10, embargo: 1, seed: 17 };
  examples["workspace-research-predict"] = { run_id: "0".repeat(64), dataset_id: "0".repeat(64) };
  examples["workspace-research-allocate"] = { fill_risk: { max_annual_vol: 0.5, n_factors: 1, min_obs: 40, shrinkage: 0.15 }, run_id: "0".repeat(64), now: pipelineStamp(79), initial_cash: "100000", n_long: 1, n_short: 1, gross_leverage: .2, max_name_weight: .1, lot_size: "1", price_tick: "0.01", max_age_seconds: 3600, annualization: 98280, metadata: pipelineMetadata, limits: pipelineLimits, commission_bps: 5, slippage_bps: 5 };
  examples["workspace-research-prepare"] = { allocation_id: "0".repeat(64), now: pipelineStamp(79) };
  const pipelineMarks = Object.fromEntries(examples["workspace-pipeline-bars"].rows.slice(-2).map(row => [row.instrument_id, { price: row.close.toFixed(2), as_of: row.timestamp }]));
  examples["workspace-portfolio-accounting"] = { operation: "reconcile", initial_cash: "100000", now: pipelineStamp(79), marks: pipelineMarks, max_age_seconds: 60, metadata: pipelineMetadata, limits: pipelineLimits };
  examples["workspace-offline-dispatch"] = { operation: "dispatch", now: pipelineStamp(79) };
  examples["workspace-offline-fill"] = { operation: "fill", now: pipelineStamp(79), client_id: "copy-a-prepared-client-id", quantity: "1", price: pipelineMarks.SYN101.price, fee: "0.10" };
  examples["workspace-schedule-twap"] = { operation: "schedule-twap", now: pipelineStamp(79), client_id: "authored-offline-twap-v1", symbol: "SYN101", side: "buy", quantity: "2", start: pipelineStamp(79), end: pipelineStamp(81), slices: 2, lot_size: "1", max_notional: "1000", max_position_quantity: "1000" };
  examples["workspace-advance-clock"] = { operation: "advance-clock", now: pipelineStamp(79), marks: { SYN101: { reference_price: pipelineMarks.SYN101.price, price_asof: pipelineStamp(79) } } };
  examples["workspace-pairs-research"] = { dataset_id: "0".repeat(64), training_window: 30, test_size: 10, embargo: 1, alpha: .05, entry_z: 1.5, cost_bps: 10, borrow_bps: 0, max_gross: .2, process_variance: .00001, observation_variance: .01 };
  examples["workspace-pairs-replay"] = { run_id: "0".repeat(64) };
  examples["workspace-model-budget"] = { run_ids: [], now: pipelineStamp(79), lookback: 20, min_ic_observations: 5,
    model_budget: { max_model_weight_bps: 6000, min_active_models: 2 } };
  examples["workspace-model-deletion"] = { ...examples["workspace-model-budget"],
    model_budget: { ...examples["workspace-model-budget"].model_budget, require_stable_leaders: true } };
  examples["workspace-model-holdout"] = { ...examples["workspace-model-budget"], lookback: 40,
    model_budget: { ...examples["workspace-model-budget"].model_budget, validation_dates: 8, omit_dates: 2, paired_blocks_bps: 9000, max_vote_rotation_bps: 1000,
      carry: {annual_long_funding_bps: 500, annual_short_borrow_bps: 1500},
      entry_capacity: {gross_usd: 10000, prior_bars: 10, participation_bps: 100}, one_way_cost_bps: [0, 5, 25, 100] } };
  examples["workspace-model-overlap"] = { ...examples["workspace-model-budget"],
    model_budget: { ...examples["workspace-model-budget"].model_budget, overlap: { min_dates: 10, max_mean_absolute_rank_bps: 8000 } } };
  examples["workspace-model-trials"] = { ...examples["workspace-model-budget"], lookback: 60,
    model_budget: { ...examples["workspace-model-budget"].model_budget, multiple_testing: { declared_trials: null, family_alpha_bps: 500 } } };
  examples["workspace-research-signals"] = { run_ids: ["0".repeat(64)], now: pipelineStamp(79), lookback: 20, min_ic_observations: 5, max_ic_drift_psi: 0.25, min_ic_ir: 0.0, min_ic_tstat: 0.0 };
  examples["workspace-signals-replay"] = { signal_id: "0".repeat(64) };
  examples["workspace-research-screen"] = { signal_id: "0".repeat(64), buy_threshold: .25, sell_threshold: -.25 };
  examples["workspace-research-discover"] = { operation: "from-runs", run_ids: ["0".repeat(64)], now: pipelineStamp(79), lookback: 20, min_ic_observations: 5, buy_threshold: .25, sell_threshold: -.25 };
  examples["workspace-research-factor"] = { operation: "from-dataset", dataset_id: "0".repeat(64), now: pipelineStamp(79), mode: "market_neutral_momentum", momentum_lookback: 20, reversion_lookback: 5, momentum_weight: .5, reversion_weight: .5, buy_threshold: .25, sell_threshold: -.25 };
  examples["workspace-research-options"] = { operation: "link-options", screen_id: "0".repeat(64), options_run_id: "0".repeat(64) };
  examples["workspace-research-options-scan"] = { operation: "scan-options", screen_id: "0".repeat(64), options_run_ids: ["0".repeat(64), "1".repeat(64)] };
  workspaceActions["workspace-research-options-basket"] = "research-screen";
  examples["workspace-research-options-basket"] = { operation: "options-basket", structures_id: "0".repeat(64),
    basket_policy: { ranks: [1], max_units_each: 4, max_debit_usd: "3000", entry_fee_per_contract_usd: "0.65",
      max_abs_vega_usd: "100", max_expiry_loss_usd: "250",
      pre_expiry: {days: 5, max_loss_usd: "125", max_gross_delta_usd: "5000", offset_review: {lot_size: 1, max_shares_per_name: 100}, shocks: [
        {spot_bps: -500, iv_bps: 300}, {spot_bps: 0, iv_bps: 0}, {spot_bps: 500, iv_bps: -200}]},
      spot_shocks_bps: [-2000, 0, 2000] } };
  examples["workspace-research-options-structures"] = { operation: "options-structures", screen_id: "0".repeat(64), options_run_ids: ["0".repeat(64)], width_strikes: 1 };
  examples["workspace-research-monitor"] = { operation: "monitor", signal_ids: ["0".repeat(64), "1".repeat(64)], buy_threshold: .25, sell_threshold: -.25 };
  examples["workspace-research-enrich"] = { operation: "enrich-mentions", screen_id: "0".repeat(64), document_id: "0".repeat(64), nlp_profile: "v2" };
  examples["workspace-research-fi-findings"] = { operation: "annotate-fi-findings", screen_id: "0".repeat(64), entity_graph_id: "0".repeat(64), nlp_profile: "v2", policy: "annotate", weight_demote: 0.85 };
  examples["workspace-fi-findings-replay"] = { operation: "annotate-fi-findings-replay", findings_id: "0".repeat(64) };
  examples["workspace-monitor-replay"] = { operation: "monitor-replay", monitor_id: "0".repeat(64) };
  examples["workspace-enrich-replay"] = { operation: "enrich-mentions-replay", enrichment_id: "0".repeat(64) };
  examples["workspace-options-scan-replay"] = { operation: "scan-options-replay", scan_id: "0".repeat(64) };
  examples["workspace-options-structures-replay"] = { operation: "options-structures-replay", structures_id: "0".repeat(64) };
  examples["workspace-options-link-replay"] = { operation: "link-options-replay", link_id: "0".repeat(64) };
  examples["workspace-screen-replay"] = { screen_id: "0".repeat(64) };
  examples["workspace-options-admit"] = {"source":"authored-bsm-chain-workbench-v1","classification":"SYNTHETIC","feed":"MODELED_FIXTURE_NOT_OPRA","underlying_id":"SYN101","currency":"USD","event_at":"2026-11-02T15:49:00+00:00","acquired_at":"2026-11-02T15:49:00+00:00","knowledge_at":"2026-11-02T15:49:00+00:00","spot":110,"spot_source_identity":"authored-synthetic-spot-110","spot_event_at":"2026-11-02T15:49:00+00:00","spot_knowledge_at":"2026-11-02T15:49:00+00:00","quotes":[{"contract_id":"AUTHORED:SYN101:0:100:CALL","expiry":"2026-12-02T15:49:00+00:00","strike":100,"right":"CALL","multiplier":100,"style":"EUROPEAN","bid":10.40472,"ask":10.42472,"volume":120,"open_interest":200},{"contract_id":"AUTHORED:SYN101:0:100:PUT","expiry":"2026-12-02T15:49:00+00:00","strike":100,"right":"PUT","multiplier":100,"style":"EUROPEAN","bid":0.248822,"ask":0.268822,"volume":120,"open_interest":200},{"contract_id":"AUTHORED:SYN101:0:110:CALL","expiry":"2026-12-02T15:49:00+00:00","strike":110,"right":"CALL","multiplier":100,"style":"EUROPEAN","bid":3.095022,"ask":3.115022,"volume":130,"open_interest":210},{"contract_id":"AUTHORED:SYN101:0:110:PUT","expiry":"2026-12-02T15:49:00+00:00","strike":110,"right":"PUT","multiplier":100,"style":"EUROPEAN","bid":2.914497,"ask":2.934497,"volume":130,"open_interest":210},{"contract_id":"AUTHORED:SYN101:0:120:CALL","expiry":"2026-12-02T15:49:00+00:00","strike":120,"right":"CALL","multiplier":100,"style":"EUROPEAN","bid":0.396894,"ask":0.416894,"volume":140,"open_interest":220},{"contract_id":"AUTHORED:SYN101:0:120:PUT","expiry":"2026-12-02T15:49:00+00:00","strike":120,"right":"PUT","multiplier":100,"style":"EUROPEAN","bid":10.191742,"ask":10.211742,"volume":140,"open_interest":220},{"contract_id":"AUTHORED:SYN101:1:100:CALL","expiry":"2027-01-02T15:49:00+00:00","strike":100,"right":"CALL","multiplier":100,"style":"EUROPEAN","bid":11.310087,"ask":11.330087,"volume":120,"open_interest":200},{"contract_id":"AUTHORED:SYN101:1:100:PUT","expiry":"2027-01-02T15:49:00+00:00","strike":100,"right":"PUT","multiplier":100,"style":"EUROPEAN","bid":0.993654,"ask":1.013654,"volume":120,"open_interest":200},{"contract_id":"AUTHORED:SYN101:1:110:CALL","expiry":"2027-01-02T15:49:00+00:00","strike":110,"right":"CALL","multiplier":100,"style":"EUROPEAN","bid":4.732927,"ask":4.752927,"volume":130,"open_interest":210},{"contract_id":"AUTHORED:SYN101:1:110:PUT","expiry":"2027-01-02T15:49:00+00:00","strike":110,"right":"PUT","multiplier":100,"style":"EUROPEAN","bid":4.366483,"ask":4.386483,"volume":130,"open_interest":210},{"contract_id":"AUTHORED:SYN101:1:120:CALL","expiry":"2027-01-02T15:49:00+00:00","strike":120,"right":"CALL","multiplier":100,"style":"EUROPEAN","bid":1.417172,"ask":1.437172,"volume":140,"open_interest":220},{"contract_id":"AUTHORED:SYN101:1:120:PUT","expiry":"2027-01-02T15:49:00+00:00","strike":120,"right":"PUT","multiplier":100,"style":"EUROPEAN","bid":11.000716,"ask":11.020716,"volume":140,"open_interest":220}]};
  examples["workspace-options-research"] = {"source":"authored-bsm-chain-workbench-v1","classification":"SYNTHETIC","underlying_id":"SYN101","observation_at":"2026-11-02T15:49:00+00:00","as_of":"2026-11-02T15:49:00+00:00","max_age_seconds":3600,"rate":0.03,"dividend_yield":0.01,"positions":[{"contract_id":"AUTHORED:SYN101:0:110:CALL","quantity":2},{"contract_id":"AUTHORED:SYN101:0:110:PUT","quantity":-1}],"spot_shocks":[-0.1,0,0.1],"volatility_shocks":[-0.02,0,0.02]};
  examples["workspace-options-replay"] = { run_id: "0".repeat(64) };
  examples["workspace-allocate-signals"] = { ...examples["workspace-research-allocate"], signal_id: "0".repeat(64) };
  delete examples["workspace-allocate-signals"].run_id;
  examples["workspace-allocate-screen"] = { ...examples["workspace-research-allocate"], screen_id: "0".repeat(64) };
  delete examples["workspace-allocate-screen"].run_id;
  examples["workspace-research-strategy"] = { ...examples["workspace-allocate-screen"], operation: "simulate", fill: true };
  examples["workspace-research-size"] = { operation: "size", screen_id: "0".repeat(64), now: pipelineStamp(79), portfolio_notional: "100000", max_name_notional: "25000", lot_size: 1, max_age_seconds: 86400, target_volatility: "0.15", max_expected_shortfall: "0.05", max_adv_participation: "0.1", adv_lookback_bars: 20, previous_size_id: "0".repeat(64), max_size_turnover: "0.2", annualization: 252 , findings_id: "0".repeat(64), calculator_record_id: "0".repeat(64) };
  examples["workspace-research-cycle"] = { ...examples["workspace-allocate-screen"], operation: "cycle", run_ids: ["0".repeat(64)], lookback: 20, min_ic_observations: 5, buy_threshold: .25, sell_threshold: -.25, portfolio_notional: "100000", max_name_notional: "25000", vol_scale: "1", estimate_cost: true, spread_bps: "4", impact_eta: "0.10", adv_lookback_bars: 20, fill: true };
  delete examples["workspace-research-cycle"].screen_id;
  const scheduledModels = { ...examples["workspace-research-cycle"], ...examples["workspace-model-budget"], fill: false };
  delete scheduledModels.operation;
  delete scheduledModels.now;
  examples["workspace-ensemble-schedule"] = { operation: "schedule", action: "cycle", now: pipelineStamp(79),
    cadence_seconds: 3600, max_ticks: 1, min_ic_ir: 0, min_qualified_weight_bps: 7500, request: scheduledModels };
  examples["workspace-strategy-replay"] = { operation: "replay", strategy_id: "0".repeat(64) };
  examples["workspace-size-replay"] = { operation: "size-replay", size_id: "0".repeat(64) };
  examples["workspace-cycle-replay"] = { operation: "cycle-replay", cycle_id: "0".repeat(64) };
  examples["workspace-research-watch"] = { operation: "watch", signal_ids: ["0".repeat(64), "1".repeat(64)], buy_threshold: .25, sell_threshold: -.25, now: "2024-01-02T00:00:00Z", portfolio_notional: "100000", max_name_notional: "25000", lot_size: 1, vol_scale: "1", options_run_ids: ["0".repeat(64)], document_id: "0".repeat(64), nlp_profile: "v2" };
  examples["workspace-watch-replay"] = { operation: "watch-replay", watch_id: "0".repeat(64) };
  examples["workspace-research-exit-eval"] = { operation: "exit-eval", size_id: "0".repeat(64), stop_loss_pct: "0.05", take_profit_pct: "0.1", horizon_bars: 20 };
  examples["workspace-exit-eval-replay"] = { operation: "exit-eval-replay", exit_eval_id: "0".repeat(64) };
  examples["workspace-research-feedback"] = { operation: "feedback", exit_eval_ids: ["0".repeat(64)] };
  examples["workspace-feedback-replay"] = { operation: "feedback-replay", feedback_id: "0".repeat(64) };
  examples["workspace-research-invalidate"] = { operation: "invalidate", screen_id: "0".repeat(64), reason: "MANUAL", now: "2026-03-22T20:00:00+00:00" };
  examples["workspace-invalidate-replay"] = { operation: "invalidate-replay", invalidation_id: "0".repeat(64) };
  examples["workspace-research-schedule"] = { operation: "schedule", action: "cycle", cadence_seconds: 3600, max_ticks: 8, now: pipelineStamp(79), request: { dataset_id: "0".repeat(64), mode: "market_neutral_momentum", momentum_lookback: 20, reversion_lookback: 5, buy_threshold: .25, sell_threshold: -.25, portfolio_notional: "100000", max_name_notional: "25000", lot_size: 1, vol_scale: "1", estimate_cost: true, spread_bps: "4", impact_eta: "0.10", adv_lookback_bars: 20, initial_cash: "100000", n_long: 1, n_short: 1, gross_leverage: 0.2, max_name_weight: 0.1, max_age_seconds: 86400, annualization: 252, metadata: pipelineMetadata, limits: pipelineLimits, fill: false }, exit_eval: true, stop_loss_pct: "0.05", take_profit_pct: "0.10", horizon_bars: 5, feedback_every_n_ticks: 2, min_ic_ir: 0.0, min_ic_half_life_steps: 1.0, alpha_decay_action: "soft_skip", cost_rebalance: true, rebalance_mode: "SKIP_BELOW_COST", min_trade_notional: "100", factor_exposure: true, n_factors: 3, min_obs: 40, lookback: 40, max_ex_ante_vol: "0.35", factor_breach_action: "soft_skip", factor_rebalance: true, factor_rebalance_mode: "SHRINK_TO_VOL", materialize_rebalance: true, factor_attribution: true, attribution_horizon_bars: 5 };
  examples["workspace-schedule-recovery"] = {operation: "schedule-recovery", schedule_id: "0".repeat(64)};
  examples["workspace-compare-outcomes"] = { operation: "compare-outcomes", left_outcome_id: null, right_outcome_id: null };
  examples["workspace-exit-capacity"] = { ...examples["workspace-compare-outcomes"], delay_review: true, delayed_economics: true, timing_review: true,
    exit_capacity: {bars: 3, participation_bps: 100, volume_retained_bps: 5000} };
  examples["workspace-compare-outcomes-replay"] = { operation: "compare-outcomes-replay", comparison_id: null };
  examples["workspace-schedule-outcome-replay"] = { operation: "schedule-outcome-replay", outcome_id: "0".repeat(64) };
  examples["workspace-schedule-outcome"] = { operation: "schedule-outcome", carry: { annual_long_funding_bps: 500, annual_short_borrow_bps: 1500 }, one_way_cost_bps: [0, 5, 10, 25], schedule_id: "0".repeat(64), tick_id: "0".repeat(64), outcome_dataset_id: "0".repeat(64), now: pipelineStamp(79) };
  examples["workspace-research-schedule-tick"] = { operation: "schedule-tick", schedule_id: "0".repeat(64), now: pipelineStamp(79) };
  examples["workspace-research-due-schedules"] = { operation: "due-schedules", now: "2026-03-22T21:00:00+00:00", limit: 32 };
  examples["workspace-research-tick-due"] = { operation: "tick-due", now: "2026-03-22T21:00:00+00:00", limit: 8 };
  examples["workspace-allocate-screen"].trade_capacity = {bars: 20, participation_bps: 1000, volume_retained_bps: 8000};
  examples["workspace-research-estimate-cost"] = { operation: "estimate-cost", size_id: "0".repeat(64), now: pipelineStamp(79), previous_size_id: "0".repeat(64), spread_bps: "4", commission_bps: "1", impact_eta: "0.10", adv_lookback_bars: 20 };
  examples["workspace-estimate-cost-replay"] = { operation: "estimate-cost-replay", cost_id: "0".repeat(64) };
  examples["workspace-research-cost-rebalance"] = { operation: "cost-rebalance", size_id: "0".repeat(64), cost_id: "0".repeat(64), now: pipelineStamp(80), mode: "SKIP_BELOW_COST", min_trade_notional: "1000", max_one_way_bps: "50", max_cost_nav: "0.001", alpha_scale: "0.01" };
  examples["workspace-cost-rebalance-replay"] = { operation: "cost-rebalance-replay", rebalance_id: "0".repeat(64) };
  examples["workspace-size-from-rebalance"] = { operation: "size-from-rebalance", rebalance_id: "0".repeat(64), now: pipelineStamp(77), lot_size: 1 };
  examples["workspace-research-factor-exposure"] = { operation: "factor-exposure", size_id: "0".repeat(64), now: pipelineStamp(79), n_factors: 3, min_obs: 40, lookback: 40, shrinkage: 0.15, max_ex_ante_vol: "0.35", max_systematic_share: 0.9, annualization: 252 };
  examples["workspace-factor-exposure-replay"] = { operation: "factor-exposure-replay", exposure_id: "0".repeat(64) };
  examples["workspace-research-factor-rebalance"] = { operation: "factor-rebalance", size_id: "0".repeat(64), now: pipelineStamp(79), mode: "SHRINK_TO_VOL", n_factors: 3, min_obs: 40, lookback: 40, shrinkage: 0.15, max_ex_ante_vol: "0.25", annualization: 252 };
  examples["workspace-factor-rebalance-replay"] = { operation: "factor-rebalance-replay", factor_rebalance_id: "0".repeat(64) };
  examples["workspace-research-factor-attribution"] = { operation: "factor-attribution", size_id: "0".repeat(64), now: pipelineStamp(76), horizon_bars: 5, n_factors: 3, min_obs: 40, lookback: 40, shrinkage: 0.15, annualization: 252 };
  examples["workspace-factor-attribution-replay"] = { operation: "factor-attribution-replay", attribution_id: "0".repeat(64) };
  examples["workspace-research-pairs"] = { operation: "from-pairs", pair_run_id: "0".repeat(64), now: pipelineStamp(79), buy_threshold: .01, sell_threshold: -.01 };
  examples["workspace-research-signals-pairs"] = { operation: "from-pairs", pair_run_id: "0".repeat(64), now: pipelineStamp(79) };
  examples["workspace-allocate-pairs"] = { ...examples["workspace-research-allocate"], pair_run_id: "0".repeat(64) };
  delete examples["workspace-allocate-pairs"].run_id;
  examples["workspace-options-overlay"] = { checkpoint_id: "0".repeat(64), options_run_id: "0".repeat(64), now: pipelineStamp(79), max_age_seconds: 3600, limits: { max_abs_delta_notional: 100000, max_abs_gamma_dollar: 100000, max_abs_vega_per_point: 100000, max_abs_scenario_loss: 100000 } };
  examples["workspace-options-overlay-replay"] = { overlay_id: "0".repeat(64) };
  const fundedNow = "2026-11-02T15:49:00Z";
  const fundedOption = "AUTHORED:SYN101:0:110:PUT";
  examples["workspace-funded-initialize"] = { operation: "initialize", now: fundedNow, initial_cash: "100000" };
  examples["workspace-funded-register"] = { operation: "register", now: fundedNow, instruments: [
    { instrument_id: "SYN101", kind: "EQUITY", currency: "USD", multiplier: 1 },
    { instrument_id: fundedOption, kind: "OPTION", underlying_id: "SYN101", currency: "USD", multiplier: 100, expiry: "2026-12-02T15:49:00Z", strike: "110", right: "PUT", style: "EUROPEAN", settlement: "CASH" }
  ] };
  examples["workspace-funded-reserve"] = { operation: "reserve", now: fundedNow, client_id: "authored-funded-put-1", instrument_id: fundedOption, side: "buy", quantity: "2", limit_price: "3", price_asof: fundedNow, fee_budget: "2" };
  examples["workspace-funded-dispatch"] = { operation: "dispatch", now: fundedNow };
  examples["workspace-funded-fill"] = { operation: "event", now: fundedNow, event: { event_id: "authored-funded-fill-1", client_id: "authored-funded-put-1", kind: "FILL", occurred_at: fundedNow, quantity: "1", price: "2.924497", fee: "0.10" } };
  examples["workspace-funded-cancel"] = { operation: "cancel", now: fundedNow, client_id: "authored-funded-put-1" };
  examples["workspace-funded-mark"] = { operation: "mark", now: fundedNow, marks: { SYN101: { price: "110", as_of: fundedNow }, [fundedOption]: { price: "2.924497", as_of: fundedNow } }, max_age_seconds: 3600 };
  examples["workspace-funded-settle"] = { operation: "settle", now: "2026-12-02T15:49:00Z", settlement_id: "authored-funded-expiry-1", instrument_id: fundedOption, spot: "100", observed_at: "2026-12-02T15:49:00Z", available_at: "2026-12-02T15:49:00Z", fee: "0" };
  examples["workspace-funded-state"] = { operation: "state", now: fundedNow };
  examples["workspace-funded-fx-rates"] = { operation: "admit", provider: "ECB_REFERENCE_FX", currencies: ["USD", "GBP"],
    start: "2026-11-02", end: "2026-12-02", acquired_at: "2026-12-02T18:00:00Z",
    csv_text: "Date,USD,GBP\n2026-11-02,1.25,0.70\n2026-12-02,1.00,0.80\n" };
  examples["workspace-funded-translation"] = { operation: "period-translation", group_by: "UNDERLYING", now: "2026-12-02T18:00:00Z", currency: "GBP",
    reference_id: "0".repeat(64), opening_snapshot_id: "0".repeat(64), closing_snapshot_id: "0".repeat(64) };
  examples["workspace-funded-period"] = { operation: "period-attribution", group_by: "UNDERLYING", now: fundedNow, opening_snapshot_id: "0".repeat(64), closing_snapshot_id: "0".repeat(64) };
  examples["workspace-funded-replay"] = { operation: "replay", now: fundedNow, snapshot_id: "0".repeat(64) };
  examples["workspace-economic-research"] = { kind: "CPU", run_ids: ["0".repeat(64)], now: pipelineStamp(79), annualization: 98280, cost_bps_grid: [0, 10], slippage_bps_grid: [0, 5], notional: 10000, participation_limit: .1, declared_trials: 4, bootstrap_repetitions: 100, block_size: 5, seed: 17 };
  examples["workspace-economic-replay"] = { report_id: "0".repeat(64) };
  const microStamp = milliseconds => new Date(Date.UTC(2026, 10, 2, 15, 48) + milliseconds).toISOString();
  const microEvents = Array.from({ length: 12 }, (_, index) => {
    const event_at = microStamp(index * 1000), trade_at = microStamp(index * 1000 + 500);
    const bid = 99.9 + .02 * index, ask = 100.1 + .02 * index;
    return [{ event_id: `authored-quote-${index}`, kind: "QUOTE", event_at, acquired_at: event_at, knowledge_at: event_at, sequence: index * 2, bid, ask, bid_size: 10 + index, ask_size: 16 + index },
      { event_id: `authored-print-${index}`, kind: "TRADE", event_at: trade_at, acquired_at: trade_at, knowledge_at: trade_at, sequence: index * 2 + 1, price: index % 2 ? bid : ask, size: 1 + index % 3 }];
  }).flat();
  examples["workspace-microstructure-admit"] = { source: "authored-sprint6-events", classification: "SYNTHETIC", feed: "AUTHORED_PRINT_AND_QUOTE_FIXTURE", instrument_id: "SYN101", currency: "USD", events: microEvents };
  examples["workspace-microstructure-research"] = { source: "authored-sprint6-events", classification: "SYNTHETIC", feed: "AUTHORED_PRINT_AND_QUOTE_FIXTURE", instrument_id: "SYN101", start: microStamp(0), end: microStamp(11500), as_of: microStamp(11500), max_quote_age_ns: 5000000000, lag_ns: 0, bucket_volume: 5, window_buckets: 2, participation_rate: .1, proposed_quantity: 1 };
  workspaceActions["workspace-passive-queue"] = "microstructure-research";
  examples["workspace-passive-queue"] = { ...examples["workspace-microstructure-research"], passive_side: "SELL", proposed_quantity: 3 };
  workspaceActions["workspace-route-replay"] = "microstructure-replay";
  examples["workspace-route-replay"] = { report_id: "0".repeat(64) };
  workspaceActions["workspace-route-second-book"] = "microstructure-admit";
  workspaceActions["workspace-route-simulate"] = "microstructure-research";
  examples["workspace-route-second-book"] = { ...examples["workspace-microstructure-admit"], source: "authored-venue-b",
    events: [{...microEvents[22], event_id: "venue-b-quote", bid: 100.12, ask: 100.31, ask_size: 12}] };
  examples["workspace-route-simulate"] = { operation: "route", feed: "AUTHORED_PRINT_AND_QUOTE_FIXTURE", instrument_id: "SYN101",
    stress: {retained_depth_bps: 7500, parent_cap_per_venue_bps: 6000},
    as_of: microStamp(11500), max_quote_age_ns: 1000000000, side: "BUY", quantity: 32, limit_usd: "100.35",
    venues: [{source: "authored-sprint6-events", fee_usd_per_unit: "0.001"}, {source: "authored-venue-b", fee_usd_per_unit: "0.02"}] };
  examples["workspace-microstructure-replay"] = { report_id: "0".repeat(64) };
  examples["workspace-funded-risk"] = { now: fundedNow, max_age_seconds: 3600, options_run_ids: ["0".repeat(64)], marks: JSON.parse(JSON.stringify(examples["workspace-funded-mark"].marks)), limits: { max_gross_notional: 100000, max_name_notional: 50000, max_abs_delta_notional: 100000, max_abs_gamma_dollar: 1000000, max_abs_vega_per_point: 100000, max_abs_theta_per_day: 100000, max_scenario_loss: 50000, min_available_cash: 0 }, scenarios: [ { name: "authored-spot-down", spot_shocks: { SYN101: -.1 }, vol_shocks: { SYN101: .02 }, elapsed_days: 0 }, { name: "authored-spot-up", spot_shocks: { SYN101: .1 }, vol_shocks: { SYN101: 0 }, elapsed_days: 0 } ] };
  workspaceActions["workspace-funded-delta-lots"] = "funded-delta-bands";
  examples["workspace-funded-delta-lots"] = { stress_offset: true, report_id: "0".repeat(64), offset: { underlying_id: "SYN101", lot_size: 5, max_shares: 20, fee_per_share_usd: "0.01" } };
  examples["workspace-funded-delta-bands"] = { report_id: "0".repeat(64) };
  examples["workspace-funded-loss-screen"] = { report_id: "0".repeat(64), loss_target_usd: 100, nav_horizon_days: 5, reverse_stress: {scenario: "authored-spot-down", steps: 10} };
  examples["workspace-funded-risk-replay"] = { report_id: "0".repeat(64) };
  examples["workspace-funded-factor-risk"] = { ...JSON.parse(JSON.stringify(examples["workspace-funded-risk"])), metadata: { SYN101: { sector: "Authored synthetic sector", factors: { market: 1 } } }, metadata_source_identity: "AUTHORED_NOT_OBSERVED_FACTOR_METADATA", metadata_available_at: fundedNow };
  Object.assign(examples["workspace-funded-factor-risk"].limits, { max_sector_gross_notional: 100000, max_abs_factor_exposure: { market: 100000 } });
  const lifecycleSplitAt = "2026-11-04T15:49:00Z", lifecyclePayAt = "2026-11-06T15:49:00Z";
  examples["workspace-lifecycle-configure"] = { operation: "configure", now: fundedNow, settlement_policy: "EXPLICIT_EQUITY_DATES" };
  examples["workspace-lifecycle-split"] = { operation: "admit", now: "2026-11-03T21:00:00Z", action: { action_id: "authored-split-SYN101", revision: 1, instrument_id: "SYN101", source: "AUTHORED_SYNTHETIC_ACTION_FIXTURE", kind: "SPLIT", known_at: "2026-11-03T21:00:00Z", effective_at: lifecycleSplitAt, record_at: lifecycleSplitAt, pay_at: lifecycleSplitAt, ratio_new: 2, ratio_old: 1 } };
  examples["workspace-lifecycle-dividend"] = { operation: "admit", now: lifecycleSplitAt, action: { action_id: "authored-dividend-SYN101", revision: 1, instrument_id: "SYN101", source: "AUTHORED_SYNTHETIC_ACTION_FIXTURE", kind: "CASH_DIVIDEND", known_at: lifecycleSplitAt, effective_at: "2026-11-05T15:49:00Z", record_at: "2026-11-05T15:49:00Z", pay_at: lifecyclePayAt, amount_per_share: "1" } };
  examples["workspace-lifecycle-accrue"] = { operation: "accrue", now: "2026-11-05T15:49:00Z", action_hash: "0".repeat(64) };
  examples["workspace-lifecycle-dividend-revise"] = { operation: "admit", now: "2026-11-05T16:00:00Z", action: { ...examples["workspace-lifecycle-dividend"].action, revision: 2, known_at: "2026-11-05T16:00:00Z", amount_per_share: "0.5" } };
  examples["workspace-lifecycle-dividend-cancel"] = { operation: "admit", now: "2026-11-05T16:30:00Z", action: { ...examples["workspace-lifecycle-dividend"].action, revision: 3, known_at: "2026-11-05T16:30:00Z", amount_per_share: "0", status: "CANCELLED" } };
  examples["workspace-lifecycle-apply"] = { operation: "apply", now: lifecycleSplitAt, action_hash: "0".repeat(64) };
  examples["workspace-lifecycle-state"] = { operation: "state", now: lifecyclePayAt };
  examples["workspace-lifecycle-replay"] = { operation: "replay", now: lifecyclePayAt, snapshot_id: "0".repeat(64) };
  examples["workspace-statement-admit"] = { source: "authored-statement-supplier", statement_id: "authored-equity-1", observed_at: fundedNow, available_at: fundedNow, currency: "USD", balances: { cash: "899.8", nav: "999.8", realized_gross_pnl: "0", unrealized_pnl: "0", fees: "0.2", reserved_cash: "0", available_cash: "899.8" }, positions: [{ instrument_id: "SYN101", kind: "EQUITY", currency: "USD", multiplier: 1, quantity: "10", cost_basis: "100", market_value: "100", unrealized_pnl: "0" }], orders: [{ client_id: "authored-statement-stock", instrument_id: "SYN101", side: "buy", quantity: "10", filled: "10", limit_price: "10", state: "FILLED", acknowledged: true, created_at: fundedNow, updated_at: fundedNow }], fills: [{ execution_id: "authored-statement-fill", client_id: "authored-statement-stock", instrument_id: "SYN101", side: "buy", quantity: "10", price: "10", fee: "0.2", occurred_at: fundedNow }], settlements: [], reservations: [] };
  examples["workspace-statement-reconcile"] = { statement_hash: "0".repeat(64), snapshot_id: "0".repeat(64), now: fundedNow };
  examples["workspace-statement-replay"] = { report_id: "0".repeat(64) };
  examples["workspace-observed-fetch"] = { operation: "fetch", provider: "ECB_REFERENCE_FX", currencies: ["USD", "GBP", "JPY"], start: "2025-01-01", end: "2025-12-31" };
  const referenceCsv = "Date,USD,GBP,JPY\n" + Array.from({ length: 100 }, (_, i) => `${new Date(Date.UTC(2025, 0, 1+i)).toISOString().slice(0, 10)},${[0, 1, 2].map(j => (1+j*10+.01*Math.sin(i/3+j)+i*.0001).toFixed(6)).join(",")}`).join("\n");
  examples["workspace-observed-admit"] = { operation: "admit", provider: "ECB_REFERENCE_FX", currencies: ["USD", "GBP", "JPY"], start: "2025-01-01", end: "2025-04-10", acquired_at: "2026-11-03T15:00:00Z", csv_text: referenceCsv };
  examples["workspace-observed-research"] = { operation: "research", snapshot_id: "0".repeat(64), model: "ridge", training_observations: 60, test_observations: 20, embargo: 1, seed: 17 };
  examples["workspace-observed-evaluate"] = { operation: "evaluate", report_id: "0".repeat(64), bootstrap_replications: 500, block_length: 5, seed: 17 };
  examples["workspace-observed-evaluation-replay"] = { operation: "evaluation-replay", evaluation_id: "0".repeat(64) };
  examples["workspace-equity-fetch"] = { operation: "fetch", provider: "UCI_DOW_JONES_WEEKLY_2011", symbols: ["AA", "IBM"], start: "2011-01-07", end: "2011-06-24" };
  const equityColumns = "quarter,stock,date,open,high,low,close,volume,percent_change_price,percent_change_volume_over_last_wk,previous_weeks_volume,next_weeks_open,next_weeks_close,percent_change_next_weeks_price,days_to_next_dividend,percent_return_next_dividend";
  const equityCsv = equityColumns + "\n" + [7, 14, 21].map(day => `1,AA,1/${day}/2011,$10.10,$12.00,$9.50,$11.25,10000,11.3861,,,$99.00,$101.00,2.0202,3,9`).join("\n");
  examples["workspace-equity-admit"] = { operation: "admit", provider: "UCI_DOW_JONES_WEEKLY_2011", symbols: ["AA"], start: "2011-01-07", end: "2011-01-21", acquired_at: "2026-11-03T19:00:00Z", csv_text: equityCsv };
  examples["workspace-equity-replay"] = { operation: "replay", snapshot_id: "0".repeat(64) };
  examples["workspace-observed-replay"] = { operation: "replay", report_id: "0".repeat(64) };
  function loadExample() {
    const kind = $("analytics-kind").value;
    const fileType = authoredFileTypes[kind];
    $("pdf-upload").classList.toggle("hidden", !fileType);
    if (fileType) {
      $("authored-file-label").textContent = fileType.label;
      $("authored-pdf").accept = fileType.accept;
    }
    $("authored-pdf").value = "";
    $("pdf-status").textContent = "";
    const example = JSON.parse(JSON.stringify(examples[kind]));
    if (["workspace-financial-search", "workspace-financial-answer", "workspace-financial-latent", "workspace-financial-hybrid", "workspace-financial-facts", "workspace-financial-entities", "workspace-financial-digest", "workspace-financial-watch", "workspace-financial-watch-check", "workspace-financial-investigate"].includes(kind)) example.as_of = new Date().toISOString();
    if (["workspace-financial-statements", "workspace-financial-transcript", "workspace-financial-xbrl"].includes(kind) && workflowReferences.financial_document_id) example.document_id = workflowReferences.financial_document_id;
    if (["workspace-financial-xbrl-quarter", "workspace-financial-xbrl-ttm", "workspace-financial-xbrl-margin"].includes(kind)) Object.assign(example, {
      instance_id: workflowReferences.xbrl_latest_record_id, as_of: new Date().toISOString()});
    if (kind === "workspace-financial-xbrl-bridge") Object.assign(example, {
      instance_id: workflowReferences.xbrl_latest_record_id || example.instance_id,
      duration_id: workflowReferences.xbrl_latest_duration || "", as_of: new Date().toISOString()});
    if (kind === "workspace-financial-xbrl-period") Object.assign(example, {
      base_record_id: workflowReferences.xbrl_base_record_id || example.base_record_id,
      comparison_record_id: workflowReferences.xbrl_latest_record_id || example.comparison_record_id,
      base_context_id: workflowReferences.xbrl_base_duration || "", comparison_context_id: workflowReferences.xbrl_latest_duration || "",
      as_of: new Date().toISOString()});
    if (kind === "workspace-financial-xbrl-compare" && workflowReferences.xbrl_base_record_id) Object.assign(example, { base_record_id: workflowReferences.xbrl_base_record_id, comparison_record_id: workflowReferences.xbrl_latest_record_id });
    if (kind === "workspace-financial-dependency-stress") {
      example.path_record_id = workflowReferences.latest_path_id;
      example.removed_mentions = (workflowReferences.path_candidates || []).slice(0, 1);
    }
    if (kind === "workspace-financial-dependency-changes") Object.assign(example, {
      base_record_id: workflowReferences.earlier_path_id || example.base_record_id,
      comparison_record_id: workflowReferences.latest_path_id || example.comparison_record_id});
    if (["workspace-financial-paths", "workspace-financial-supply-claims"].includes(kind)) {
      example.as_of = new Date().toISOString();
      if (workflowReferences.financial_document_id) example.document_ids = [workflowReferences.financial_document_id];
    }
    if (kind === "workspace-financial-entity-graph" && workflowReferences.financial_document_id) example.document_ids = [workflowReferences.financial_document_id];
    if (kind === "workspace-financial-peers") {
      example.as_of = new Date().toISOString();
      [workflowReferences.financial_base_document_id, workflowReferences.financial_document_id].forEach((id, i) => { if (id) example.companies[i].document_ids = [id]; });
    }
    if (kind === "workspace-financial-brief") {
      example.as_of = new Date().toISOString();
      if (workflowReferences.financial_document_id) example.document_ids = [workflowReferences.financial_document_id];
    }
    if (kind === "workspace-financial-investigate" && workflowReferences.financial_questions?.length) Object.assign(example, {
      title: workflowReferences.financial_questions_title, questions: [...workflowReferences.financial_questions] });
    if (kind === "workspace-financial-guidance-history") Object.assign(example, {
      document_id: workflowReferences.financial_document_id, as_of: new Date().toISOString() });
    if (kind === "workspace-financial-guidance") example.as_of = new Date().toISOString();
    if (["workspace-financial-compare", "workspace-financial-mention-diff", "workspace-financial-guidance"].includes(kind) && workflowReferences.financial_base_document_id) Object.assign(example, { base_document_id: workflowReferences.financial_base_document_id, revised_document_id: workflowReferences.financial_document_id });
    if (kind === "workspace-financial-watch-history" && workflowReferences.watch_check_ids?.length) example.check_ids = [...workflowReferences.watch_check_ids];
    if (kind === "workspace-research-cycle" && workflowReferences.financial_watch_id) {
      example.financial_watch_id = workflowReferences.financial_watch_id;
      example.financial_watch_policy = "annotate";
    }
    if (kind === "workspace-financial-watch-check" && workflowReferences.financial_watch_id) example.watch_id = workflowReferences.financial_watch_id;
    if (kind === "workspace-financial-record-replay" && workflowReferences.financial_record_id) example.record_id = workflowReferences.financial_record_id;
    if (kind === "workspace-financial-source-review" && workflowReferences.financial_investigation_id) example.record_id = workflowReferences.financial_investigation_id;
    if (kind === "workspace-calculator-replay" && workflowReferences.calculator_record_id) example.record_id = workflowReferences.calculator_record_id;
    if (kind === "workspace-calculator-dataset" && workflowReferences.dataset_id) example.dataset_id = workflowReferences.dataset_id;
    if (["workspace-calculator-covariance", "workspace-calculator-factor-neutral", "workspace-calculator-panel-beta"].includes(kind) && (workflowReferences.calculator_covariance_id || workflowReferences.calculator_record_id)) example.record_id = workflowReferences.calculator_covariance_id || workflowReferences.calculator_record_id;
    if (kind === "workspace-calculator-size" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-calculator-screen" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-calculator-screen" && workflowReferences.calculator_record_id) example.record_id = workflowReferences.calculator_record_id;
    if (["workspace-calculator-options", "workspace-calculator-local-vol"].includes(kind) && workflowReferences.options_run_id) example.options_run_id = workflowReferences.options_run_id;
    if (kind === "workspace-calculator-size-record" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-calculator-size-record" && workflowReferences.calculator_record_id) example.record_id = workflowReferences.calculator_record_id;
    if (kind === "workspace-calculator-surface" && workflowReferences.options_run_id) example.options_run_id = workflowReferences.options_run_id;
    if (kind === "workspace-calculator-volatility" && workflowReferences.dataset_id) example.dataset_id = workflowReferences.dataset_id;
    if (Object.hasOwn(example, "study_id") && workflowReferences.alpha_study_id) example.study_id = workflowReferences.alpha_study_id;
    if ([...barStudyKinds, "workspace-alpha-team-study"].includes(kind) && workflowReferences.dataset_request) {
      const { source, classification, currency, universe_id, start, end, as_of, adjustment } = workflowReferences.dataset_request;
      example.request = { source, classification, currency, universe_id, start, end, as_of, adjustment };
    }
    if (datasetStudyKinds.includes(kind) && workflowReferences.dataset_id) {
      example.dataset_id = workflowReferences.dataset_id;
      if (workflowReferences.dataset_instruments) example.instruments = workflowReferences.dataset_instruments;
    }
    if (kind === "workspace-calculator-model-weights" && workflowReferences.signal_id) example.signal_id = workflowReferences.signal_id;
    if (screenAllocationKinds.includes(kind) && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (sizeRiskKinds.includes(kind) && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if ([...screenAllocationKinds, ...sizeRiskKinds].includes(kind) && (workflowReferences.calculator_covariance_id || workflowReferences.calculator_record_id)) example.record_id = workflowReferences.calculator_covariance_id || workflowReferences.calculator_record_id;
    if (kind === "workspace-financial-replay" && workflowReferences.financial_snapshot_id) example.snapshot_id = workflowReferences.financial_snapshot_id;
    if (kind === "workspace-financial-verify") {
      if (workflowReferences.financial_snapshot_id) example.snapshot_id = workflowReferences.financial_snapshot_id;
      if (workflowReferences.financial_passage_id) example.passage_id = workflowReferences.financial_passage_id;
    }
    if (["workspace-lifecycle-apply", "workspace-lifecycle-accrue"].includes(kind) && workflowReferences.lifecycle_action_hash) example.action_hash = workflowReferences.lifecycle_action_hash;
    if (kind === "workspace-lifecycle-replay" && workflowReferences.funded_snapshot_id) example.snapshot_id = workflowReferences.funded_snapshot_id;
    if (kind === "workspace-statement-reconcile") { if (workflowReferences.statement_hash) example.statement_hash = workflowReferences.statement_hash; if (workflowReferences.funded_snapshot_id) example.snapshot_id = workflowReferences.funded_snapshot_id; }
    if (kind === "workspace-statement-replay" && workflowReferences.statement_report_id) example.report_id = workflowReferences.statement_report_id;
    if (kind === "workspace-observed-research" && workflowReferences.observed_snapshot_id) example.snapshot_id = workflowReferences.observed_snapshot_id;
    if (kind === "workspace-equity-replay" && workflowReferences.equity_snapshot_id) example.snapshot_id = workflowReferences.equity_snapshot_id;
    if (kind === "workspace-observed-evaluate" && workflowReferences.observed_report_id) example.report_id = workflowReferences.observed_report_id;
    if (kind === "workspace-observed-evaluation-replay" && workflowReferences.observed_evaluation_id) example.evaluation_id = workflowReferences.observed_evaluation_id;
    if (kind === "workspace-observed-replay" && workflowReferences.observed_report_id) example.report_id = workflowReferences.observed_report_id;

    if ((["workspace-research-model", "workspace-research-gpr", "workspace-research-rf", "workspace-research-xt", "workspace-research-svr", "workspace-research-knn", "workspace-research-bayes", "workspace-research-glm", "workspace-research-gam", "workspace-research-predict"].includes(kind) || isBoundedKind(kind)) && workflowReferences.dataset_id) example.dataset_id = workflowReferences.dataset_id;
    if (["workspace-research-predict", "workspace-research-allocate"].includes(kind) && workflowReferences.run_id) example.run_id = workflowReferences.run_id;
    if (kind === "workspace-pairs-research" && workflowReferences.dataset_id) example.dataset_id = workflowReferences.dataset_id;
    if (kind === "workspace-pairs-replay" && workflowReferences.pair_run_id) example.run_id = workflowReferences.pair_run_id;
    if (kind === "workspace-options-replay" && workflowReferences.options_run_id) example.run_id = workflowReferences.options_run_id;
    if (kind === "workspace-ensemble-schedule") example.request.run_ids = [...nominatedRuns.values()];
    if (["workspace-model-budget", "workspace-model-deletion", "workspace-model-holdout", "workspace-model-trials", "workspace-model-overlap"].includes(kind)) example.run_ids = [...nominatedRuns.values()];
    if (kind === "workspace-research-signals" && workflowReferences.run_id) example.run_ids = [workflowReferences.run_id];
    if (kind === "workspace-signals-replay" && workflowReferences.signal_id) example.signal_id = workflowReferences.signal_id;
    if (kind === "workspace-allocate-signals" && workflowReferences.signal_id) example.signal_id = workflowReferences.signal_id;
    if (kind === "workspace-allocate-screen" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-research-strategy" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-research-size" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-research-size" && workflowReferences.findings_id) example.findings_id = workflowReferences.findings_id;
    if (kind === "workspace-research-size" && workflowReferences.calculator_record_id) example.calculator_record_id = workflowReferences.calculator_record_id;
    if (kind === "workspace-research-size" && workflowReferences.size_id) example.previous_size_id = workflowReferences.size_id;
    if (kind === "workspace-research-cycle" && workflowReferences.run_id) example.run_ids = [workflowReferences.run_id];
    if (kind === "workspace-research-enrich" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-research-enrich" && workflowReferences.financial_document_id) example.document_id = workflowReferences.financial_document_id;
    if (kind === "workspace-research-fi-findings" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-research-fi-findings" && workflowReferences.financial_record_id) example.entity_graph_id = workflowReferences.financial_record_id;
    if (kind === "workspace-fi-findings-replay" && workflowReferences.findings_id) example.findings_id = workflowReferences.findings_id;
    if (kind === "workspace-monitor-replay" && workflowReferences.monitor_id) example.monitor_id = workflowReferences.monitor_id;
    if (kind === "workspace-enrich-replay" && workflowReferences.enrichment_id) example.enrichment_id = workflowReferences.enrichment_id;
    if (kind === "workspace-options-scan-replay" && workflowReferences.scan_id) example.scan_id = workflowReferences.scan_id;
    if (kind === "workspace-research-options-basket" && workflowReferences.basis_structures_id) example.structures_id = workflowReferences.basis_structures_id;
    if (kind === "workspace-options-structures-replay" && workflowReferences.structures_id) example.structures_id = workflowReferences.structures_id;
    if (kind === "workspace-options-link-replay" && workflowReferences.link_id) example.link_id = workflowReferences.link_id;
    if (kind === "workspace-strategy-replay" && workflowReferences.strategy_id) example.strategy_id = workflowReferences.strategy_id;
    if (kind === "workspace-size-replay" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-research-estimate-cost" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-estimate-cost-replay" && workflowReferences.cost_id) example.cost_id = workflowReferences.cost_id;
    if (kind === "workspace-research-cost-rebalance" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-research-cost-rebalance" && workflowReferences.cost_id) example.cost_id = workflowReferences.cost_id;
    if (kind === "workspace-cost-rebalance-replay" && workflowReferences.rebalance_id) example.rebalance_id = workflowReferences.rebalance_id;
    if (kind === "workspace-size-from-rebalance" && workflowReferences.rebalance_id) example.rebalance_id = workflowReferences.rebalance_id;
    if (kind === "workspace-size-from-rebalance" && workflowReferences.factor_rebalance_id) {
      example.factor_rebalance_id = workflowReferences.factor_rebalance_id;
      delete example.rebalance_id;
    }
    if (kind === "workspace-research-factor-exposure" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-factor-exposure-replay" && workflowReferences.exposure_id) example.exposure_id = workflowReferences.exposure_id;
    if (kind === "workspace-research-factor-rebalance" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-research-factor-rebalance" && workflowReferences.exposure_id) {
      example.exposure_id = workflowReferences.exposure_id;
      for (const key of ["annualization", "n_factors", "min_obs", "lookback", "shrinkage"]) delete example[key];
    }
    if (kind === "workspace-factor-rebalance-replay" && workflowReferences.factor_rebalance_id) example.factor_rebalance_id = workflowReferences.factor_rebalance_id;
    if (kind === "workspace-research-factor-attribution" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-factor-attribution-replay" && workflowReferences.attribution_id) example.attribution_id = workflowReferences.attribution_id;
    if (kind === "workspace-cycle-replay" && workflowReferences.cycle_id) example.cycle_id = workflowReferences.cycle_id;
    if (kind === "workspace-research-watch" && workflowReferences.signal_id && workflowReferences.signal_id_prev) example.signal_ids = [workflowReferences.signal_id_prev, workflowReferences.signal_id];
    if (kind === "workspace-research-watch" && workflowReferences.options_run_id) example.options_run_ids = [workflowReferences.options_run_id];
    if (kind === "workspace-watch-replay" && workflowReferences.watch_id) example.watch_id = workflowReferences.watch_id;
    if (kind === "workspace-research-exit-eval" && workflowReferences.size_id) example.size_id = workflowReferences.size_id;
    if (kind === "workspace-exit-eval-replay" && workflowReferences.exit_eval_id) example.exit_eval_id = workflowReferences.exit_eval_id;
    if (kind === "workspace-research-feedback" && workflowReferences.exit_eval_id) example.exit_eval_ids = [workflowReferences.exit_eval_id];
    if (kind === "workspace-feedback-replay" && workflowReferences.feedback_id) example.feedback_id = workflowReferences.feedback_id;
    if (kind === "workspace-research-invalidate" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-invalidate-replay" && workflowReferences.invalidation_id) example.invalidation_id = workflowReferences.invalidation_id;
    if (kind === "workspace-research-schedule" && workflowReferences.dataset_id) example.request.dataset_id = workflowReferences.dataset_id;
    if (kind === "workspace-schedule-recovery" && workflowReferences.schedule_id) example.schedule_id = workflowReferences.schedule_id;
    if (kind === "workspace-compare-outcomes" || kind === "workspace-exit-capacity") {
      example.left_outcome_id = workflowReferences.prior_outcome_id;
      example.right_outcome_id = workflowReferences.outcome_id;
    }
    if (kind === "workspace-compare-outcomes-replay") example.comparison_id = workflowReferences.matched_id;
    if (kind === "workspace-schedule-outcome-replay" && workflowReferences.outcome_id) example.outcome_id = workflowReferences.outcome_id;
    if (kind === "workspace-schedule-outcome") {
      if (workflowReferences.schedule_id) example.schedule_id = workflowReferences.schedule_id;
      if (workflowReferences.tick_id) example.tick_id = workflowReferences.tick_id;
      if (workflowReferences.dataset_id) example.outcome_dataset_id = workflowReferences.dataset_id;
    }
    if (kind === "workspace-research-schedule-tick" && workflowReferences.schedule_id) example.schedule_id = workflowReferences.schedule_id;
    if ((kind === "workspace-research-pairs" || kind === "workspace-research-signals-pairs") && workflowReferences.pair_run_id) example.pair_run_id = workflowReferences.pair_run_id;
    if (kind === "workspace-research-screen" && workflowReferences.signal_id) example.signal_id = workflowReferences.signal_id;
    if (kind === "workspace-research-discover" && workflowReferences.run_id) example.run_ids = [workflowReferences.run_id];
    if (kind === "workspace-research-factor" && workflowReferences.dataset_id) example.dataset_id = workflowReferences.dataset_id;
    if (kind === "workspace-research-options" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-research-options" && workflowReferences.options_run_id) example.options_run_id = workflowReferences.options_run_id;
    if (kind === "workspace-research-options-scan" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-research-options-scan" && workflowReferences.options_run_id) example.options_run_ids = [workflowReferences.options_run_id];
    if (kind === "workspace-research-options-structures" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-research-options-structures" && workflowReferences.options_run_id) example.options_run_ids = [workflowReferences.options_run_id];
    if (kind === "workspace-screen-replay" && workflowReferences.screen_id) example.screen_id = workflowReferences.screen_id;
    if (kind === "workspace-allocate-pairs" && workflowReferences.pair_run_id) example.pair_run_id = workflowReferences.pair_run_id;
    if (kind === "workspace-options-overlay" && workflowReferences.checkpoint_id) example.checkpoint_id = workflowReferences.checkpoint_id;
    if (kind === "workspace-options-overlay" && workflowReferences.options_run_id) example.options_run_id = workflowReferences.options_run_id;
    if (kind === "workspace-options-overlay-replay" && workflowReferences.overlay_id) example.overlay_id = workflowReferences.overlay_id;
    if (kind === "workspace-economic-research" && workflowReferences.run_id) example.run_ids = [workflowReferences.run_id];
    if (kind === "workspace-economic-replay" && workflowReferences.economic_report_id) example.report_id = workflowReferences.economic_report_id;
    if (kind === "workspace-funded-loss-screen" && workflowReferences.funded_risk_id) {
      if (workflowReferences.funded_scenario) {
        example.reverse_stress.scenario = workflowReferences.funded_scenario;
        example.attribute_scenario = workflowReferences.funded_scenario;
      }
      else delete example.reverse_stress;
    }
    if (kind === "workspace-route-replay" && workflowReferences.route_report_id) example.report_id = workflowReferences.route_report_id;
    if (kind === "workspace-microstructure-replay" && workflowReferences.microstructure_report_id) example.report_id = workflowReferences.microstructure_report_id;
    if (["workspace-funded-period", "workspace-funded-translation"].includes(kind)) {
      if (kind === "workspace-funded-translation" && workflowReferences.observed_snapshot_id) example.reference_id = workflowReferences.observed_snapshot_id;
      if (workflowReferences.funded_period_open_id) example.opening_snapshot_id = workflowReferences.funded_period_open_id;
      if (workflowReferences.funded_snapshot_id) example.closing_snapshot_id = workflowReferences.funded_snapshot_id;
      if (kind === "workspace-funded-period" && workflowReferences.funded_snapshot_at) example.now = workflowReferences.funded_snapshot_at;
    }
    if (kind === "workspace-funded-replay" && workflowReferences.funded_snapshot_id) example.snapshot_id = workflowReferences.funded_snapshot_id;
    if (["workspace-funded-risk", "workspace-funded-factor-risk"].includes(kind) && workflowReferences.options_run_id) example.options_run_ids = [workflowReferences.options_run_id];
    if (["workspace-funded-risk-replay", "workspace-funded-loss-screen", "workspace-funded-delta-lots", "workspace-funded-delta-bands"].includes(kind) && workflowReferences.funded_risk_id) example.report_id = workflowReferences.funded_risk_id;
    if (kind === "workspace-research-prepare" && workflowReferences.allocation_id) example.allocation_id = workflowReferences.allocation_id;
    if (kind === "workspace-offline-dispatch" && workflowReferences.prepared_allocation_id) example.allocation_id = workflowReferences.prepared_allocation_id;
    if (kind === "workspace-offline-fill" && workflowReferences.prepared_client_ids.length) example.client_id = workflowReferences.prepared_client_ids[0];
    $("analytics-input").value = JSON.stringify(example, null, 2);
    $("run-analysis").textContent = workspaceActions[kind] ? (kind === "workspace-simulate" ? "Run offline simulation" : kind === "workspace-research" ? "Run and save research" : "Admit and save locally") : "Run local calculation";
    if (kind === "workspace-train-sequence") $("run-analysis").textContent = "Train CPU research model";
    if (kind === "workspace-predict-sequence") $("run-analysis").textContent = "Run saved model inference";
    if (kind === "workspace-treasury") $("run-analysis").textContent = "Fetch public Treasury data";
    if (kind === "workspace-finbert") $("run-analysis").textContent = "Analyze with local licensed model";
    if (kind === "workspace-execution-engine") $("run-analysis").textContent = "Prepare offline intent";
    if (kind === "workspace-research-dataset") $("run-analysis").textContent = "Build persisted dataset";
    if (["workspace-research-model", "workspace-research-gpr", "workspace-research-rf", "workspace-research-xt", "workspace-research-svr", "workspace-research-knn", "workspace-research-bayes", "workspace-research-glm", "workspace-research-gam"].includes(kind) || isBoundedKind(kind)) $("run-analysis").textContent = "Run saved-data research";
    if (kind === "workspace-financial-verify") $("run-analysis").textContent = "Verify saved citation";
    if (kind === "workspace-financial-watch-check") $("run-analysis").textContent = "Check saved watch now";
    if (kind === "workspace-financial-record-replay") $("run-analysis").textContent = "Replay saved research record";
    if (kind === "workspace-financial-source-review") $("run-analysis").textContent = "Review pinned source grounding";
    if (kind === "workspace-financial-mention-diff") $("run-analysis").textContent = "Compare cited mentions";
    if (kind === "workspace-financial-peer-admit") $("run-analysis").textContent = "Admit second company";
    if (kind === "workspace-financial-peers") $("run-analysis").textContent = "Compare companies";
    if (kind === "workspace-financial-brief") $("run-analysis").textContent = "Build company brief";
    if (kind === "workspace-financial-entity-graph") $("run-analysis").textContent = "Build entity co-mention graph";
    if (kind === "workspace-calculator-save") $("run-analysis").textContent = "Save calculation";
    if (kind === "workspace-calculator-replay") $("run-analysis").textContent = "Replay saved calculation";
    if (kind === "workspace-calculator-dataset") $("run-analysis").textContent = "Calculate from saved dataset";
    if (kind === "workspace-calculator-covariance") $("run-analysis").textContent = "Allocate from saved covariance";
    if (kind === "workspace-calculator-panel-beta") $("run-analysis").textContent = "Propose beta-target weights";
    if (kind === "workspace-calculator-factor-neutral") $("run-analysis").textContent = "Propose factor-neutral weights";
    if (kind === "workspace-calculator-size") $("run-analysis").textContent = "Bind research sizes";
    if (kind === "workspace-calculator-screen") $("run-analysis").textContent = "Allocate from research screen";
    if (kind === "workspace-calculator-options") $("run-analysis").textContent = "Fit volatility model from options run";
    if (kind === "workspace-calculator-local-vol") $("run-analysis").textContent = "Derive local volatility from saved grid";
    if (kind === "workspace-calculator-size-record") $("run-analysis").textContent = "Stress from research sizes";
    if (screenAllocationKinds.includes(kind)) $("run-analysis").textContent = "Propose research weights";
    if (kind === "workspace-calculator-surface") $("run-analysis").textContent = "Fit surface from options run";
    if (kind === "workspace-calculator-volatility") $("run-analysis").textContent = "Compare with saved returns";
    if (datasetStudyKinds.includes(kind)) $("run-analysis").textContent = "Study saved dataset";
    if (barStudyKinds.includes(kind)) $("run-analysis").textContent = kind === "workspace-calculator-factors" ? "Search stored bars" : "Study stored bars";
    if (workspaceActions[kind] === "alpha-team") $("run-analysis").textContent = alphaTeam[kind.slice(21)][0];
    if (kind === "workspace-calculator-model-weights") $("run-analysis").textContent = "Weight models from saved results";
    if (kind === "workspace-calculator-reverse-stress") $("run-analysis").textContent = "Find the loss scenario";
    if (kind === "workspace-calculator-hedge") $("run-analysis").textContent = "Propose hedge units";
    if (kind === "workspace-research-predict") $("run-analysis").textContent = "Replay saved model";
    if (kind === "workspace-research-allocate") $("run-analysis").textContent = "Construct offline targets";
    if (kind === "workspace-research-prepare") $("run-analysis").textContent = "Prepare offline target intents";
    if (kind === "workspace-portfolio-accounting") $("run-analysis").textContent = "Reconcile simulated account";
    if (kind === "workspace-offline-dispatch") $("run-analysis").textContent = example.allocation_id ? "Dispatch this allocation offline" : "Dispatch all ready offline intents";
    if (kind === "workspace-offline-fill") $("run-analysis").textContent = "Apply explicit simulated fill";
    if (kind === "workspace-schedule-twap") $("run-analysis").textContent = "Save offline TWAP schedule";
    if (kind === "workspace-advance-clock") $("run-analysis").textContent = "Advance explicit simulation clock";
    const sprint5Labels = { "workspace-options-overlay": "Evaluate hypothetical options overlay", "workspace-options-overlay-replay": "Replay saved options overlay", "workspace-pairs-research": "Run saved-data pair research", "workspace-pairs-replay": "Replay saved pair experiment", "workspace-options-admit": "Admit authored options fixture", "workspace-options-research": "Run historical options research", "workspace-options-replay": "Replay saved options research", "workspace-research-signals": "Score saved OOS model evidence", "workspace-signals-replay": "Replay saved research scores", "workspace-research-screen": "Label research buy/hold/sell", "workspace-research-discover": "Discover from saved model runs", "workspace-research-factor": "Discover market-neutral or momentum factors", "workspace-research-options": "Link options research candidates", "workspace-research-options-scan": "Scan options opportunities", "workspace-research-options-structures": "Discover multi-leg option structures", "workspace-research-monitor": "Monitor successive research screens", "workspace-research-enrich": "Enrich screen with FI mentions", "workspace-research-fi-findings": "Annotate screen from FI findings", "workspace-fi-findings-replay": "Replay FI findings annotation", "workspace-monitor-replay": "Replay research monitor", "workspace-enrich-replay": "Replay FI screen enrichment", "workspace-options-scan-replay": "Replay options opportunity scan", "workspace-options-structures-replay": "Replay options structures", "workspace-options-link-replay": "Replay options research link", "workspace-screen-replay": "Replay research screen", "workspace-allocate-signals": "Construct targets from research scores", "workspace-allocate-screen": "Construct targets from research screen", "workspace-research-strategy": "Simulate offline strategy", "workspace-research-size": "Size research positions", "workspace-research-cycle": "Run research opportunity cycle", "workspace-strategy-replay": "Replay strategy simulation", "workspace-size-replay": "Replay research position sizes", "workspace-size-from-rebalance": "Materialize size from rebalance", "workspace-cycle-replay": "Replay research opportunity cycle", "workspace-research-watch": "Watch then size and scan", "workspace-research-exit-eval": "Evaluate stop/take-profit paths", "workspace-research-feedback": "Aggregate exit-path feedback", "workspace-research-invalidate": "Invalidate research lineage", "workspace-research-schedule": "Schedule research scan", "workspace-research-schedule-tick": "Tick research schedule", "workspace-research-due-schedules": "List due research schedules", "workspace-research-tick-due": "Tick all due schedules", "workspace-research-estimate-cost": "Estimate pre-trade size costs", "workspace-estimate-cost-replay": "Replay pre-trade cost estimate", "workspace-research-pairs": "Discover from pair research", "workspace-research-signals-pairs": "Score pair research weights", "workspace-watch-replay": "Replay research watch pass", "workspace-exit-eval-replay": "Replay exit evaluation", "workspace-feedback-replay": "Replay strategy feedback", "workspace-invalidate-replay": "Replay strategy invalidation", "workspace-allocate-pairs": "Construct targets from eligible pair", "workspace-research-factor-exposure": "Attribute PCA factor exposures from size", "workspace-factor-exposure-replay": "Replay saved factor exposure", "workspace-research-factor-rebalance": "Propose factor shrink-to-vol", "workspace-factor-rebalance-replay": "Replay factor rebalance", "workspace-research-factor-attribution": "Attribute factor path PnL", "workspace-factor-attribution-replay": "Replay factor attribution"};
    if (sprint5Labels[kind]) $("run-analysis").textContent = sprint5Labels[kind];
    const specialScopes = {
      "workspace-funded-initialize": "Initialize a separate SIMULATED USD cash account using the existing offline OMS and durable outbox classes. Cash is explicit and cannot be reset. No brokerage connection or real order is involved.",
      "workspace-funded-register": "Register explicit equity and European cash-settled option identities and multipliers for the SIMULATED account. Unsupported borrowing, exercise styles and liabilities must be rejected rather than assigned zero.",
      "workspace-funded-reserve": "Reserve premium cash and fee budgets for fully paid long positions before an offline intent is admitted. Sales may close owned inventory only; borrowing and new short liabilities are unsupported. Outstanding intentions retain reservations. A scoped check is not a global funding or production readiness claim.",
      "workspace-funded-dispatch": "Explicitly send durable intents only to the local SYNTHETIC counterparty. Acknowledgement is not a fill; no brokerage or paper order is submitted.",
      "workspace-funded-fill": "Apply an explicitly requested SIMULATED partial fill. Contract multiplier, premium cash flow and fees affect the durable account; this is distinct from a hypothetical research overlay.",
      "workspace-funded-cancel": "Explicitly cancel a remaining offline intention through the existing simulated lifecycle. Reservations release only under the supported confirmed transition.",
      "workspace-funded-mark": "Reconcile SIMULATED positions, exact cash, premium and fee flows using explicit fresh marks. Missing liabilities and unsupported financing remain unknown; no global funding certification is implied.",
      "workspace-funded-settle": "Apply the declared European CASH-settlement assumption using an explicit underlying observation at exact expiry. No physical delivery, American early exercise or observed broker assignment is inferred.",
      "workspace-funded-state": "Inspect the separate SIMULATED cash-account lifecycle and funding evidence. This does not fetch quotes, place orders or replace missing marks.",
      "workspace-funded-fx-rates": "Save two synthetic daily rates for the simulated reporting example. No external fetch.",
      "workspace-funded-translation": "Select a saved daily FX vintage and two reconciled USD snapshots. Both dates must match exactly. Reporting only, no cash conversion.",
      "workspace-funded-period": "Compare two chronological, reconciled USD account snapshots. Changes in cash, market value and dividend receivables must agree with realized and unrealized P&L, dividend income and fees.",
      "workspace-funded-replay": "Verify and reload an immutable SIMULATED account snapshot. Historical replay does not reapprove a current portfolio or reset its capital.",
      "workspace-economic-research": "Evaluate saved admitted out-of-sample research under explicit cost, slippage, capacity and multiple-trial assumptions. Bootstrap/statistical diagnostics do not establish validated profitability, alpha or production suitability.",
      "workspace-economic-replay": "Replay the saved economic research report and its source/model identities. No missing or delisted security outcome is replaced with zero.",
      "workspace-funded-risk": "Evaluate the actual SIMULATED cash-account positions and outstanding reservations using saved option models, fresh exact marks and explicit risk budgets. Hypothetical positions in research runs are ignored. Missing executed-print liquidity remains UNKNOWN; declared model assumptions do not certify economic value.",
      "workspace-funded-delta-lots": "Compare one equity offset at the saved spot. Enable stress_offset to apply the saved portfolio limits across working fills. All quantities are hypothetical.",
      "workspace-funded-delta-bands": "Inspect signed share-equivalent exposure as working orders fill. The theoretical offset minimizes the worst absolute delta at the saved spot and Greeks.",
      "workspace-funded-loss-screen": "Select a saved scenario by name and 2 to 24 steps. Reprice held and working exposures along its joint spot, volatility and time shocks. Set nav_horizon_days from 1 to 20 to compare the target against 21 saved daily simulated NAVs. Omit that field to exclude history. Omit reverse_stress to exclude the grid.",
      "workspace-funded-risk-replay": "Replay a saved actual-account risk report by identity. Historical risk evidence does not reapprove a changed account, reset a kill switch or manufacture missing exposures.",
      "workspace-engine-book-comparison": "Save two book exports from the same run, session, instrument and depth. Compare exact metric movements as the journal advances. Missing sides have no numeric change. The saved calculation can be replayed.",
      "engine-book-metrics": "Inspect a version 1.0 book metric export from its original wire_json text. An optional expected_sha256 binds the bytes. This example is authored. Market origin, observation time and executable liquidity remain unknown.",
      "cost-evidence": "Inspect fees, slippage and spread costs. A clocked execution quote separates the effective spread from the later realized spread and midpoint move. Select one timestamped print source for an interval VWAP benchmark. Positive side-adjusted basis points mean a worse fill before fees. Volume covers only the submitted prints. ESTIMATED, SIMULATED and OBSERVED_HISTORICAL costs are never summed together; simulated fills are never promoted by matching prints; BROKER_RECONCILED is unavailable because no broker is connected.",
      "provenance": "Evaluate a lineage record and its ancestry for archive inspection, point-in-time research or funded allocation at a cutoff. Missing publication, revision, identity, currency or availability evidence yields UNKNOWN, never ELIGIBLE.",
      "workspace-microstructure-admit": "Admit explicitly authored SYNTHETIC quote and trade-print events with separate observation, acquisition and knowledge clocks. Quotes or displayed depth are not represented as executed liquidity.",
      "workspace-microstructure-research": "Compute causal quote/print diagnostics from admitted events: best-queue OFI, trade classification, Kyle regression and volume-bucket VPIN where supported. Capacity and impact estimates remain model assumptions, not executable liquidity.",
      "workspace-passive-queue": "Join the selected synthetic book at the start clock. Compare queue priority assumptions until the first price change or evidence gap. Replay with the saved microstructure report.",
      "workspace-route-replay": "Recompute a saved venue allocation against its pinned quotes, fee assumptions and decision time.",
      "workspace-route-second-book": "After admitting the authored quotes and prints, save a second synthetic venue quote for the same instrument.",
      "workspace-route-simulate": "Compare two admitted synthetic books at one knowledge cutoff. Allocate whole units across top levels by fee-adjusted price subject to an all-in USD limit. Replay from saved microstructure evidence.",
      "workspace-microstructure-replay": "Verify a saved microstructure report and source-event identities. Later quote corrections must not rewrite earlier trade-classification decisions.",
      "workspace-options-overlay": "Combine a saved reconciled SIMULATED equity checkpoint with hypothetical option positions from a saved options run. Held equity must match the same underlying, exact spot mark and observation clock. Explicit USD risk caps apply. Options financing remains UNKNOWN; this does not fund contracts, change OMS state, approve trading or submit an order.",
      "workspace-options-overlay-replay": "Verify and replay the saved hypothetical overlay by identity. Replayed modeled exposures do not establish funded portfolio NAV, broker positions or trading approval.",
      "workspace-pairs-research": "Use a saved admitted dataset to test chronological pair eligibility, cointegration, ADF, causal hedge states, and modeled costs. Rejected pairs remain rejected. Diagnostic significance is not economic validation or approval to trade.",
      "workspace-pairs-replay": "Reload and verify the saved pair experiment by its hash. Replay does not obtain new provider data or place orders.",
      "workspace-options-admit": "Explicitly admit an authored SYNTHETIC European BSM chain fixture with quotes, acquisition/knowledge time, spot provenance and contract identities. The fixture is not observed OPRA data and grants no vendor entitlement.",
      "workspace-options-research": "Select an admitted chain at its historical knowledge cutoff. IV, Greeks, surfaces and scenarios are European ACT/365F model estimates under the supplied rate and dividend assumptions. PCR and VTS carry explicit definitions; unavailable CSM remains unavailable.",
      "workspace-options-replay": "Verify and reload a saved options experiment. Original quote identities, modeled assumptions and simulated Greek exposures are retained after restart.",
      "workspace-research-signals": "Combine saved out-of-sample model evidence using only outcomes known at the decision time. Reports IC IR and Newey–West t on the OOS IC path; optional min_ic_ir / min_ic_tstat / max_ic_drift_psi may zero weights. Confidence is not a calibrated probability or trading approval.",
      "workspace-signals-replay": "Reload a hash-verified saved research score. Research scores do not automatically create portfolio targets or approve orders.",
            "workspace-research-screen": "Label RESEARCH_BUY / RESEARCH_HOLD / RESEARCH_SELL from a saved score. Optional ttl_seconds starts at the signal timestamp and includes the exact expiry instant. Set previous_screen_id explicitly for timing comparisons. Timing compares two saved screens. No order or trading approval.",
      "workspace-research-discover": "Build the IC-weighted ensemble from saved model runs and label research buy/hold/sell in one step. Still research-only; no order or trading approval.",
      "workspace-research-options": "Join a saved equity research screen to a saved European options run. CALL/PUT candidates follow RESEARCH_BUY/SELL only. No order or trading approval.",
      "workspace-research-options-scan": "Scan multiple saved options runs against one equity research screen and list CALL/PUT research candidates. No order or trading approval.",
      "workspace-research-options-basket": "Select non-overlapping spread ranks from the last saved discovery at one expiration. Maximize the lowest scenario P&L subject to debit and parallel vega caps. The grid includes staying flat.",
      "workspace-research-options-structures": "Discover same-expiry debit call/put verticals on equity-linked options opportunities using midpoint premiums. Expiry P&L only; no order or trading approval.",
      "workspace-research-monitor": "Chain saved signals into successive research screens and summarize entry/exit timing. Not a live feed. No order or trading approval.",
      "workspace-research-enrich": "Match Financial Intelligence entity mentions onto a saved research screen by exact lexical overlap. Mentions stay unlinked to issuers. No order or trading approval.",
      "workspace-research-fi-findings": "Annotate a research screen from a saved FI investigation, watch-check, or entity-graph. Policies: annotate, gate-hold, weight-adjust. Director binding stays NOT_BOUND. Research-only.",
      "workspace-fi-findings-replay": "Reload a persisted FI findings annotation by identity. Replay does not approve trading.",
      "workspace-monitor-replay": "Reload a persisted research monitor by identity. Replay does not approve trading.",
      "workspace-enrich-replay": "Reload a persisted FI mention enrichment by identity.",
      "workspace-options-scan-replay": "Reload a persisted options opportunity scan by identity.",
      "workspace-options-structures-replay": "Reload persisted multi-leg options structures by identity.",
      "workspace-options-link-replay": "Reload a persisted equity/options research link by identity.",
      "workspace-screen-replay": "Reload a saved research screen and recompute its labels from the pinned signal. Any difference is an integrity failure.",
      "workspace-allocate-signals": "Construct explicit constrained offline targets from a saved research score artifact. Existing exposure, cash, transaction costs and asynchronous fill limits still apply.",
      "workspace-allocate-screen": "Check each simulated position change against the lower of last and mean bar volume. trade_capacity applies the retained volume fraction and participation rate in basis points. Also supported on offline cycles and their schedules. No orders sent.",
      "workspace-research-strategy": "Allocate from a research screen, prepare offline intents, and optionally fill at reference prices in the offline OMS. Broker stays off; trading stays unapproved.",
      "workspace-research-size": "Convert screen research weights into capped lot sizes using admitted marks. Optional target_volatility and max_expected_shortfall scale notionals from the saved return panel. Optional calculator_record_id overlays risk-parity / HRP / max-div weights. No OMS prepare or broker order.",
      "workspace-size-from-rebalance": "Materialize a cost or factor rebalance proposal into a chained size book (provide rebalance_id or factor_rebalance_id). Enables later TCA and factor exposure on the gated book. Research-only.",
      "workspace-research-cycle": "Discover from saved model runs, size positions and simulate offline. Allocation enforces saved size, cost and volatility proposals before offline preparation. A fully clipped book can finish with zero orders. An optional saved financial watch checks the local corpus at the decision time.",
      "workspace-strategy-replay": "Reload a saved offline strategy simulation. No new orders are created.",
      "workspace-size-replay": "Reload saved research position sizes by identity. Replay does not approve trading.",
      "workspace-cycle-replay": "Reload a saved research opportunity cycle by identity. Replay does not approve trading.",
      "workspace-research-watch": "Explicit watch pass: monitor successive saved signals, optional FI enrich, size the latest screen, optionally scan options. Not a live subscription; broker stays off.",
      "workspace-watch-replay": "Reload a saved research watch pass by identity. Replay does not approve trading.",
      "workspace-ensemble-schedule": "Pin nominated saved model runs and their shared panel. Set min_qualified_weight_bps from 1 to 10000. Each qualifying model must pass all selected IC ratio and half-life limits. Missing evidence stops preparation. One explicit offline tick is required. The default requests no fills.",
      "workspace-model-holdout": "Freeze prior estimator weights. Compare 8–32 held-out dates against equal votes, leaving one date for target maturity. The optional one_way_cost_bps grid charges entry and exit. Each scenario must beat equal votes and staying flat. Missing or inferior evidence blocks the current research vote.",
      "workspace-model-deletion": "Remove each active model vote in turn. Keep names and remaining relative weights fixed. A tied or changed highest or lowest name withholds the entire research score.",
      "workspace-model-overlap": "Require dissimilar ranks across shared earlier dates. At least three names per date are needed. Missing evidence blocks that pairing. A limit of 8000 means a mean absolute rank correlation of 0.80.",
      "workspace-model-trials": "Enter the full trial count, including discarded candidates. This approximate two-sided Newey–West IC test requires at least 20 dates with three or more names. It does not control repeated monitoring.",
      "workspace-model-budget": "Nominate one saved forecasting or ranking run per estimator from a common dataset. A positive prior rank IC and the requested evidence gates determine eligibility. Rank dispersion measures disagreement. Trading approval stays disabled.",
      "workspace-research-exit-eval": "Evaluate research stop and profit levels at observed bar closes. Supply a matching outcome_dataset_id and now clock to evaluate later bars. Incomplete paths stay outside confirmed outcome rates.",
      "workspace-research-feedback": "Aggregate one or more saved exit evaluations into descriptive stop/take-profit rates. Research diagnostics only.",
      "workspace-research-invalidate": "Record a permanent research invalidation for a screen or size lineage. Blocks later size and simulate.",
      "workspace-research-schedule": "Persist a bounded research scan schedule (cycle or watch). Optional exit_eval/feedback, cost_rebalance, factor_rebalance/materialize_rebalance, factor_exposure (with factor_breach_action), factor_attribution, and min_ic_ir / min_ic_half_life_steps soft-stop on ticks. Cadence is advisory; ticks are explicit. Broker stays off.",
      "workspace-schedule-recovery": "Read the committed schedule position and pending result evidence. Inspection does not run a worker, release a fence or reconcile OMS effects.",
      "workspace-exit-capacity": "Stress the last two decisions using only bars after each exit trigger. Set the number of bars, participation rate and retained volume. Use delayed_economics with delay_review to recalculate turnover and holding charges on later closes. Set timing_review for a retrospective stress across both timing assumptions and at least two fee levels. Incomplete paths withhold results.",
      "workspace-compare-outcomes": "Compare the last two distinct saved outcomes. Both need raw marks, common panels, horizons, clocks and cost grids. Partial paths withhold the comparison. Set regret_review to true to compare hindsight mixes of both books and flat over the full common cost interval.",
      "workspace-compare-outcomes-replay": "Verify the saved comparison against both original decisions, their observations and schedules.",
      "workspace-schedule-outcome": "Select a completed tick and a later saved return panel. For raw marks, carry applies editable annual funding and borrow stresses from the decision through each exit. Remove carry to exclude financing. Incomplete paths remain unscored.",
      "workspace-research-schedule-tick": "Run one due tick. Saved results resume after restart. An interrupted offline cycle with unconfirmed effects requires reconciliation.",
      "workspace-research-due-schedules": "Inventory schedules due at an explicit clock for agent orchestration. Does not execute ticks.",
      "workspace-research-tick-due": "Execute one schedule-tick for each due plan under a shared agent clock. Bounded batch; broker stays off.",
      "workspace-research-estimate-cost": "Estimate pre-trade TCA on a research size using half-spread, commission, and square-root impact against trailing ADV. Optional previous_size_id measures the trade delta. ESTIMATED only; broker stays off.",
      "workspace-estimate-cost-replay": "Reload a saved research pre-trade cost estimate by identity. Replay does not approve trading.",
      "workspace-research-cost-rebalance": "Propose KEEP/TRADE/SKIP/SHRINK actions from a research size and ESTIMATED TCA. Modes: SKIP_BELOW_COST, SHRINK_TO_COST, ALPHA_COST_GATE. Research-only; broker stays off.",
      "workspace-cost-rebalance-replay": "Reload a saved cost-aware rebalance proposal by identity. Replay does not approve trading.",
      "workspace-research-factor-exposure": "Attribute PCA factor risk (Σ = BB′ + D) for a sized research book from its saved return panel. Optional max_ex_ante_vol / max_systematic_share only flag breaches. Research-only.",
      "workspace-factor-exposure-replay": "Replay a saved factor exposure attribution.",
      "workspace-research-factor-rebalance": "Propose KEEP/SHRINK actions that scale a sized book until PCA ex-ante vol ≤ max_ex_ante_vol. Advisory; sized books are not rewritten. Research-only.",
      "workspace-factor-rebalance-replay": "Replay a saved factor shrink-to-vol proposal.",
      "workspace-research-factor-attribution": "Fit PCA on the saved decision panel. Supply outcome_dataset_id from a later matching panel to attribute observed forward returns as of the evaluation clock.",
      "workspace-factor-attribution-replay": "Replay a saved factor path attribution.",
      "workspace-research-pairs": "Project saved statistical-arbitrage pair weights into a research buy/hold/sell screen.",
      "workspace-research-signals-pairs": "Center latest AVAILABLE pair proposal weights into unapproved research scores.",
      "workspace-exit-eval-replay": "Reload a saved stop/take-profit evaluation by identity.",
      "workspace-feedback-replay": "Reload saved strategy performance feedback by identity.",
      "workspace-invalidate-replay": "Reload a saved research strategy invalidation by identity.",
      "workspace-allocate-pairs": "Construct explicit constrained offline targets from an eligible saved pair proposal. Missing, rejected or inactive proposals return unavailable rather than manufacturing a trade.",
      "workspace-depth": "Persist an explicitly authored SYNTHETIC multi-level book. No depth is inferred from bars or connected to a provider. After submission, choose Admitted market depth and instrument SYN101 with its explicit replay cutoff.",
      "workspace-treasury": "Submitting this action fetches historical par yields from the fixed official Treasury public endpoint and persists original XML under CC0-1.0 with attribution. No credentials or broker connection. Select provider evidence in Markets after acquisition. Acquisition freshness does not mean current market quotes.",
      "workspace-ingest": "Offline authored SYNTHETIC IEX protocol fixture only. No Alpaca connection, credentials or provider-observed market data. IEX is not SIP.",
      "workspace-universe": "Persist authored SYNTHETIC universe membership with effective and knowledge timestamps. Caller identity claims are not provider verification.",
      "workspace-train-sequence": "Train and persist a real CPU BiLSTM on authored SYNTHETIC inputs. Model output is research only and is not an approved trading signal.",
      "workspace-predict-sequence": "Copy a saved model_id from training into this input. The all-zero placeholder returns UNAVAILABLE; it does not identify a trained model. Authored SYNTHETIC features remain research only.",
      "workspace-finbert": "Requires an operator-configured, hash-verified local model. Selected ProsusAI FinBERT weights are CC-BY-NC-SA-4.0 noncommercial research only. Missing assets return an explicit dependency error; no download or commercial approval is implied.",
      "workspace-execution-engine": "Prepare an authored SYNTHETIC offline order intent only. This does not dispatch it. To rehearse dispatch, explicitly edit operation and fields under the offline execution contract. No brokerage connection or real orders."
    };
    Object.assign(specialScopes, {
      "workspace-pipeline-bars": "Explicitly admit 160 authored SYNTHETIC minute bars for two instruments. The example is not provider-observed data. This setup action does not run a model or prepare an order.",
      "workspace-pipeline-universe": "Save the authored SYNTHETIC universe known before all fixture decisions. Use this with the pipeline bars setup, then build a persisted dataset.",
      "workspace-research-dataset": "Build a research dataset from persisted source observations and decision-time universe/revisions. No rows are generated by this action. Missing or unavailable knowledge fails explicitly; a later correction cannot rewrite an earlier feature decision.",
      "workspace-financial-wti": "Index the 52 official CFTC weekly WTI reports from 2023. Each weekly passage links to its original JSON record and acquisition receipt.",
      "workspace-financial-reference": "Explicitly ingest the pinned CC0 Treasury XML document already packaged with GIG. Original source bytes and acquisition provenance are retained. No network, SEC identity, price feed, embeddings or language model is activated.",
      "workspace-financial-search": "Bounded financial-document BM25 research with optional authored terminology expansion. Only documents known by the explicit cutoff enter corpus statistics. Results retain exact source-byte citations. Relevance is not financial confidence; semantic retrieval is UNAVAILABLE.",
      "workspace-financial-answer": "Extractive source passage only, with original XML or text citations. This is not generative financial analysis. No match returns an unavailable answer; historical publication times remain UNKNOWN.",
      "workspace-financial-latent": "Fit a bounded corpus-local LSA retrieval model on visible permitted documents, then quote a cited passage. This is statistical latent retrieval, not pretrained language understanding. Dates and pure numbers are excluded from LSA features; near-identical yield records may tie. No generative model or trading approval.",
      "workspace-financial-hybrid": "Combine BM25 lexical ranks with corpus-local LSA cosine ranks using explicit reciprocal-rank fusion. Model and corpus identities are saved for replay. Scores are relevance diagnostics, not confidence. Parsed financial mentions retain citations; issuer truth and event occurrence remain UNKNOWN.",
      "workspace-financial-facts": "Extract bounded Decimal-valued financial mentions, units, tenors and entity/event cues from cited passages. Mention parsing does not verify an issuer claim or establish an event. Original bytes and knowledge time remain authoritative; no formula or document instruction executes.",
      "workspace-financial-entity-protocol": "Explicitly admit a GIG-authored SYNTHETIC entity syntax protocol. Source symbols are text examples, with issuer identity, exchange membership and historical eligibility UNKNOWN. This adds no market observations and cannot approve a trade.",
      "workspace-financial-ocr": "Select an authored 8-bit grayscale PNG with plain raster chunks. The local English OCR engine reads one text block. Verify financial numbers against the original image and pixel boxes.",
      "workspace-financial-pdf": "Select a PDF you authored, enter its source ID and title, then submit to attest authorship. This reader supports up to 12 text pages with plain or supported Flate-compressed content streams. It indexes the text layer and cites the original page streams.",
      "workspace-financial-html": "Explicitly admit one GIG-authored SYNTHETIC HTML document. Scripts, styles and markup never execute; each visible block becomes a passage cited to its original byte range, and table rows keep their cells. Nothing is fetched from a network and no issuer filing is acquired.",
      "workspace-financial-peer-admit": "Admit a second GIG-authored SYNTHETIC company so that two sets of statements can be compared.",
      "workspace-financial-peers": "Rank two to twelve companies on margins, growth, cash flow and leverage for one fiscal period. Rank 1 is the highest value, not the best. Amounts are compared only when every document states the same unit. Company names are your labels.",
      "workspace-financial-brief": "Put one company's cited history on a page: values that disagree between documents, guidance against reported results, event mentions, arithmetic warning flags and open questions. The questions are handed to the investigation workflow. Add symbol to list supply links.",
      "workspace-financial-statements": "Read line items by period from the cited table rows of one admitted document, with exact Decimal values, stated scale, margins, like-for-like growth, free cash flow and accounting-identity checks. Values are parsed mentions, not verified issuer facts, audited figures or XBRL.",
      "workspace-financial-quarter-admit": "Save synthetic monetary declarations. Extract the XBRL instance, then check its implied quarter.",
      "workspace-financial-ttm-admit": "Save authored annual and interim declarations, then extract the standalone XBRL instance.",
      "workspace-financial-xbrl-margin": "Choose two distinct additive flows in one monetary unit from the same saved XML. Compare the annual ratio with the trailing year. The denominator must stay positive across both rounding intervals.",
      "workspace-financial-xbrl-ttm": "Use one additive monetary flow, a completed year and aligned 3, 6 or 9 month periods from the same XML. Exclude ratios, balances and per-share figures.",
      "workspace-financial-xbrl-quarter": "Choose cumulative contexts that start together and end three months apart. Use an additive currency flow. Margins, balances and per-share values are unsuitable.",
      "workspace-financial-bridge-admit": "Save synthetic XML with a three-cent discrepancy. Extract standalone XBRL declarations, then reconcile balance movements.",
      "workspace-financial-xbrl-bridge": "Check opening plus signed movements less closing in one saved instance. Select a duration and monetary unit. Choose +1 to add and -1 to subtract.",
      "workspace-financial-xbrl-period": "Compare consecutive completed reporting periods of equal calendar-month length. Select one context from each extraction and a knowledge cutoff. The last two extractions fill the record IDs. Exact differences and ratios retain the original XML citations.",
      "workspace-financial-xbrl-compare": "Select two saved XBRL instance records. Compare unique numeric declarations with matching entity, scheme, period, concept and unit. The most recent two extractions fill the input. Each side keeps its original source citation.",
      "workspace-financial-xbrl-admit": "Explicitly admit one original GIG-authored SYNTHETIC standalone XBRL instance. No issuer filing, website, schema or taxonomy is fetched. The reporting period does not establish historical information availability.",
      "workspace-financial-xbrl": "Extract bounded standalone XBRL numeric declarations, contexts, resolved simple unit QNames and exact source-element byte ranges. Nil is unavailable; conflicting duplicates are preserved. No schema validation, inline XBRL, dimensions, compound units, issuer truth or trading authority.",
      "workspace-financial-digest": "Quote the most relevant cited passages from every document known by the cutoff and compare statement values across documents. The digest is extractive; no language model writes or interprets text, and disagreement between documents is reported, never resolved.",
      "workspace-financial-watch": "Save a search as a watch baseline. Nothing runs in the background: the watch changes only when you explicitly check it, and no provider connection, schedule or notification is created.",
      "workspace-financial-watch-check": "Rerun a saved watch at an explicit later cutoff and list new or dropped cited passages and new or superseded documents against its baseline. The result is a local record only; no alert is sent and no trade is approved.",
      "workspace-financial-investigate": "Run up to eight explicit questions against documents known by the cutoff and file one immutable report of extractive cited findings, unanswered questions and statement checks. This is a single explicit request, not an autonomous agent; document text is never executed as an instruction.",
      "workspace-financial-call": "Explicitly admit one GIG-authored SYNTHETIC earnings-call transcript as exact text lines. It is an authored fixture, not an issuer's call; nothing is fetched from a network.",
      "workspace-financial-transcript": "Read speaker turns, prepared remarks, question-and-answer exchanges and forward-looking sentences from one admitted document, each cited to its source bytes. Roles come only from speaker labels and cues are fixed word lists; nothing is interpreted, scored for sentiment or verified.",
      "workspace-financial-call-revision": "Admit a second GIG-authored SYNTHETIC revision after the example call. Only the full-year guidance wording changes.",
      "workspace-financial-guidance-history": "Use the latest admitted call revision. Trace management range midpoints across every distinct local revision. Unsupported or ambiguous wording interrupts the series.",
      "workspace-financial-guidance": "Compare explicit full-year growth and margin ranges from two saved revisions of the same authored transcript. Each management label is local to its line. Publication time is unknown.",
      "workspace-financial-compare": "Compare two admitted documents passage by passage: added, removed, reworded and number-only changes with citations, plus statement values that differ. Differences are between texts, not verified restatements; a moved passage shows as removed and added.",
      "workspace-financial-mention-diff": "Compare parsed percent, money, event and entity mentions in the first 20 passages of two admitted documents. A difference is a mention present on one side, not a verified restatement. v1 is the default parser; v2 is only used when nlp_profile is v2. Symbols stay source text.",
      "workspace-financial-supply-document": "Save the authored synthetic example or your own original text. Each line should contain one complete supplier or customer declaration.",
      "workspace-financial-dependency-stress": "Remove one to four named mentions from a saved path study. The first reachable mention is preselected. Review alternatives within the same hop bound.",
      "workspace-financial-dependency-changes": "Compare the last two saved path studies of the same sources, focal mention, direction and depth. Replayed reports do not change the selection.",
      "workspace-financial-paths": "Trace up to four steps from an exchange-qualified mention. Use UPSTREAM for suppliers or DOWNSTREAM for customers. Only unopposed assertions in the selected documents contribute paths.",
      "workspace-financial-supply-claims": "Compare explicit statements from up to 16 authored text or HTML documents available at the selected time. Exchange-qualified symbols are source mentions only.",
      "workspace-financial-entity-graph": "Build an undirected lexical co-mention graph across admitted documents. Edges are same-passage co-occurrence only; not issuer resolution, competitor truth, or trading signals.",
      "workspace-financial-source-review": "Review up to eight saved questions and 24 citations against pinned queries and original source bytes. Saves a deterministic review; unanswered questions stay inconclusive. Not authenticity, financial truth, economic validation or trading authority.",
      "workspace-financial-record-replay": "Recompute a saved statement, digest, watch, watch check, investigation, transcript, comparison or mention difference from its pinned documents and saved queries. Any difference is reported as an integrity failure; nothing new is fitted or fetched.",
      "workspace-financial-verify": "Read-only research citation check. First select a successful saved query and passage. Replays the pinned query and checks original source bytes; it writes no new state and performs no fit. Hash integrity does not establish financial truth, source authenticity, rights, freshness, signatures or trading approval.",
      "workspace-financial-entities": "Use the explicit version-2 financial mention profile on cited source text. Complete qualified symbols and share classes remain unverified mentions; unsupported whole candidates are never partially linked. Saved snapshots pin their profile; published version-1 results retain their original rules.",
      "workspace-financial-replay": "Replay a saved financial search by hash against its original pinned corpus and cutoff. New document revisions cannot change old results. No monitoring or autonomous provider connection is running.",
      "workspace-research-rf": "Bounded Random Forest research on admitted saved data. Actual CPU training, 16 trees / depth 4, 256 training rows and 16 total fits. Tree disagreement is not calibrated confidence. No allocation or trading approval.",
      "workspace-research-xt": "Bounded ExtraTrees research on admitted saved data. One family with the Random Forest variant; 16 trees / depth 4 and one CPU thread. Tree disagreement is not calibrated confidence. No allocation or trading approval.",
      "workspace-research-gam": "Bounded CPU additive spline research with fixed cubic bases and ridge regularization. Knots and scaling use training data only. Linear boundary extrapolation; new variation in constant training features is unsupported. At most 256 training rows, 16 raw features, 96 basis columns and 16 fits. Uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.",
      "workspace-research-glm": "Bounded CPU binomial logit research on saved data: 20–256 training rows, at least 3 per class, 16 fits, 512 iterations, one CPU thread. Estimates uncalibrated directional probabilities, not expected returns. Zero/nonpositive returns are class 0. Parameter uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.",
      "workspace-research-bayes": "Bounded CPU empirical-Bayes ridge research on admitted saved data: 20–256 training rows, 16 features, 16 fits, at most 512 iterations, one CPU thread. Conditional Gaussian intervals are NOT OOS calibrated; learned plug-in precisions omit hyperparameter uncertainty. ARD is unavailable. Allocation, promotion and trading remain unapproved.",
      "workspace-research-knn": "Bounded CPU nearest-neighbor research on admitted saved data. Fitting retains 20–256 labelled rows and training-only scaling; five neighbors use deterministic distance/time-order ties. At most 16 fits, one CPU thread. Predictive uncertainty is UNAVAILABLE. Allocation, promotion and trading remain unapproved.",
      "workspace-research-svr": "Fit bounded CPU RBF support-vector regression to admitted saved data for research. Train-only feature and target scaling, purged labels, at most 128 training rows and 16 fits. Predictive uncertainty is UNAVAILABLE, not calibrated confidence. Research only; allocation and trading remain rejected.",
      "workspace-research-gpr": "Fixed-RBF Gaussian process research on a saved admitted dataset. CPU only; at most 128 training rows and 16 total fits. Train-only scaling and purged labels; posterior spread is assumption-dependent, not calibrated confidence. No allocation or trading approval.",
      "workspace-research-model": "Train real CPU research on a saved admitted dataset with purged chronological folds. Available choices include ridge, LightGBM ranking, BiLSTM, HMM, GARCH and Kalman. Source classification and uncertainty remain explicit; research results are not approved signals.",
      "workspace-research-predict": "Reload a saved model/run and admitted dataset by hash. IDs come from this session's last successful research actions, or can be edited explicitly. Zero placeholders are unavailable, not trained models.",
      "workspace-research-allocate": "Construct modeled offline targets from saved research scores, admitted marks and explicit limits. The optional fill_risk policy caps annualized volatility across independent partial fills at frozen marks. Worst-case asynchronous fills must fit the policy. This does not prepare, dispatch or fill an order.",
      "workspace-research-prepare": "Prepare durable intents for the selected allocation in the offline OMS. Preparation does not acknowledge or fill them. No broker connection, paper order or live order is available.",
      "workspace-portfolio-accounting": "Reconcile actual stored SIMULATED fills, exact cash and positions against explicitly supplied marks. Missing/stale values remain explicit. Risk estimates and simulated NAV are not broker-observed account values.",
      "workspace-offline-dispatch": "A prepared allocation pins its own submissions. Omitting allocation_id dispatches all ready offline intents, including queued cancellations. Local SYNTHETIC counterparty only. Acknowledgement creates no fill.",
      "workspace-offline-fill": "Record one explicitly requested SIMULATED partial fill. Check the selected client ID, price, quantity and fee before submission. No broker activity occurs.",
      "workspace-schedule-twap": "Persist an exact offline TWAP plan under an explicit simulation clock. Scheduling never dispatches or fills a child order.",
      "workspace-advance-clock": "Advance the durable offline clock with explicitly fresh reference marks. Due children become idempotent intents; this does not dispatch or fill them. Backward time and stale marks are rejected."
    });
    Object.assign(specialScopes, {
      "workspace-funded-factor-risk": "Apply explicit sector and factor-exposure budgets to actual simulated positions. The example uses AUTHORED assumed sector/beta metadata, not observed issuer facts or calibrated factor loadings. Missing or stale metadata cannot become zero exposure. A drawdown budget requires separately adequate NAV history.",
      "workspace-lifecycle-configure": "Configure supported trade-date versus settlement-date cash policy only on a flat account before orders. Legacy immediate settlement is explicit; no borrowed cash is introduced.",
      "workspace-lifecycle-split": "Admit an authored SYNTHETIC split revision with separate source knowledge and effective clocks. Admission does not apply a position adjustment or fabricate an observed corporate action.",
      "workspace-lifecycle-dividend": "Admit an authored SYNTHETIC dividend revision. Record-date entitlement and pay-date cash remain explicit; later purchases cannot acquire an earlier entitlement.",
      "workspace-lifecycle-accrue": "Recognize the selected known dividend entitlement under its ex/record-date evidence. A receivable contributes to modeled NAV and income, but never to spendable cash. Ambiguous entitlement remains unknown.",
      "workspace-lifecycle-dividend-revise": "Admit an authored correction to the same dividend with a later source-knowledge clock. The example is revision 2 after the original revision 1; recognize its compensating receivable and income effect without a new cash credit.",
      "workspace-lifecycle-dividend-cancel": "Admit an explicit CANCELLED dividend revision at a later knowledge clock with zero rate. The example is revision 3 after revision 2. Cancellation must reverse the supported obligation exactly; it cannot erase earlier saved evidence or finance unsupported cash debits.",
      "workspace-lifecycle-apply": "Apply only the selected hash-verified lifecycle revision under the declared clock. Raw OMS fills remain preserved; unsupported fractional or working-order states reject.",
      "workspace-lifecycle-state": "Inspect the persisted lifecycle and supported cash-settlement state. Unsettled proceeds and unresolved obligations are not spendable cash.",
      "workspace-lifecycle-replay": "Reload an immutable lifecycle/account snapshot. Historical replay does not reapprove today's portfolio or rewrite source revisions.",
      "workspace-statement-admit": "Admit an independently authored offline statement fixture. The literal example assumes initial cash 1000, ten shares at 10 and fee 0.2. It is not generated from engine output or claimed to be a broker statement.",
      "workspace-statement-reconcile": "Compare the selected immutable statement with a funded snapshot. MATCH means fixture agreement only; DISCREPANCY and UNKNOWN never establish external reconciliation.",
      "workspace-statement-replay": "Verify and replay saved independent-statement discrepancies. A completed comparison is not evidence that unresolved cash, positions or lifecycle obligations agree.",
      "workspace-observed-fetch": "This explicit action fetches permitted official ECB daily reference-rate data. Observation precision is a DATE, not a fabricated intraday quote; volume, executable liquidity and historical publication availability remain UNKNOWN. Rates are not funded-account instruments.",
      "workspace-observed-admit": "Admit an authored SYNTHETIC CSV protocol fixture. These values are not ECB observations, OHLC bars or actual traded volume. Public observed-data acquisition is a separate explicit action.",
      "workspace-observed-research": "Run a local model on selected reference-rate evidence. Chronological reconstruction is performed after acquisition; it does not prove inputs were knowable at historical trading decisions or establish alpha.",
      "workspace-observed-evaluate": "Evaluate the saved model in its own units: return estimates against return baselines, LightGBM ranks with ranking metrics, and GARCH variance forecasts with variance scoring/calibration. Training-only references and missing folds remain explicit. Retrospective uncertainty does not establish profitable alpha or calibrated trading confidence.",
      "workspace-observed-evaluation-replay": "Verify the saved baseline comparison against its original report, model bytes and evaluation settings. Later experiments cannot alter this evidence.",
      "workspace-equity-fetch": "Explicitly fetch the permitted CC BY 4.0 UCI weekly equity archive. This is historical source evidence with source-label identities, not verified exchange quotes or a point-in-time security universe. Future labels and dividend predictors are quarantined.",
      "workspace-equity-admit": "Admit an authored SYNTHETIC weekly archive protocol fixture. The prices and volume are fixture observations; no source authenticity, permanent instrument identity, currency or historical vintage is inferred.",
      "workspace-equity-replay": "Verify and reload the saved weekly evidence with original acquisition and source hashes. Archive availability does not establish current quotes, corporate-action correctness or funded eligibility.",
      "workspace-observed-replay": "Reload the saved reference-rate model report with source identities and original daily units. Unknown original publication clocks remain unknown."
    });
    for (const [key, , scope] of boundedFamilies) specialScopes[boundedKind(key)] = scope;
    for (const [key, , scope] of quantAnalytics) specialScopes[key] = scope;
    specialScopes["workspace-calculator-save"] = "Save one registry calculation under the hash of its kind and inputs. Replay recomputes it. No order, allocation or trading approval.";
    specialScopes["workspace-calculator-replay"] = "Recompute a saved calculation from its pinned inputs. Any difference is an integrity failure. Nothing new is fitted or fetched.";
    specialScopes["workspace-calculator-dataset"] = "Copy one instrument series, or an aligned return panel for Ledoit-Wolf or minimum-CVaR, from a saved dataset. Missing values are not filled. Replay uses the pinned numbers. No order or trading approval.";
    specialScopes["workspace-calculator-panel-beta"] = "Target sensitivity to the equal-weight return of the selected instruments. The saved covariance and at least 20 aligned observations must be available by the decision cutoff.";
    specialScopes["workspace-calculator-factor-neutral"] = "Research weights from saved covariance, with caller factor assumptions bound by exact instrument identity. Factor knowledge time and model identity remain UNKNOWN. No allocation execution, trading approval or economic validation.";
    specialScopes["workspace-calculator-covariance"] = "Allocate hierarchical risk parity or maximum diversification from a pinned Ledoit-Wolf covariance record. Dataset panel is not reread. No order or trading approval.";
    specialScopes["workspace-calculator-size"] = "Bind research sizes into historical VaR, liquidity VaR, Almgren-Chriss, participation schedules, or shortfall simulation. VaR uses signed weights on the aligned return panel; execution binders use the largest absolute name with panel ADV/volume and volatility. No order or trading approval.";
    specialScopes["workspace-calculator-screen"] = "Bind a research screen and pinned Ledoit-Wolf covariance into Black-Litterman, risk parity, or hierarchical risk parity. Optional regime_short_bars/regime_long_bars tilt RP budgets and scale BL views from descriptive trailing vol; research-only, no trading approval.";
    specialScopes["workspace-calculator-local-vol"] = "Dupire research from all admitted European CALL IVs in a saved run. Requires an exact rectangular grid with at least 3 expiries and 5 log-forward coordinates. No interpolation, rounding or extrapolation. Local volatility is modeled, never an observed print; no trading approval.";
    specialScopes["workspace-calculator-options"] = "Fit raw SVI or fixed-beta SABR on one admitted CALL expiry from a saved options research run; higher-order Greeks bind one admitted contract. Research-only, no OPRA or trading approval.";
    specialScopes["workspace-calculator-size-record"] = "Bind research sizes and a pinned Ledoit-Wolf covariance into conditional stress. Caller supplies shocked assets and shocks; research-only.";
    specialScopes["workspace-calculator-market-neutral"] = "Turn a research screen and its pinned covariance into dollar-neutral long and short weights. alpha_scale converts uncalibrated research weights into expected returns for one covariance period. No name crosses its screen stance, so a screen with only buys or only sells has no neutral portfolio. Size the saved record by its calculator_record_id; research-only, no trading approval.";
    specialScopes["workspace-calculator-multi-period"] = "Plan several periods of weights from a research screen while its alpha decays and each trade pays a linear cost. Supply one cost per covariance instrument. The first period's weights can be sized by calculator_record_id; research-only, no trading approval.";
    specialScopes["workspace-calculator-surface"] = "Fit one arbitrage-free surface to every admitted European call in a saved options run. Expiries with fewer than three volatilities are left out and counted. Research-only.";
    specialScopes["workspace-calculator-volatility"] = "Forecast realized volatility from one instrument's saved returns and compare it with the implied volatilities you enter. Needs at least 250 returns. Research-only.";
    specialScopes["workspace-calculator-factors"] = "Search price and volume factors on the earlier dates of the stored bar archive and test the winners on later dates. Uses the universe members known at the start. Needs at least 5 names with 120 shared dates, and at most 10,000 name-dates. Research-only.";
    specialScopes["workspace-calculator-events"] = "Measure returns around your events in the stored bar archive. Each event is placed on the first bar at or after its time; events that cannot be placed are counted. Needs at least five usable events. Research-only.";
    specialScopes["workspace-calculator-event-drift"] = "Test whether prices keep moving in the direction of each surprise. The holding period is chosen on earlier events and scored on later ones after costs. Needs at least twenty event dates. Research-only.";
    specialScopes["workspace-calculator-dispersion"] = "Compare the correlation implied by your index and member volatility quotes with a forecast from stored bars. Give weights and volatilities in the same order as instruments. Research-only.";
    specialScopes["workspace-calculator-basket"] = "Fit a mean-reverting basket of 2 to 8 stored names on earlier dates and trade it unchanged on later dates. Research-only.";
    specialScopes["workspace-calculator-tuning"] = "Choose model settings inside each training window of a saved dataset, then score them on the dates that follow. Outcomes still open at the dataset cutoff are left out. Research-only.";
    specialScopes["workspace-calculator-contribution"] = "Divide a ridge model's later-date fit among the saved dataset's features. Shows association, not cause. Research-only.";
    specialScopes["workspace-calculator-retraining"] = "Compare refit intervals and history lengths on the saved dataset's later dates. No model is refitted or promoted by this study. Research-only.";
    specialScopes["workspace-calculator-drift"] = "Compare the latest dates of each saved feature with every earlier stretch of the same length. Needs at least 11 stretches of history. Research-only.";
    specialScopes["workspace-calculator-model-weights"] = "Reweight the models in a saved signal from their out-of-sample rank correlation on each date all of them scored. Weights at each step use earlier dates only. This is a diagnostic record; it changes no signal, model or allocation.";
    specialScopes["workspace-calculator-robust"] = "Allocate long-only across the screen's research buys at the worst mean consistent with the covariance record's number of observations. Needs at least two buys; research-only, no trading approval.";
    specialScopes["workspace-calculator-reverse-stress"] = "Find the most plausible joint move that makes the saved research sizes lose target_loss, as a fraction of portfolio notional. Uses the pinned covariance; research-only.";
    specialScopes["workspace-calculator-hedge"] = "Find hedge units that minimize the variance of saved research sizes. Each hedge_exposures row gives one unit's exposure to every covariance instrument, as a fraction of portfolio notional; research-only, no order.";
    if (workspaceActions[kind] === "alpha-team") specialScopes[kind] = alphaTeam[kind.slice(21)][1];
    $("workbench-scope").textContent = specialScopes[kind] || (workspaceActions[kind] ? "This explicit action writes caller-supplied evidence or simulated research state to this local service. Submitted source claims are not vendor-verified. No broker orders can be sent." : "This calculation returns model research estimates. It does not admit market observations or approve trading.");
  }
  async function runAnalysis() {
    showScan(null);
    const output = $("analytics-output");
    $("analysis-summary").classList.add("hidden");
    const sourceText = $("analytics-input").value;
    let inputs;
    try { inputs = JSON.parse(sourceText); if (!isObject(inputs)) throw new Error(); }
    catch { output.textContent = "Input must be a valid JSON object. No request was sent."; return; }
    const button = $("run-analysis");
    button.disabled = true;
    output.textContent = "Computing with the local backend…";
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 30000);
    try {
      const kind = $("analytics-kind").value;
      const action = workspaceActions[kind];
      const endpoint = action ? `/api/v1/workspace/${action}` : `/api/v1/analytics/${encodeURIComponent(kind)}`;
      const response = await fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: sourceText, signal: controller.signal, cache: "no-store" });
      const result = await response.json();
      if (!validContract(result) || (!response.ok && !["ERROR", "UNAVAILABLE"].includes(result.state))) throw new Error("Unsupported response contract.");
      renderAnalysisSummary(result, kind, inputs);
      if (response.ok && result.state === "AVAILABLE" && isObject(result.data)) {
        const identity = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
        if (action === "funded-lifecycle" && identity(result.data.action_hash)) workflowReferences.lifecycle_action_hash = result.data.action_hash;
        if (action === "funded-lifecycle" && identity(result.data.snapshot_id)) workflowReferences.funded_snapshot_id = result.data.snapshot_id;
        if (action === "statement-admit" && identity(result.data.statement_hash)) workflowReferences.statement_hash = result.data.statement_hash;
        if (action === "statement-reconcile" && identity(result.data.report_id)) workflowReferences.statement_report_id = result.data.report_id;
        if (action === "observed-reference" && identity(result.data.snapshot_id) && ["fetch", "admit"].includes(inputs.operation)) workflowReferences.observed_snapshot_id = result.data.snapshot_id;
        if (action === "equity-reference" && identity(result.data.snapshot_id)) workflowReferences.equity_snapshot_id = result.data.snapshot_id;
        if (action === "observed-reference" && identity(result.data.evaluation_id)) workflowReferences.observed_evaluation_id = result.data.evaluation_id;
        if (action === "observed-reference" && identity(result.data.report_id)) workflowReferences.observed_report_id = result.data.report_id;

        if ((action === "research-dataset" || action === "research-model") && identity(result.data.dataset_id)
            && workflowReferences.dataset_id !== result.data.dataset_id) nominatedRuns.clear();
        if (action === "research-model" && identity(result.data.run_id) && result.data.usable_for_portfolio === true) {
          nominatedRuns.set(result.data.model, result.data.run_id);
        }
        if (action === "research-dataset" && identity(result.data.dataset_id)) { workflowReferences.dataset_id = result.data.dataset_id; workflowReferences.dataset_request = isObject(result.data.request) ? result.data.request : null; workflowReferences.dataset_instruments = Array.isArray(result.data.panel_rows) ? [...new Set(result.data.panel_rows.map(row => row.instrument_id))].sort().slice(0, 64) : null; workflowReferences.run_id = null; workflowReferences.pair_run_id = null; workflowReferences.signal_id = null; workflowReferences.screen_id = null; workflowReferences.allocation_id = null; workflowReferences.prepared_client_ids = []; }
        if (action === "research-model" && identity(result.data.run_id)) { if (identity(result.data.dataset_id) && result.data.dataset_id !== workflowReferences.dataset_id) { workflowReferences.dataset_id = result.data.dataset_id; workflowReferences.dataset_instruments = null; } workflowReferences.run_id = result.data.run_id; workflowReferences.allocation_id = null; workflowReferences.prepared_client_ids = []; }
        if (action === "pairs-research" && identity(result.data.run_id)) workflowReferences.pair_run_id = result.data.run_id;
        if (action === "options-admit" && identity(result.data.snapshot_id)) workflowReferences.options_snapshot_id = result.data.snapshot_id;
        if (action === "options-research" && identity(result.data.run_id)) { workflowReferences.options_run_id = result.data.run_id; workflowReferences.overlay_id = null; }
        if (action === "research-signals" && identity(result.data.signal_id)) workflowReferences.signal_id = result.data.signal_id;
        if ((action === "research-screen" || action === "screen-replay") && identity(result.data.screen_id)) workflowReferences.screen_id = result.data.screen_id;
        if (action === "research-strategy" && identity(result.data.strategy_id)) workflowReferences.strategy_id = result.data.strategy_id;
        if (action === "research-strategy" && identity(result.data.size_id)) workflowReferences.size_id = result.data.size_id;
        if (action === "research-strategy" && identity(result.data.cost_id)) workflowReferences.cost_id = result.data.cost_id;
        if (action === "research-strategy" && identity(result.data.rebalance_id)) workflowReferences.rebalance_id = result.data.rebalance_id;
        if (action === "research-strategy" && identity(result.data.exposure_id)) workflowReferences.exposure_id = result.data.exposure_id;
        if (action === "research-strategy" && identity(result.data.factor_rebalance_id)) workflowReferences.factor_rebalance_id = result.data.factor_rebalance_id;
        if (action === "research-strategy" && identity(result.data.attribution_id)) workflowReferences.attribution_id = result.data.attribution_id;
        if (action === "research-strategy" && identity(result.data.cycle_id)) workflowReferences.cycle_id = result.data.cycle_id;
        if (action === "research-strategy" && identity(result.data.watch_id)) workflowReferences.watch_id = result.data.watch_id;
        if (action === "research-strategy" && identity(result.data.exit_eval_id)) workflowReferences.exit_eval_id = result.data.exit_eval_id;
        if (action === "research-strategy" && identity(result.data.feedback_id)) workflowReferences.feedback_id = result.data.feedback_id;
        if (action === "research-strategy" && identity(result.data.invalidation_id)) workflowReferences.invalidation_id = result.data.invalidation_id;
        if (action === "research-strategy" && identity(result.data.schedule_id)) workflowReferences.schedule_id = result.data.schedule_id;
        if (action === "research-strategy" && identity(result.data.outcome_id) && workflowReferences.outcome_id !== result.data.outcome_id) {
          workflowReferences.prior_outcome_id = workflowReferences.outcome_id;
          workflowReferences.outcome_id = result.data.outcome_id;
        }
        if (action === "research-strategy" && identity(result.data.comparison_id)) workflowReferences.matched_id = result.data.comparison_id;
        if (action === "research-strategy" && identity(result.data.tick_id)) workflowReferences.tick_id = result.data.tick_id;
        if (action === "research-strategy" && identity(result.data.screen_id)) workflowReferences.screen_id = result.data.screen_id;
        if (action === "portfolio-accounting" && identity(result.data.checkpoint_id)) { workflowReferences.checkpoint_id = result.data.checkpoint_id; workflowReferences.overlay_id = null; }
        if (action === "options-overlay" && identity(result.data.overlay_id)) workflowReferences.overlay_id = result.data.overlay_id;
        if (action === "funded-account" && identity(result.data.snapshot_id)) {
          if (workflowReferences.funded_snapshot_at && result.data.as_of !== workflowReferences.funded_snapshot_at) {
            const utcKey = value => value.replace(/(?:\.(\d+))?(?:Z|\+00:00)$/, (_, digits = "") => "." + digits.padEnd(9, "0") + "Z");
            workflowReferences.funded_period_open_id = utcKey(result.data.as_of) > utcKey(workflowReferences.funded_snapshot_at)
              ? workflowReferences.funded_snapshot_id : null;
          }
          workflowReferences.funded_snapshot_id = result.data.snapshot_id;
          workflowReferences.funded_snapshot_at = result.data.as_of;
        }
        if (action === "economic-research" && identity(result.data.report_id)) workflowReferences.economic_report_id = result.data.report_id;
        if (action === "research-screen") {
          for (const key of ["structures_id", "scan_id", "link_id", "monitor_id", "enrichment_id"]) {
            if (identity(result.data[key])) workflowReferences[key] = result.data[key];
          }
          if (identity(result.data.structures_id)) workflowReferences.basis_structures_id = result.data.basis_structures_id || result.data.structures_id;
        }
        if (action === "microstructure-admit" && identity(result.data.snapshot_id)) workflowReferences.microstructure_snapshot_id = result.data.snapshot_id;
        if (action === "microstructure-research" && identity(result.data.report_id)) {
          const key = result.data.schema_version === "synthetic-displayed-routing-v1" ? "route_report_id" : "microstructure_report_id";
          workflowReferences[key] = result.data.report_id;
        }
        if (action === "funded-risk" && identity(result.data.report_id)) {
          workflowReferences.funded_risk_id = result.data.report_id;
          workflowReferences.funded_scenario = result.data.scenarios?.[0]?.name;
        }
        if (action === "financial-intelligence" && identity(result.data.snapshot_id)) {
          if (workflowReferences.financial_snapshot_id !== result.data.snapshot_id) { workflowReferences.financial_passage_id = null; workflowReferences.financial_verification_id = null; }
          workflowReferences.financial_snapshot_id = result.data.snapshot_id;
          if (Array.isArray(result.data.rows)) workflowReferences.financial_passage_id = identity(result.data.rows[0]?.passage_id) ? result.data.rows[0].passage_id : null;
        }
        if (action === "financial-intelligence" && identity(result.data.passage_id)) workflowReferences.financial_passage_id = result.data.passage_id;
        if (action === "financial-intelligence" && identity(result.data.verification_id)) workflowReferences.financial_verification_id = result.data.verification_id;
        if (action === "financial-intelligence" && identity(result.data.document_id) && isObject(result.data.metadata) && result.data.document_id !== workflowReferences.financial_document_id) {
          workflowReferences.financial_base_document_id = workflowReferences.financial_document_id;
          workflowReferences.financial_document_id = result.data.document_id;
        }
        if (action === "alpha-team" && identity(result.data.study_id)) workflowReferences.alpha_study_id = result.data.study_id;
        if (action === "calculator-journal" && identity(result.data.record_id)) workflowReferences.calculator_record_id = result.data.record_id;
        if (action === "calculator-journal" && result.data.kind === "ledoit-wolf" && identity(result.data.record_id)) workflowReferences.calculator_covariance_id = result.data.record_id;
        if (action === "financial-intelligence" && identity(result.data.record_id)) {
          workflowReferences.financial_record_id = result.data.record_id;
          if (result.data.operation === "company-brief" && result.data.suggested_questions.length) {
            workflowReferences.financial_questions = result.data.suggested_questions;
            workflowReferences.financial_questions_title = result.data.company + " follow-up";
          }
          if (result.data.operation === "dependency-paths" && !result.data.replay_state && result.data.record_id !== workflowReferences.latest_path_id) {
            workflowReferences.earlier_path_id = workflowReferences.latest_path_id;
            workflowReferences.latest_path_id = result.data.record_id;
            workflowReferences.path_candidates = result.data.witnesses.map(item => item.mention);
          }
          if (result.data.operation === "xbrl-instance" && !result.data.replay_state && result.data.record_id !== workflowReferences.xbrl_latest_record_id) {
            const durations = Object.entries(result.data.contexts).filter(([, c]) => c.declaration.period.kind === "DURATION");
            workflowReferences.xbrl_base_duration = workflowReferences.xbrl_latest_duration;
            workflowReferences.xbrl_latest_duration = durations.length === 1 ? durations[0][0] : null;
            workflowReferences.xbrl_base_record_id = workflowReferences.xbrl_latest_record_id;
            workflowReferences.xbrl_latest_record_id = result.data.record_id;
          }
          if (result.data.operation === "investigation") workflowReferences.financial_investigation_id = result.data.record_id;
          if (result.data.operation === "watch" && workflowReferences.financial_watch_id !== result.data.record_id) {
            workflowReferences.financial_watch_id = result.data.record_id;
            workflowReferences.watch_check_ids = [];
          }
          if (result.data.operation === "watch-check" && result.data.watch_id === workflowReferences.financial_watch_id) {
            workflowReferences.watch_check_ids = [...new Set([...(workflowReferences.watch_check_ids || []), result.data.record_id])].slice(-16);
          }
        }
        rememberExperiment(action, result);
        if (action === "research-allocate" && identity(result.data.allocation_id)) { workflowReferences.allocation_id = result.data.allocation_id; workflowReferences.prepared_client_ids = []; }
        if (action === "research-prepare" && Array.isArray(result.data.prepared_client_ids)) {
          workflowReferences.prepared_client_ids = result.data.prepared_client_ids.filter(value => typeof value === "string" && value.length <= 128);
          if (identity(result.data.allocation_id)) workflowReferences.prepared_allocation_id = result.data.allocation_id;
        }
        if (action === "depth" && typeof result.data.instrument_id === "string") $("depth-instrument").value = result.data.instrument_id;
        $("workflow-identities").textContent = ["alpha_study_id", "calculator_record_id", "calculator_covariance_id", "financial_investigation_id", "financial_snapshot_id", "financial_passage_id", "financial_verification_id", "financial_document_id", "financial_base_document_id", "financial_record_id", "financial_watch_id", "equity_snapshot_id", "dataset_id", "run_id", "pair_run_id", "options_snapshot_id", "options_run_id", "signal_id", "screen_id", "link_id", "scan_id", "basis_structures_id", "structures_id", "strategy_id", "schedule_id", "allocation_id", "checkpoint_id", "overlay_id", "funded_snapshot_id", "funded_risk_id", "economic_report_id", "microstructure_snapshot_id", "route_report_id", "microstructure_report_id", "lifecycle_action_hash", "statement_hash", "statement_report_id", "observed_snapshot_id", "observed_report_id", "observed_evaluation_id"].map(key => `${human(key)}: ${workflowReferences[key] || "No successful result selected"}`).join("\n");
      }
      output.textContent = `${response.ok ? "" : `HTTP ${response.status}\n`}${result.state}${action ? " · Local workspace action; no broker orders" : " · Research calculation"}\n${JSON.stringify(result, null, 2)}`;
      if (action && response.ok && result.state === "AVAILABLE" && state.mode === "local") await loadSection();
    } catch { $("analysis-summary").classList.add("hidden"); output.textContent = "Analysis response could not be loaded. Check the local service, supported input contract, and retry."; }
    finally { clearTimeout(timer); button.disabled = false; }
  }
  let scanBitmap = null, scanLines = [], scanGeneration = 0;
  function drawScanLine() {
    const line = scanLines[Number($("scan-line").value)];
    if (!scanBitmap || !line) return;
    const canvas = $("scan-raster-host").querySelector("canvas");
    const ctx = canvas.getContext("2d");
    ctx.drawImage(scanBitmap, 0, 0);
    ctx.strokeStyle = "#005cac";
    ctx.lineWidth = 3;
    ctx.strokeRect(line.left, line.top, line.right-line.left, line.bottom-line.top);
    $("scan-caption").textContent = line.text + " · OCR engine score " + line.min_engine_word_score +
      " (lowest word). Compare the transcription with the original pixels.";
  }
  async function showScan(data) {
    const generation = ++scanGeneration, figure = $("scan-inspector");
    figure.classList.add("hidden");
    if (scanBitmap) scanBitmap.close();
    scanBitmap = null;
    scanLines = [];
    $("scan-raster-host").replaceChildren();
    if (data?.citation_range !== "COMPLETE_ORIGINAL_PNG") return;
    try {
      const bytes = Uint8Array.from(atob(data.source_excerpt), c => c.charCodeAt(0));
      const bitmap = await createImageBitmap(new Blob([bytes], {type: "image/png"}));
      if (generation !== scanGeneration || bitmap.width !== data.width_px || bitmap.height !== data.height_px) {
        bitmap.close();
        return;
      }
      scanBitmap = bitmap;
      scanLines = data.ocr_lines;
      const canvas = document.createElement("canvas"), selector = $("scan-line");
      canvas.id = "scan-raster";
      canvas.setAttribute("role", "img");
      canvas.setAttribute("aria-label", "Original authored scan with selected OCR line outlined");
      $("scan-raster-host").replaceChildren(canvas);
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      selector.replaceChildren(...scanLines.map((line, i) => {
        const option = document.createElement("option");
        option.value = String(i); option.textContent = line.text;
        return option;
      }));
      selector.value = "0";
      drawScanLine();
      figure.classList.remove("hidden");
    } catch {
      // The verified byte citation and textual pixel bounds remain available.
      figure.classList.add("hidden");
    }
  }
  $("scan-line").addEventListener("change", drawScanLine);
  function renderAnalysisSummary(result, kind = null, inputs = null) {
    const data = result.data;
    $("analysis-figures").replaceChildren();
    const stop = result.provenance?.evidence_state;
    if (result.state === "UNAVAILABLE" && ["TURNOVER_CONSTRAINT_CONFLICT", "REBALANCE_SOURCE_CONFLICT"].includes(stop)) {
      $("analysis-summary-title").textContent = "Target book blocked";
      $("analysis-summary-values").replaceChildren();
      $("analysis-summary-note").textContent = (stop === "TURNOVER_CONSTRAINT_CONFLICT"
        ? "Required reductions or lot constraints conflict with the turnover budget. Compare the prior book with current caps."
        : "The proposal cannot be reconciled to the screened lots. Review skipped reductions, marks and the original limits.")
        + " No new size was saved.";
      $("analysis-summary").classList.remove("hidden");
      return;
    }
    if (!["AVAILABLE", "STALE"].includes(result.state) || !isObject(data)) return;
    const entries = [];
    if (data.size_id && data.request?.max_name_notional && data.metrics?.gross_notional != null && Array.isArray(data.rows)) {
      entries.push(["Research targets", data.rows.length + " · " + data.input_classification],
        ["Gross target (USD)", data.metrics.gross_notional], ["Per-name limit (USD)", data.request.max_name_notional],
        ["One-way target turnover / NAV", data.metrics.size_turnover_nav ?? "No prior book"]);
      if (data.request.turnover_policy === "MANDATORY_REDUCTIONS_FIRST_V1") {
        entries.push(["Turnover ceiling / NAV", data.request.max_size_turnover],
          ["Required reductions first", data.metrics.size_turnover_cap_applied ? "Additions limited" : "Within budget"]);
      }
      if (data.request.source_guard === "SUBSET_OF_SCREENED_LOTS_V1") entries.push(["Screened lots", "Source limits verified"]);
      for (const row of data.rows.slice(0, 8)) entries.push([row.instrument_id, row.side + " · " + row.quantity + " units at " + row.reference_price]);
      if (data.rows.length > 8) entries.push(["Further names in raw results", data.rows.length - 8]);
    }
    if (Array.isArray(data.rows) && data.rows.some(row => row?.volume_window?.bars_sha256)) {
      entries.push(["Turnover evidence", "Raw close × volume per saved bar. Execution capacity unknown."]);
      for (const row of data.rows.filter(row => row?.volume_window).slice(0, 8)) {
        const window = row.volume_window;
        entries.push([row.instrument_id + " · " + window.bars + " bars", window.zero_volume_bars + " with zero volume · mean USD " + row.adv_dollar],
          ["Last decision · evidence", window.last_decision + " · " + window.bars_sha256.slice(0, 12)]);
      }
    }
    if (data.materialization) entries.push(["Rebalanced targets", data.materialization.state === "AVAILABLE"
      ? "Saved within source limits" : "Source retained · " + data.materialization.evidence_state]);
    showScan(data);
    if (data.passive_queue) {
      const queue = data.passive_queue;
      entries.push(["Synthetic queue", queue.side + " " + queue.quantity + " · " + data.instrument_id],
        ["Evidence", queue.state + " · " + queue.stop.replaceAll("_", " ")],
        ["Resting price", queue.price == null ? "Unknown" : queue.price + " USD"],
        ["Same-side print units", queue.matched_print_units ?? "Unknown"]);
      for (const leg of queue.scenarios) entries.push([leg.priority_assumption.replaceAll("_", " ") + " · " + leg.initial_ahead + " ahead",
        leg.modeled_units + " modeled · " + leg.residual_units + " residual"]);
    }
    if (data.schema_version === "synthetic-displayed-routing-v1") {
      entries.push(["Synthetic route", data.route_state + " · " + data.request.side + " " + data.request.quantity + " " + data.instrument_id],
        ["All-in limit", data.request.limit_usd + " USD per unit"],
        ["Modeled cash change", data.metrics.modeled_cash_change_usd + " USD"],
        ["Included fees", data.metrics.modeled_fees_usd + " USD"],
        ["Unallocated units", String(data.metrics.unallocated_units)], ["Decision time", data.as_of]);
      for (const book of data.venues) {
        entries.push([book.source, book.status + " · " + book.proposed_units + " of " + book.displayed_units +
          " displayed · " + book.all_in_usd + " USD including fees · " + (book.age_ns / 1000000) + " ms old"]);
      }
    }
    if (data.stress?.version === "displayed-single-outage-v1") {
      const stress = data.stress;
      entries.push(["Displayed depth stress", stress.retained_depth_bps / 100 + "% retained · cap of " + stress.venue_cap_units + " units per venue"],
        ["Worst single exclusion", stress.worst_proposed_units == null ? "No eligible venue" : stress.worst_proposed_units + " proposed units"]);
      for (const row of [stress.all_venues, ...stress.outages]) {
        entries.push([row.unavailable_source ? "Without " + row.unavailable_source : "All eligible venues",
          row.proposed_units + " proposed · " + row.residual_units + " residual · " +
          (row.matched_disadvantage_usd == null ? "No matched units" : row.matched_disadvantage_usd + " USD disadvantage on matched units")]);
      }
      entries.push(["Unmatched cost", "Unknown · " + stress.scope]);
    }
    if (Array.isArray(data.fills) && data.version === "executed-cost-evidence-v4") {
      for (const fill of data.fills.filter(f => f.spread_attribution).slice(0, 12)) {
        const spread = fill.spread_attribution;
        entries.push([fill.fill_id, fill.evidence_class + " · " + spread.quote_source]);
        if (spread.state === "AVAILABLE") {
          entries.push(["Effective spread per unit", scalarTag(spread.effective_spread_per_unit) + " USD"],
            ["Realized spread per unit", spread.realized_state === "AVAILABLE" ? scalarTag(spread.realized_spread_per_unit) + " USD" : spread.realized_state],
            ["Signed midpoint move per unit", spread.realized_state === "AVAILABLE" ? scalarTag(spread.signed_midpoint_move_per_unit) + " USD" : "Unknown"]);
        } else entries.push(["Spread attribution", spread.reason.replaceAll("_", " ")]);
      }
    }
    const quality = data.vote_quality ?? data.preparation_stop?.vote_quality;
    if (isObject(quality)) {
      const pct = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 4 });
      entries.push(["Joint vote quality", quality.state],
        ["Qualifying weight", quality.qualified_share == null ? "Unknown" : pct.format(quality.qualified_share)],
        ["Required support", pct.format(quality.min_qualified_weight_bps / 10000)]);
      for (const vote of quality.active) {
        const outcome = vote.unknown.length ? "Unknown" : vote.failed.length ? "Below threshold" : "Pass";
        entries.push([vote.model + " · " + pct.format(vote.weight), outcome + " · " +
          Object.keys(quality.limits).map(k => (k === "min_ic_ir" ? "IC ratio" : "Half-life") + " " +
            (vote.observed[k] == null ? "unknown" : vote.observed[k].toFixed(4)) + " vs " + quality.limits[k]).join(" · ")]);
      }
    }
    if (isObject(data.notional_fractions_usd)) {
      const exact = data.notional_fractions_usd;
      const usd = new Intl.NumberFormat("en-US", { maximumFractionDigits: 6 });
      const amount = v => scalarTag(v) ?? (Number.isFinite(v) ? usd.format(v) : "Unknown");
      for (const [key, label] of [["max_gross_notional", "Gross"], ["max_name_notional", "Largest underlying"],
                                 ["max_abs_delta_notional", "Absolute delta"]]) {
        entries.push([label + " · USD", amount(data.metrics[key]) + " / " + amount(data.request.limits[key]) + " limit"]);
      }
      entries.push(["Gross comparison", exact.max_gross_notional + " USD"], ["Budget basis", data.notional_basis]);
    }
    if (isObject(data.historical_var_es)) {
      const tail = data.historical_var_es;
      if (tail.state === "AVAILABLE") {
        const percent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 4 });
        entries.push(["Historical 99% VaR", percent.format(tail.var)], ["Historical expected shortfall", percent.format(tail.es)],
          ["Daily simulated NAV returns", tail.observations]);
        if (tail.worst_return_periods?.length) {
          entries.push(["Tail evidence", "Both estimates use the worst observed daily return in this 20-return window."],
            ["Worst daily periods (UTC)", tail.worst_return_periods.map(p => p.from_as_of.slice(0, 10) + " → " + p.to_as_of.slice(0, 10)).join(", ")]);
        }
      } else {
        entries.push(["Historical VaR / ES", "Unavailable"], ["Daily NAV evidence", tail.reason.replaceAll("_", " ")]);
      }
    }
    if (data.scope === "FIXED_GREEKS_INDEPENDENT_WORKING_ORDER_FILLS") {
      const shares = new Intl.NumberFormat(undefined, { maximumSignificantDigits: 6 });
      entries.push(["Underlyings", data.rows.length], ["Source risk state", data.source_risk_state]);
      const lots = data.lot_comparison;
      if (lots) {
        entries.push(["Whole-lot comparison", lots.request.underlying_id + " · " + lots.state]);
        if (lots.state === "AVAILABLE") entries.push(
          ["Modeled share change", shares.format(lots.signed_shares)],
          ["Worst absolute delta", shares.format(lots.before_worst_abs_delta_shares) + " → " + shares.format(lots.after_worst_abs_delta_shares) + " shares"],
          ["Cash required", lots.cash_required_usd + " USD · fees " + lots.modeled_fees_usd],
          ["Remaining above cash floor", lots.cash_remaining_above_floor_usd + " USD"],
          ["Unreserved settled shares", lots.unreserved_settled_shares]);
        else entries.push(["Reason", lots.reason.replaceAll("_", " ")]);
        const stress = data.offset_stress;
        if (stress?.state === "AVAILABLE") {
          const usd = new Intl.NumberFormat(undefined, {style: "currency", currency: "USD", maximumFractionDigits: 4});
          entries.push(["After saved risk limits", shares.format(stress.signed_shares) + " hypothetical shares"],
            ["Reserved cash including fees", stress.cash_required_usd + " USD"],
            ["Worst loss across working fills", usd.format(stress.before_max_loss_usd) + " → " + usd.format(stress.bounded_max_loss_usd)],
            ["Next rejected lot", stress.next_rejected_shares == null ? "None within comparison" :
              stress.next_rejected_shares + " shares · " + stress.next_violations.join(", ")]);
          for (const s of stress.scenarios) entries.push([s.name + " · modeled P&L",
            "Before " + usd.format(s.before_usd) + " · Full offset " + usd.format(s.full_offset_usd) +
            " · Worst fill " + usd.format(s.worst_async_usd)]);
        } else if (stress) entries.push(["Stress unavailable", stress.reason.replaceAll("_", " ")]);
      }
      for (const row of data.rows) {
        entries.push([row.underlying_id, `Held ${shares.format(row.held_delta_shares)} · Working range ${shares.format(row.min_delta_shares)} to ${shares.format(row.max_delta_shares)} shares`],
          [`${row.underlying_id} theoretical offset`, `${shares.format(row.theoretical_offset_shares)} shares · Worst residual ${shares.format(row.worst_residual_after_offset_shares)}`]);
      }
    }
    if (["SAVED_DISCRETE_SCENARIOS_ONLY", "SAVED_SCENARIOS_AND_MODELED_REPRICING_GRID"].includes(data.scope)) {
      const dollars = new Intl.NumberFormat(undefined, { style: "currency", currency: "USD" });
      entries.push(["Loss target", dollars.format(data.loss_target_usd)], ["Saved scenarios", data.evaluated_scenarios],
        ["Held positions reaching target", data.current_matches], ["Including working orders", data.working_matches],
        ["Source risk state", data.source_risk_state],
        ["Target reached · held / working", data.current_matches + " / " + data.working_matches + " scenarios"]);
      for (const row of data.scenarios) {
        entries.push([row.name, `Held loss ${dollars.format(row.current_loss_usd)} (${row.current_reaches_target ? "hit" : "below"}) · With working orders ${dollars.format(row.worst_working_loss_usd)} (${row.worst_working_reaches_target ? "hit" : "below"})`]);
      }
      if (isObject(data.nav_history)) {
        const h = data.nav_history;
        entries.push(["Simulated NAV · " + h.horizon_days + " days", h.state === "AVAILABLE"
          ? h.target_hits + " of " + h.window_count + " windows reached the target"
          : "Unavailable · " + h.reason.replaceAll("_", " ")]);
        if (h.state === "AVAILABLE") {
          entries.push(["Worst endpoint loss", dollars.format(h.worst_loss_usd)],
            ["Historical scope", (h.overlap_possible ? "Windows overlap. " : "") + h.interpretation]);
          for (const row of h.worst_periods) {
            entries.push([row.from_as_of.slice(0, 10) + " → " + row.to_as_of.slice(0, 10),
              row.recovery_state === "RECOVERED" ? "Recovered after " + row.days_after_end_to_recovery + " days"
                : "Recovery unobserved by cutoff"]);
          }
        }
      }
      if (data.attribution) {
        const breakdown = data.attribution;
        const signed = row => [row.held_pnl, row.adverse_working_pnl, row.limit_cost, row.fee_reserve, row.bound_pnl].map(n => dollars.format(n)).join(" / ");
        entries.push(["Loss attribution", breakdown.scenario],
          ["USD components", "Held P&L / adverse change / limit cost / fee reserve / bound P&L"],
          ["Book total", signed(breakdown.totals)]);
        for (const group of breakdown.underlyings) entries.push(["Underlying · " + group.underlying_id, signed(group)]);
        for (const leg of breakdown.instruments) entries.push([leg.instrument_id + " · " + leg.working_orders + " working", signed(leg)]);
        entries.push(["Modeled exposure", breakdown.scope]);
      }
      if (data.reverse_stress) {
        const path = data.reverse_stress;
        const fraction = value => value == null ? "No sampled hit" : (value * 100).toFixed(1) + "% of shock";
        entries.push(["Reverse stress", path.scenario + " · " + path.points.length + " repricings"],
          ["First held loss at target", fraction(path.first_held_fraction)],
          ["First working loss at target", fraction(path.first_working_fraction)]);
        entries.push(["Shock · held / working loss", path.points.map(p =>
          (p.fraction * 100).toFixed(1) + "% · " + dollars.format(p.current_loss_usd) + " / " + dollars.format(p.working_loss_usd)).join("\n")]);
      }
    }
    if (data.screen_id && data.request?.ttl_seconds && Array.isArray(data.opportunity_ranking)) {
      entries.push(["Signal lifetime", data.request.ttl_seconds + " seconds from signal time"],
        ["Signal time", data.signal_as_of], ["Checked at", data.request.now ?? data.as_of],
        ["New allocations", data.usable_for_portfolio ? "Recheck at preparation" : "Blocked"]);
      for (const row of data.opportunity_ranking) {
        entries.push([row.instrument_id + " · " + row.expiration_state.replaceAll("_", " "),
          row.expiration_state === "NOT_APPLICABLE" ? "Hold" : "Through " + row.expires_at]);
      }
    }
    if (data.ensemble_sha256 && data.request?.run_ids) {
      entries.push(["Scheduled ensemble", data.request.run_ids.length + " pinned runs"],
        ["Admitted panel", data.dataset_id], ["Decision clock", data.as_of],
        ["Model binding", data.ensemble_sha256], ["Offline fill request", data.request.fill ? "Requested on explicit tick" : "Disabled"],
        ["Tick limit", data.max_ticks]);
      if (data.min_qualified_weight_bps) {
        entries.push(["Required joint vote", data.min_qualified_weight_bps / 100 + "% of active weight"],
          ["Minimum IC ratio", data.min_ic_ir ?? "Off"], ["Minimum IC half-life", data.min_ic_half_life_steps ?? "Off"]);
      }
      data.request.run_ids.forEach((id, index) => entries.push(["Saved run " + (index + 1), id]));
      entries.push(["Eligibility", "Rechecked at dispatch. A saved plan grants no trading approval."]);
    }
    if (data.selection?.policy === "PERSISTENT_ROUND_ROBIN_V1") {
      const round = data.selection;
      entries.push(["Schedule rotation", round.preview ? "Read-only preview" : round.advanced ? "Selection committed" : "No due plans"],
        ["Skipped inspection errors", round.inspection_errors], ["Agent clock", data.as_of],
        ["Previous selection", round.after?.slice(0, 12) ?? "First batch"]);
      for (const row of data.ticks ?? data.rows) entries.push([row.action + " · " + row.schedule_id.slice(0, 12),
        round.preview ? "Due " + row.next_due + " · " + row.ticks_completed + "/" + row.max_ticks : row.state + " · " + (row.evidence_state ?? row.tick_id?.slice(0, 12) ?? "No tick receipt")]);
      entries.push(["Execution boundary", "Selection does not confirm a tick. Unacknowledged cycles remain fenced."]);
    }
    if (data.recovery_status && data.schedule_id) {
      entries.push(["Schedule state", data.schedule_state.replaceAll("_", " ")], ["Recovery state", data.recovery_status.replaceAll("_", " ")], ["Committed ticks", data.committed_ticks],
        ["Tick budget", data.tick_budget], ["Latest committed tick", data.last_committed_tick_id || "None"],
        ["Pending attempt clock", data.attempt_clock || "None"], ["Worker liveness", data.writer_liveness],
        ["Verified result", data.result_id || "None"],
        ["OMS reconciliation", "Unconfirmed · inspection cannot release the execution fence"]);
      const gap = data.last_cycle_commitments;
      if (isObject(gap)) {
        entries.push(["Last cycle · local OMS snapshot", gap.state], ["Simulated allocation", gap.allocation_id]);
        if (gap.state === "AVAILABLE") {
          const money = value => value + " USD";
          entries.push(["Order value at fixed marks", money(gap.ordered_usd)],
            ["Simulated fills", money(gap.filled_usd)], ["Queued or working", money(gap.pending_usd)],
            ["Transport unresolved", money(gap.ambiguous_usd)], ["Closed unfilled", money(gap.closed_unfilled_usd)],
            ["Cash change", money(gap.cash_change_usd)], ["Simulated cash after fills", money(gap.cash_after_usd)],
            ["Local kill switch", gap.kill_switch ? "Engaged" : "Disengaged"],
            ["Scope", "Current ledger · original marks · zero fees · last cycle only"]);
          const bounds = gap.remaining_exposure;
          if (isObject(bounds)) {
            const usd = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 4});
            const pct = new Intl.NumberFormat("en-US", {style: "percent", maximumFractionDigits: 3});
            entries.push(["Remaining fill risk", bounds.within_limits ? "Inside saved limits" : "Saved limit exceeded"],
              ["Buys still reserved", usd.format(bounds.remaining_buys_usd)],
              ["Late-fill allowance", usd.format(bounds.late_fill_allowance_usd)],
              ["Cash floor · full modeled cost", usd.format(bounds.cash_floor_usd) + " vs " +
                usd.format(bounds.min_cash_usd) + " minimum · " + usd.format(bounds.full_cost_reserve_usd) + " costs"],
              ["Scenario assumptions", "Independent fills at original marks. No pending sale proceeds. Includes possible late fills on sent cancellations."]);
            const stress = bounds.sector_stress;
            if (isObject(stress)) {
              entries.push(["Reverse stress · 5% NAV loss", stress.costs_alone ? "Full modeled costs alone reach the loss threshold" :
                "After independent fills and full modeled costs. Uniform moves within each sector, up or down by at most 100%. Scenario only."]);
              for (const item of stress.cases) {
                const moves = item.witness.map(w => w.sector + " " + w.shock +
                  (w.fill_remaining.length ? " · fill " + w.fill_remaining.join(", ") : " · no further fills"));
                entries.push(["Up to " + item.max_sectors + (item.max_sectors === 1 ? " sector" : " sectors"),
                  (item.move == null ? "Unreachable within bounds" : pct.format(item.move) + " move") +
                  " · maximum loss " + pct.format(item.max_loss_nav) + (moves.length ? " · " + moves.join(" / ") : "")]);
              }
            }
            for (const band of bounds.rows) {
              const range = band.min_nav == null ? "peak " + pct.format(band.peak_abs_nav) :
                pct.format(band.min_nav) + " to " + pct.format(band.max_nav);
              const label = ["FACTOR", "SECTOR"].includes(band.metric) ? band.metric + " · " + band.label : band.label;
              entries.push([label + " · NAV", pct.format(band.current_nav) + " now · " + range +
                " · limit " + pct.format(band.cap_nav) + (band.within_limit ? " · Within" : " · Breach")]);
            }
          }
          for (const leg of gap.rows) entries.push([leg.instrument_id + " · " + leg.side,
            leg.filled + " of " + leg.quantity + " filled · " + leg.state + " / " + leg.submit_state +
            " · " + money(leg.gap_usd) + " unfilled"]);
        } else entries.push(["Ledger evidence", gap.reason.replaceAll("_", " ")]);
      }
      if (data.preparation_stop) {
        const halt = data.preparation_stop;
        entries.push(["Stopped before preparation", halt.reason.replaceAll("_", " ")],
          ["Decision", halt.as_of], ["New intents", halt.prepared_orders], ["Proposed size", halt.size_id],
          ["Exposure evidence", halt.exposure_id || "None"], ["Invalidation", halt.invalidation_id || "None"],
          ["Next step", "Review the saved evidence. This schedule cannot dispatch again."]);
      }
      if (data.action === "watch") {
        entries.push(["Local watch scope", "Pinned signals only · explicit process required · no execution cycles"]);
        if (data.last_watch) entries.push(["Last committed watch", data.last_watch.watch_id],
          ["Signal consumed", data.last_watch.signal_id], ["Last evaluation", data.last_watch.as_of]);
      }
      if (data.local_candidate) {
        const candidate = data.local_candidate;
        entries.push(["Local cycle only", candidate.cycle_id], ["Strategy evidence", candidate.strategy_id],
          ["Recorded simulated fills", candidate.recorded_fills]);
        candidate.prepared_client_ids.forEach((id, index) => entries.push(["Prepared client ID " + (index + 1), id]));
      }
    }
    const bookChange = data.result && data.result.comparison_version === "engine-book-prefix-v1" ? data.result : null;
    if (bookChange) {
      entries.push(["Engine run", bookChange.later_source.run_id], ["Journal prefixes",
        bookChange.earlier_source.journal_prefix + " → " + bookChange.later_source.journal_prefix],
        ["Market origin", bookChange.market_data_origin]);
      for (const row of bookChange.rows) entries.push([row.metric.replaceAll("_", " "),
        row.delta ? row.delta.numerator + "/" + row.delta.denominator : row.change_state.replaceAll("_", " ").toLowerCase()]);
    }
    if (data.wire_schema === "gig.metric_result" && Array.isArray(data.rows)) {
      entries.push(["Engine run", data.source.run_id], ["Session", data.source.session.session],
        ["Journal prefix", data.source.journal_prefix], ["Requested depth", data.depth], ["Market origin", data.market_data_origin]);
      for (const row of data.rows) entries.push([row.metric.replaceAll("_", " "),
        row.state === "AVAILABLE" ? row.fraction.numerator + "/" + row.fraction.denominator : "Unavailable · " + row.reason + " (" + row.engine_reason_code + ")"]);
    }
    if (data.model_budget && Array.isArray(data.diagnostics)) {
      entries.push(["Model budget", data.model_budget.state], ["Eligible estimators", data.model_budget.eligible_model_names.join(", ") || "None"],
        ["Effective model count", data.model_budget.effective_model_count ?? "Unknown"],
        ["Maximum weight per estimator", data.request.model_budget.max_model_weight_bps / 100 + "%"]);
      const removal = data.model_budget.deletion_review;
      if (removal) {
        const names = leaders => leaders ? leaders.highest + " / " + leaders.lowest : "No unique pair";
        entries.push(["Single-model removal", removal.state], ["Highest / lowest", names(removal.baseline)]);
        for (const row of removal.cases) entries.push(["Omit " + row.model,
          names(row.leaders) + " · " + (row.preserved ? "Stable" : "Changed or tied") +
          " · max score shift " + row.max_score_shift.toFixed(5)]);
        entries.push(["Sensitivity limits", removal.scope]);
      }
      const held = data.model_budget.heldout;
      if (held) {
        const number = x => x == null ? "Unknown" : Number(x).toFixed(4);
        entries.push(["Held-out vote test", held.state + " · " + held.rows.length + " of " + held.requested_dates + " dates"],
          ["Freeze weights before", held.weight_cutoff ?? "Unknown"], ["Embargo date", held.embargo_date ?? "Unknown"],
          ["Mean rank IC · frozen / equal", number(held.mean_ic) + " / " + number(held.equal_mean_ic)],
          ["Paired difference", number(held.mean_difference)], ["Newey–West t-statistic", number(held.nw_tstat)],
          ["Scope", held.scope]);
        if (held.vote_rotation) {
          const rotation = held.vote_rotation;
          const weight = value => (100 * value).toFixed(4) + "%";
          entries.push(["Model weight rotation", rotation.state + " · " +
            (rotation.rotation == null ? "Unknown" : weight(rotation.rotation)) +
            " against " + rotation.max_rotation_bps / 100 + "% limit"]);
          for (const row of rotation.changes) entries.push(["Run " + row.run_id.slice(0, 12),
            "Frozen " + weight(row.frozen) + " → proposed " + weight(row.proposed)]);
          entries.push(["Weight scope", rotation.scope]);
        }
        if (held.paired_blocks) {
          const paired = held.paired_blocks;
          entries.push(["Paired block stress", paired.state + " · require " + paired.minimum_passing_bps / 100 + "% passing"],
            ["Passing block pairs", paired.pairs == null ? "Unknown" :
              (paired.pairs - paired.failed_pairs) + " of " + paired.pairs],
            ["Lower decile net margin", paired.lower_decile_margin == null ? "Unknown" :
              number(paired.lower_decile_margin * 10000) + " bps"]);
          if (paired.worst) entries.push(["Worst paired margin", number(paired.worst.margin * 10000) + " bps vs " +
            paired.worst.comparator + " at " + paired.worst.one_way_bps + " bps per side"],
            ["Block starts", paired.worst.starts.join(" · ")], ["Interpretation", paired.scope]);
        }
        const rounds = held.round_trips;
        if (rounds) {
          if (rounds.carry) {
            const scenario = rounds.carry;
            entries.push(["Annual funding / borrow", scenario.assumptions.annual_long_funding_bps / 100 + "% / " +
              scenario.assumptions.annual_short_borrow_bps / 100 + "% · assumptions only"],
              ["Mean carry per gross", scenario.mean_charge_per_gross == null ? "Unknown" : number(10000 * scenario.mean_charge_per_gross) + " bps"],
              ["Borrow availability", "Unknown · no locate evidence"]);
          }
          entries.push(["Round-trip stress", rounds.state], ["Cost scope", rounds.scope || held.reason]);
          for (const scenario of rounds.scenarios) entries.push([scenario.one_way_bps + " bps each way",
            number(100 * scenario.frozen_net) + "% frozen · " + number(100 * scenario.equal_net) +
            "% equal · " + (scenario.beats_flat_and_equal ? "Above both" : "Abstain")]);
        }
        const capacity = held.entry_capacity;
        if (capacity) {
          const policy = capacity.policy;
          entries.push(["Matched entry capacity", capacity.state + " · " + policy.participation_bps + " bps of median turnover over " + policy.prior_bars + " prior bars"],
            ["Gross USD · requested / ceiling", policy.gross_usd + " / " + (capacity.max_matched_gross_usd ?? "Unknown")],
            ["Capacity scope", capacity.scope]);
          if (capacity.reason) entries.push(["Capacity constraint", capacity.reason.replaceAll("_", " ")]);
          if (capacity.binding_at) {
            const row = capacity.windows.find(w => w.timestamp === capacity.binding_at)[capacity.binding_book];
            entries.push(["Binding entry", row.binding_instrument + " · " + row.side + " · " + capacity.binding_book + " · " + capacity.binding_at],
              ["Prior bars SHA-256", row.prior_bars_sha256]);
          }
        }
        const stability = held.stability;
        if (stability) {
          entries.push(["Window sensitivity", stability.state + " · omit " + stability.omit_dates + " consecutive dates"],
            ["Failed windows", stability.windows.length ? stability.failed_windows + " of " + stability.windows.length : "Unknown"],
            ["Test rule", stability.scope || held.reason]);
          for (const row of stability.windows) {
            const worst = row.weakest_cost;
            entries.push(["Omit " + row.omit_from + " – " + row.omit_through,
              (row.passes ? "Pass" : "Abstain") + " · IC gain " + number(row.mean_ic_gain) +
              " · weakest margin " + number(100 * Math.min(worst.frozen_net, worst.difference)) +
              "% at " + worst.one_way_bps + " bps"]);
          }
        }
        for (const vote of held.frozen_votes ?? []) entries.push([vote.model + " · frozen", number(100 * vote.adaptive_weight) + "%"]);
        for (const date of held.rows) entries.push([date.timestamp, number(date.ic) + " / " + number(date.equal_ic) + " · " + date.names + " names"]);
      }
      const overlap = data.model_budget.overlap;
      if (overlap) {
        entries.push(["Rank overlap", overlap.state], ["Selected estimators", overlap.selected_models.join(", ") || "None"],
          ["Evidence rule", overlap.scope]);
        for (const pair of overlap.pairs) entries.push([pair.left + " × " + pair.right,
          pair.state + " · " + pair.common_dates + " dates · mean absolute rank correlation " +
          (pair.mean_absolute_rank_correlation == null ? "unknown" : pair.mean_absolute_rank_correlation.toFixed(4))]);
      }
      const trials = data.model_budget.multiple_testing;
      if (trials) {
        entries.push(["Bonferroni screen", trials.nominated + " nominated · " + trials.declared_trials + " declared trials (unverified)"],
          ["Family threshold", (100 * trials.family_alpha).toFixed(2) + "% · two-sided Newey–West IC"]);
        for (const row of data.diagnostics) entries.push([row.model + " adjusted p", row.trial_control.state + " · " +
          (row.trial_control.reason?.replaceAll("_", " ") ?? row.trial_control.adjusted_pvalue.toPrecision(4))]);
      }
      if (data.model_budget.reason) entries.push(["Budget decision", data.model_budget.reason.replaceAll("_", " ")]);
      for (const row of data.diagnostics) entries.push([row.model, "weight " + (row.adaptive_weight * 100).toFixed(1)
        + "% · " + row.observations + " scored dates"]);
      for (const row of data.rows.slice(0, 12)) entries.push([row.instrument_id, "vote dispersion " + row.weighted_rank_dispersion.toFixed(3)]);
    }
    if (data.attribution_id && data.attribution_basis === "SIZED_LOTS_ON_INITIAL_CAPITAL_V2") {
      const pct = value => Number.isFinite(value) ? (100 * value).toFixed(5) + "%" : "Unavailable";
      const m = data.metrics;
      entries.push(["Attribution basis", "Sized lots on initial capital · no daily rebalance"],
        ["Mark convention", data.mark_method === "FROZEN_RAW_ENTRY_V2" ? "Frozen raw entry" : "Chained adjusted returns"],
        ["Path coverage", m.outcome_status + " · " + m.bars_observed + "/" + m.horizon_bars + " bars"],
        ["Gross contribution", pct(m.cumulative_total)], ["Systematic", pct(m.cumulative_systematic)],
        ["Specific", pct(m.cumulative_specific)]);
      for (const [name, value] of Object.entries(m.factor_cumulative || {})) entries.push([name, pct(value)]);
      for (const bar of data.path.slice(-10)) entries.push([bar.timestamp, pct(bar.portfolio_return)
        + " · systematic " + pct(bar.systematic_return) + " · specific " + pct(bar.specific_return)]);
      entries.push(["Scope", "Research contribution before fees and borrowing costs. No execution evidence."]);
    }
    if (data.comparison?.scope === "SINGLE_MATCHED_DECISION_PER_GROSS_ENTRY") {
      const view = data.comparison;
      const pct = n => (100 * n).toFixed(4) + "%";
      entries.push(["Matched decision", view.decision_as_of], ["Panel classification", data.input_classification]);
      view.books.forEach((book, i) => entries.push([i ? "Right book" : "Left book",
        book.outcome_id.slice(0, 12) + " · " + book.covered + " of " + book.entry + " covered"],
        ["Stop / target", pct(book.barriers.stop_loss_pct) + " / " + pct(book.barriers.take_profit_pct)]));
      if (Array.isArray(view.exit_capacity)) {
        const terms = view.exit_capacity[0].policy;
        entries.push(["Post-trigger volume stress", terms.bars + " later bars · " + terms.participation_bps +
          " bps participation · " + pct(terms.volume_retained_bps / 10000) + " volume retained"]);
        view.exit_capacity.forEach((review, i) => {
          entries.push([i ? "Right exit capacity" : "Left exit capacity", review.state + " · lot " + review.lot_size]);
          if (review.delay_review) {
            const total = review.delay_review.shortfall_usd;
            entries.push(["Modeled delay shortfall", total == null ? "Unknown · incomplete coverage" : total.toFixed(6) + " USD"]);
            for (const row of review.rows.slice(0, 12)) {
              const path = row.delay;
              entries.push([row.instrument_id + " · later closes", path.state === "UNKNOWN" ? path.reason.replaceAll("_", " ") :
                path.covered_units + " covered · " + path.remaining_units + " unpriced · " +
                (path.shortfall_usd == null ? "Total unknown" : path.shortfall_usd.toFixed(6) + " USD shortfall")]);
            }
          }
          for (const row of review.rows.slice(0, 12)) entries.push([row.instrument_id + " · " + row.units + " units",
            row.supported_units == null ? "Unknown · " + row.reason :
              row.supported_units + " modeled capacity · " + row.state +
              (row.first_sufficient_bar == null ? "" : " by bar " + row.first_sufficient_bar)]);
        });
        if (view.exit_capacity[0].delay_review) entries.push(["Delay assumptions", view.exit_capacity[0].delay_review.scope]);
        entries.push(["Liquidity limitation", "Later volume cannot verify an exit price or fill."]);
      }
      if (view.state !== "AVAILABLE") entries.push(["Comparison unavailable",
        view.reason === "EXIT_CAPACITY_NOT_ESTABLISHED" ? "Exit capacity unverified or insufficient" : "Incomplete exit paths"]);
      else {
        entries.push(["Modeled net per entry dollar", "Left / right · difference · higher result including flat"]);
        for (const row of view.scenarios) entries.push([row.one_way_bps + " bps per side",
          pct(row.left_net) + " / " + pct(row.right_net) + " · " + pct(row.left_minus_right) + " · " + row.best_after_cost]);
        entries.push(["Equal return within tested range", view.break_even_difference_bps == null ?
          "No unique crossing" : view.break_even_difference_bps.toFixed(3) + " bps per side"]);
      }
      const delay = view.delayed_economics;
      if (delay?.state === "AVAILABLE") {
        entries.push(["After delayed exits", "Net per gross entry dollar · left / right · trigger → delayed leader"]);
        for (const row of delay.scenarios) entries.push([row.one_way_bps + " bps · later closes",
          pct(row.left_net) + " / " + pct(row.right_net) + " · " + row.best_at_trigger + " → " + row.best_after_delay]);
        delay.books.forEach((book, i) => entries.push([i ? "Right book · delay" : "Left book · delay",
          book.turnover_change_usd.toFixed(4) + " USD turnover change · " +
          (book.extra_carry_usd == null ? "Carry excluded" : book.extra_carry_usd.toPrecision(5) + " USD extra carry")]));
        const timing = delay.timing_review;
        if (timing?.state === "AVAILABLE") {
          const w = timing.weights;
          entries.push(["Timing sensitivity · hindsight only", "Left / right / flat · " +
            [w.LEFT, w.RIGHT, w.FLAT].map(pct).join(" / ")],
            ["Worst regret · mix / best single", pct(timing.worst_regret) + " / " + pct(timing.best_pure_worst_regret)],
            ["Timing assumptions", timing.scope]);
          for (const row of timing.scenarios.filter(x => x.binding)) {
            entries.push(["Worst case · " + row.one_way_bps + " bps",
              row.left_timing + " / " + row.right_timing + " · mix " + pct(row.mix_net) + " vs best " + pct(row.best_net)]);
          }
        }
        entries.push(["Delay model", delay.scope]);
      } else if (delay) entries.push(["After delayed exits", "Withheld · incomplete coverage"]);
      const review = view.regret_review;
      if (review?.state === "AVAILABLE") {
        const mix = review.weights;
        entries.push(["Hindsight mix · left / right / flat", [mix.LEFT, mix.RIGHT, mix.FLAT].map(pct).join(" / ")],
          ["Worst regret · mix / best single", pct(review.worst_regret) + " / " + pct(review.best_pure_worst_regret)]);
        for (const edge of review.endpoints) {
          entries.push([edge.one_way_bps + " bps · mixed / best in hindsight", pct(edge.mix_net) + " / " + pct(edge.best_net)]);
        }
        entries.push(["How to read regret", "Largest gap to the best alternative at the same linear cost. Flat earns zero. Joint capacity unknown. No allocation approval."]);
      } else if (review) entries.push(["Hindsight mix", "Withheld · " + review.reason.replaceAll("_", " ")]);
      if (view.funding_and_borrow_modeled) {
        const policy = view.carry_assumptions;
        entries.push(["Annual stress · ACT/365F", policy.annual_long_funding_bps + " bps long · " +
          policy.annual_short_borrow_bps + " bps short"], ["Holding costs · left / right",
          view.books.map(b => b.holding_cost == null ? "Unknown" : Number(b.holding_cost).toFixed(4)).join(" / ")]);
      }
      entries.push(["Evidence limits", view.funding_and_borrow_modeled ?
        "One decision. Funding and borrow modeled on covered entries. Borrow availability and fills unknown." :
        "One historical decision. No funding, borrow, actual fills or trading approval."]);
    }
    if (data.outcome_id && data.barriers && Array.isArray(data.rows)) {
      entries.push(["Decision clock", data.decision_as_of], ["Outcome cutoff", data.as_of],
        ["Completed paths", data.metrics.observed_paths], ["Incomplete paths", data.metrics.PARTIAL_PATH],
        ["Missing paths", data.metrics.NO_FORWARD_PATH], ["Horizon in bars", data.barriers.horizon_bars]);
      if (data.mark_method) entries.push(["Path valuation", data.mark_method === "FROZEN_RAW_ENTRY_V2" ?
        "Original entry mark to raw close" : "Chained adjusted returns"], ["Excursion range", "Entry and observed closes through exit · intrabar path unknown"]);
      const costs = data.cost_sensitivity;
      if (costs) {
        entries.push(["Modeled round trip", costs.state + " · completed paths only"],
          ["Entry value covered", costs.covered_entry + " of " + costs.total_entry],
          ["Break-even cost per side", costs.break_even_one_way_bps == null ? "Unavailable" : Number(costs.break_even_one_way_bps).toFixed(2) + " bps"]);
        for (const scenario of costs.scenarios) {
          const net = scenario.net_return_on_covered_entry;
          entries.push([scenario.one_way_bps + " bps per side", net == null ? "Unavailable" :
            (Number(net) * 100).toFixed(4) + "% net on covered entry value"]);
        }
        if (costs.carry) {
          const financing = costs.carry;
          const amount = n => n == null ? "Unknown" : Number(n).toFixed(4);
          entries.push(["Holding costs · ACT/365F", "Decision to exit · completed paths only"],
            ["Long funding · " + financing.assumptions.annual_long_funding_bps + " bps annual", amount(financing.long_funding)],
            ["Short borrow · " + financing.assumptions.annual_short_borrow_bps + " bps annual", amount(financing.short_borrow)],
            ["Cost assumptions", "Modeled on entry value without reinvesting proceeds. Borrow availability and actual rates unknown."]);
        } else entries.push(["Cost assumptions", "Constant rates on entry and implied exit values. Funding, borrow and actual fills are unknown."]);
      }
      for (const row of data.rows.slice(0, 16)) entries.push([row.instrument_id,
        row.outcome + " · " + row.bars_observed + " bars" + (row.path_return == null ? "" :
          " · gross path return " + (row.path_return * 100).toFixed(2) + "%") +
          (row.best_close_return == null ? "" : " · range " + (100 * row.worst_close_return).toFixed(2) +
            "% to " + (100 * row.best_close_return).toFixed(2) + "% · " + row.last_observed_at)]);
    }
    if (data.exposure_id && data.report?.annualization) {
      entries.push(["Periods per year", data.report.annualization], ["PCA volatility", data.report.ex_ante_vol],
        ["Realized volatility", data.report.realized_vol ?? "Unavailable"], ["Systematic variance share", data.report.systematic_share ?? "Unknown"],
        ["Research threshold breaches", data.breaches.length ? data.breaches.join(", ") : "None"]);
    }
    if (data.factor_rebalance_id && data.request?.shrink_scale) {
      entries.push(["Periods per year", data.request.annualization], ["Input volatility", data.metrics.input_ex_ante_vol],
        ["Proposed volatility", data.metrics.proposed_ex_ante_vol], ["Gross scale", data.request.shrink_scale],
        ["Risk scope", "Pre-rounding proposal. Uniform scaling preserves systematic variance share."]);
    }
    if (data.allocation_id && data.prior_executions_sha256) {
      entries.push(["Simulated cash before allocation (USD)", data.metrics.cash], ["Reference NAV (USD)", data.metrics.nav],
        ["Prior executions SHA-256", data.prior_executions_sha256],
        ["Dispatch conditions", "Recheck execution history and cash before new intents. Split dispatch requires fixed prices and zero fees on earlier fills."]);
    }
    const capacity = data.trade_capacity || data.risk?.trade_capacity;
    if (capacity?.method === "STRESSED_MIN_MEAN_LAST_BAR_V1") {
      entries.push(["Change capacity · " + capacity.input_classification, "Lower of last and mean over " + capacity.policy.bars + " bars"],
        ["Volume retained after stress", (capacity.policy.volume_retained_bps / 100) + "%"],
        ["Participation ceiling", (capacity.policy.participation_bps / 100) + "% of stressed volume"],
        ["Execution evidence", "Modeled whole units. Executable liquidity unknown."]);
      for (const row of capacity.rows) entries.push([row.instrument_id + " · change / ceiling",
        row.change_units + " / " + row.max_units + " units · " + row.volume_window.zero_volume_bars + " zero bars"]);
    }
    const partial = data.partial_fills || data.risk?.partial_fills;
    if (partial?.version === "fixed-mark-pca-fill-box-v1") {
      const percent = v => (v * 100).toFixed(4) + "%";
      entries.push(["Initial volatility", percent(partial.initial_vol)], ["Target volatility", percent(partial.target_vol)],
        ["Partial-fill bound", percent(partial.vol_upper_bound)], ["Annual volatility limit", percent(partial.max_annual_vol)],
        ["Method", partial.vertices_tested ? partial.vertices_tested + " fill combinations" : "Conservative factor intervals"],
        ["Worst completed legs", partial.worst_filled_instruments?.join(", ") || (partial.vertices_tested ? "Opening positions" : "Unknown")],
        ["Estimation", partial.observations + " complete returns · " + partial.periods_per_year + " periods/year"],
        ["Risk scope", partial.scope]);
    }
    if (data.operation_result?.scope === "ALLOCATION_SUBMISSIONS_ONLY") {
      const receipt = data.operation_result;
      entries.push(["Dispatch scope", "One simulated allocation"], ["Allocation", receipt.allocation_id],
        ["Prepared clients", receipt.prepared_clients], ["Sent this run", receipt.sent],
        ["Ambiguous", receipt.ambiguous], ["Event errors", receipt.event_errors]);
    }
    if (data.version === "usd-period-translation-v1") {
      const unit = " (" + data.currency + ")";
      entries.push(["Opening NAV" + unit, data.opening_translated.display], ["Closing NAV" + unit, data.closing_translated.display],
        ["Change" + unit, data.change_translated.display], ["USD P&L at closing rate" + unit, data.usd_change_at_closing_rate.display],
        ["Currency effect" + unit, data.currency_effect_on_opening.display], ["Reference vintage", data.reference_classification + " · " + data.reference_acquired_at],
        ["Reference source", data.attribution], ["Reporting limits", data.scope]);
      const bridge = data.closing_rate_bridge;
      if (bridge) {
        const moves = bridge.balance_movements;
        entries.push(["Closing-rate reconciliation", bridge.basis], ["Cash movement" + unit, moves.cash_change.display],
          ["Market value movement" + unit, moves.market_value_change.display],
          ["Receivable movement" + unit, moves.dividend_receivable_change.display]);
        for (const g of bridge.earnings_by_underlying.slice(0, 64)) {
          entries.push([g.underlying_id + " net P&L" + unit, g.net_pnl_change.display],
            [g.underlying_id + " at close", "Realized " + g.realized_gross_change.display +
              " · unrealized " + g.unrealized_change.display + " · dividends " + g.dividend_income_change.display +
              " · fees " + g.fees_incurred.display]);
        }
        if (bridge.earnings_by_underlying.length > 64) entries.push(["Coverage", "First 64 underlyings shown. All rows in JSON."]);
      }
    }
    if (data.period_id && Array.isArray(data.rows)) {
      entries.push(["Opening NAV (USD)", data.opening_nav], ["Closing NAV (USD)", data.closing_nav],
        ["Period P&L (USD)", data.nav_change], ["Cash movement", data.cash_change],
        ["Position market value movement", data.market_value_change], ["Dividend receivable movement", data.dividend_receivable_change],
        ["Dividend income", data.dividend_income_change], ["Reserved cash movement", data.reserved_cash_change]);
      for (const group of (data.underlying_contributions || []).slice(0, 64)) {
        entries.push([group.underlying_id + " net P&L (USD)", group.net_pnl_change],
          [group.underlying_id + " attribution", "Instruments " + group.instruments.join(", ") +
            " · realized " + group.realized_gross_change + " · unrealized " + group.unrealized_change +
            " · dividend income " + group.dividend_income_change + " · fees " + group.fees_incurred]);
      }
      for (const row of data.rows.slice(0, 16)) entries.push([row.instrument_id,
        "Realized " + row.realized_gross_change + " · unrealized " + row.unrealized_change + " · fees " + row.fees_incurred]);
    }
    if (data.structures_id && data.greek_units && Array.isArray(data.rows)) {
      if (data.basket) {
        const b = data.basket;
        const showUSD = text => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(Number(text));
        const vega = new Intl.NumberFormat("en-US", {maximumSignificantDigits: 6}).format(Number(b.parallel_vega_usd_per_point));
        entries.push(["Expiry allocation", b.selection + " · " + b.feasible_combinations + " of " + b.grid_size + " feasible"],
          ["Debit with entry fees", showUSD(b.debit_including_fees_usd)], ["Worst sampled P&L", showUSD(b.worst_sampled_pnl_usd)],
          ["Parallel vega", vega + " USD per point"]);
        if (b.pre_expiry) {
          const pre = b.pre_expiry;
          entries.push(["Day " + pre.days + " · modeled stress", showUSD(pre.minimum_sampled_pnl_usd) + " worst sampled P&L"],
            ["Pre-expiry loss limit", showUSD(pre.loss_limit_usd) + " · " + pre.additional_rejections + " additional exclusions"]);
          for (const leg of pre.per_unit) {
            const worst = leg.scenarios.reduce((a, v) => Number(v.pnl_usd) < Number(a.pnl_usd) ? v : a);
            entries.push([leg.underlying_id + " · spread " + leg.structure_rank + " per unit",
              showUSD(worst.pnl_usd) + " at spot " + worst.spot_bps / 100 + "% · IV " + worst.iv_bps / 100 + " pts"]);
          }
          for (const item of pre.witness) entries.push([item.underlying_id + " · selected units", showUSD(item.pnl_usd)
            + " at spot " + item.spot_bps / 100 + "% · IV " + item.iv_bps / 100 + " pts"]);
          entries.push(["Repricing scope", pre.scope]);
        }
        if (b.shocked_delta) {
          const delta = b.shocked_delta;
          entries.push(["Stressed gross dollar delta", showUSD(delta.gross_delta_usd) + " of " +
            showUSD(delta.max_gross_delta_usd) + " · " + delta.additional_rejections + " additional exclusions"]);
          for (const unit of delta.per_unit) {
            const peak = unit.scenarios.reduce((a, v) => Math.abs(Number(v.signed_delta_usd)) >
              Math.abs(Number(a.signed_delta_usd)) ? v : a);
            entries.push([unit.underlying_id + " · spread " + unit.structure_rank + " peak delta per unit",
              showUSD(peak.signed_delta_usd) + " at spot " + peak.spot_bps / 100 + "% · IV " + peak.iv_bps / 100 + " pts"]);
          }
          for (const item of delta.witness) entries.push([item.underlying_id + " · net dollar delta",
            showUSD(item.signed_delta_usd) + " at spot " + item.spot_bps / 100 + "% · IV " + item.iv_bps / 100 + " pts"]);
          entries.push(["Delta scope", delta.scope]);
        }
        if (b.offset_review) {
          const review = b.offset_review;
          entries.push(["Hypothetical offsets", "Lot " + review.lot_size + " · up to " + review.max_shares_per_name + " shares per name"],
            ["Selected basket", review.selected.length ? showUSD(review.gross_residual_usd) + " gross residual delta" : "Flat · no offset"]);
          for (const row of [...review.selected, ...review.per_unit]) {
            const name = row.structure_rank ? "spread " + row.structure_rank + " alone" : "selected units";
            entries.push([row.underlying_id + " · " + name, row.signed_shares + " hypothetical shares · peak |delta| " +
              showUSD(row.before_usd) + " → " + showUSD(row.after_usd)]);
          }
          entries.push(["Offset limits", review.scope]);
        }
        if (b.expiry_stress) {
          const stress = b.expiry_stress;
          entries.push(["All-price expiry floor", showUSD(stress.minimum_pnl_usd)],
            ["Loss budget", showUSD(stress.loss_limit_usd) + " · " + stress.additional_rejections + " additional exclusions"],
            ["Sample gap", showUSD(stress.sample_optimism_usd)], ["Payoff limits", stress.scope]);
          if (b.selection !== "ABSTAIN") for (const point of stress.witness)
            entries.push([point.underlying_id + " adverse expiry", "Spot " + showUSD(point.spot_usd) + " · P&L " + showUSD(point.pnl_usd)]);
        }
        for (const row of b.allocation) entries.push(["Spread rank " + row.structure_rank, row.units + " units · One unit costs " +
          showUSD(row.one_unit_debit_usd) + " · Worst sampled P&L per unit " + showUSD(row.one_unit_worst_sampled_pnl_usd)]);
        for (const row of b.scenarios) entries.push([row.shock_bps / 100 + "% expiry move", showUSD(row.expiry_pnl_usd)]);
        entries.push(["Scenario limits", b.scope]);
      }
      entries.push(["Research decision", data.as_of], ["Eligible verticals", data.rows.length],
        ["Excluded leg pairs", Object.entries(data.exclusions).map(([key, count]) => key.replaceAll("_", " ") + " " + count).join(" · ")]);
      for (const row of data.rows.slice(0, 6)) {
        const side = row.quote_side_scenario;
        entries.push(["#" + row.structure_rank + " · " + row.long_contract_id + " / " + row.short_contract_id,
          "Midpoint debit USD " + row.net_premium.toFixed(2) + " · buy ask / sell bid USD " + side.premium_usd.toFixed(2)
          + " · modeled delta " + row.modeled_greeks.delta.toFixed(2) + " underlying units"]);
      }
      entries.push(["Pricing assumptions", "European expiry payoff, one matched contract per leg. Displayed quotes do not establish executable size or simultaneous fills."]);
    }
    if (data.findings_id && data.evidence_as_of) entries.push(["Screen as of", data.screen_as_of], ["Financial evidence as of", data.evidence_as_of], ["Annotation available from", data.as_of]);
    if (typeof data.verification_id === "string") {
      if (data.citation_range === "COMPLETE_ORIGINAL_PNG") {
        entries.push(["OCR engine", data.extractor], ["Original raster (pixels)", data.width_px + " × " + data.height_px], ["Human transcription review", "Unverified"]);
        for (const line of data.ocr_lines) entries.push([line.text, "Pixel bounds (" + line.left + ", " + line.top + ") to (" + line.right + ", " + line.bottom + ")"]);
      }
      if (data.citation_range === "ORIGINAL_PDF_PAGE_CONTENT_STREAM") entries.push(["PDF page", data.page_number],
        ["Cited bytes", "Original page content stream"], ["Text extractor", data.extractor + " " + data.extractor_version]);
      entries.push(["Verification scope", "Immutable byte provenance only"], ["Verification ID", data.verification_id], ["Saved query", data.snapshot_id], ["Passage", data.passage_id], ["Source bytes SHA-256", data.source_bytes_sha256], ["Quoted bytes SHA-256", data.quoted_bytes_sha256], [data.citation_range === "COMPLETE_ORIGINAL_PNG" ? "Original image bytes (base64)" : data.source_excerpt_encoding === "BASE64" ? "Original stream bytes (base64)" : "Original source quote", data.source_excerpt], ["Normalized passage", data.normalized_passage], ["Text / byte relationship", data.direct_text_byte_match ? "Exact UTF-8 source text" : "Rendered text; original source bytes shown separately"], ["Original-byte range", `${data.source_start}–${data.source_end}`], ["Source license", data.source_license], ["Financial truth / issuer identity", `${data.content_truth_state} / ${data.issuer_identity_state}`], ["Signature / freshness", `${data.signature_state} / ${data.freshness_state}`], ["Persistence", "Read only · no new state written"]);
    }
    if (typeof data.record_id === "string" && typeof data.operation === "string") {
      entries.push(["Research record", data.record_id], ["Source scope", data.classification], ["Generative model", data.generative_state || "UNAVAILABLE"]);
      if (typeof data.replay_state === "string") entries.push(["Replay", data.replay_state]);
      if (data.operation === "xbrl-instance") {
        entries.push(["XBRL scope", "Standalone declarations · not verified financial facts"], ["Numeric values", data.numeric_values_state], ["Known locally at", data.known_at], ["Schema validation", data.schema_validation_state], ["Financial truth / issuer identity", `${data.content_truth_state} / ${data.issuer_identity_state}`]);
        entries.push(["Declared values", data.rows.slice(0, 24).map(row => `${row.concept.split("}").pop()}: ${row.decimal_value ?? "UNAVAILABLE"} · unit ${row.unit_id} · context ${row.context_id} · ${row.duplicate_state}`).join("\n") || "No supported numeric declarations"]);
        entries.push(["Declared reporting periods", Object.entries(data.contexts).map(([key, row]) => `${key}: ${JSON.stringify(row.declaration.period)}`).join("\n") || "No supported context"], ["Evidence limits", "Original XML element bytes; not a saved-query audit, schema validation or proof of issuer authenticity"]);
      }
      if (data.operation === "xbrl-trailing-ratio") {
        const result = data.comparison;
        const display = (value, scale = 1) => {
          const [n, d = "1"] = value.split("/");
          return (Number(n) / Number(d) * scale).toFixed(4);
        };
        entries.push(["Selected flows", data.numerator.split("}").pop() + " / " + data.denominator.split("}").pop()],
          ["Trailing year", data.start_date + " → " + data.end_date], ["Known locally", data.known_at],
          ["Evidence cutoff", data.as_of], ["Direction after rounding", result.reason ?? result.direction]);
        if (result.state === "AVAILABLE") {
          entries.push(["Annual → trailing", display(result.annual_fraction, 100) + "% → " +
            display(result.trailing_fraction, 100) + "%"],
            ["Change · basis points", display(result.change_bps)],
            ["Conservative rounding range · bp", result.change_bounds_bps.map(x => display(x)).join(" to ")]);
        }
        for (const row of data.rows) {
          const fact = row.declarations[0], cite = fact?.citation;
          entries.push([row.concept.split("}").pop() + " · " + row.role + " · " + row.period.end_date,
            row.state === "DECLARED" ? fact.decimal_value + " · bytes [" + cite.source_start + ", " +
              cite.source_end + ") · " + cite.quoted_bytes_sha256.slice(0, 12) : row.state]);
        }
        entries.push(["Verification limits", data.scope]);
      }
      if (data.operation === "xbrl-trailing-flow") {
        entries.push(["Trailing twelve months", data.start_date + " → " + data.end_date],
          [data.concept.split("}").pop() + " · " + data.unit.split("}").pop(), data.amount ?? "Unavailable"],
          ["Rounding interval", data.rounding_interval?.join(" to ") ?? "Unknown"],
          ["Known locally", data.known_at], ["Evidence cutoff", data.as_of]);
        for (const row of data.rows) {
          const fact = row.declarations[0], cite = fact?.citation;
          entries.push([(row.coefficient < 0 ? "Subtract " : "Add ") + row.role.toLowerCase() + " · " + row.period.end_date,
            row.state === "DECLARED" ? fact.decimal_value + " · bytes [" + cite.source_start + ", " + cite.source_end +
            ") · " + cite.quoted_bytes_sha256.slice(0, 12) : row.state]);
        }
        entries.push(["Verification limits", data.scope]);
      }
      if (data.operation === "xbrl-quarter-check") {
        entries.push(["Quarter check", data.comparison_state.replaceAll("_", " ")],
          [data.concept.split("}").pop() + " · " + data.unit.split("}").pop(), data.quarter.start_date + " – " + data.quarter.end_date],
          ["Implied quarter", data.implied ?? "Unavailable"], ["Rounding interval", data.implied_interval?.join(" to ") ?? "Unknown"],
          ["Implied less declared", data.residual ?? "Unavailable"], ["Known locally", data.known_at]);
        for (const row of data.rows) {
          const fact = row.declarations[0], cite = fact?.citation;
          entries.push([row.role + " · " + row.period.end_date, row.state === "DECLARED" ?
            fact.decimal_value + " · bytes [" + cite.source_start + ", " + cite.source_end + ") · " +
              cite.quoted_bytes_sha256.slice(0, 12) : row.state]);
        }
        entries.push(["Verification limits", data.scope]);
      }
      if (data.operation === "xbrl-balance-bridge") {
        entries.push(["Balance check", data.bridge_state.replaceAll("_", " ")],
          ["Residual · " + data.unit.split("}").pop(), data.residual ?? "Unavailable"],
          ["Rounding interval", data.rounding_interval?.join(" to ") ?? "Unknown"],
          ["Declared entity", data.contexts[data.duration_id].declaration.declared_entity],
          ["Known locally", data.known_at], ["Knowledge cutoff", data.as_of]);
        for (const leg of data.rows) {
          const fact = leg.declarations[0], cite = fact?.citation;
          const label = (leg.coefficient > 0 ? "+ " : "− ") + leg.concept.split("}").pop() + " · " + leg.role;
          entries.push([label, leg.state === "DECLARED" ? fact.decimal_value + " · bytes [" + cite.source_start + ", " +
            cite.source_end + ") · " + cite.quoted_bytes_sha256.slice(0, 12) : leg.state]);
        }
        entries.push(["Verification limits", data.scope]);
      }
      if (data.operation === "xbrl-period-change") {
        entries.push(["Period length", data.calendar_months + " calendar months"], ["Knowledge cutoff", data.as_of],
          ["Periods compared", data.contexts.map(c => c.declaration.period.start_date + " – " + c.declaration.period.end_date).join(" → ")],
          ["Declared entity", data.contexts[0].declaration.declared_entity], ["Comparable facts", data.comparable_count]);
        for (const row of data.rows.slice(0, 24)) entries.push([row.concept.split("}").pop(), (row.delta ?? row.delta_state)
          + " · " + row.unit + " · relative change " + (row.relative_change ? row.relative_change.numerator + "/" + row.relative_change.denominator : row.relative_change_state)]);
        if (data.ratio_change) {
          const ratio = data.ratio_change, pick = data.ratio;
          const format = (v, scale = 1) => (scale * Number(v.numerator) / Number(v.denominator)).toPrecision(6);
          entries.push(["Selected ratio", pick.numerator + " / " + pick.denominator + " · " + pick.unit],
            ["Rounding sensitivity", ratio.reason || ratio.direction], ["Ratio scope", ratio.scope]);
          if (ratio.state === "AVAILABLE") {
            const change = ratio.change_bps;
            entries.push(["Declared ratio", format(ratio.base.literal, 100) + "% → " + format(ratio.comparison.literal, 100) + "%"],
              ["Change in basis points", format(change.literal) + " · range " + format(change.low) + " to " + format(change.high)]);
            for (const key of ["numerator", "denominator"]) {
              const operand = data.rows[ratio.operand_rows[key]];
              for (const period of ["base", "comparison"]) {
                const ref = operand[period][0].citation;
                entries.push([key + " · " + period, ref.source_excerpt + " · bytes [" + ref.source_start + ", " + ref.source_end + ") · " + ref.raw_sha256]);
              }
            }
          }
        }
        entries.push(["Evidence", "Declared values from original XML. Filing time and economic significance are unknown."]);
      }
      if (data.operation === "xbrl-compare") {
        entries.push(["Comparison", data.comparison_state], ["Same-period numeric comparisons", data.comparable_count], ["Unavailable comparisons", data.unavailable_count]);
        entries.push(["Reported differences", data.rows.slice(0, 24).map(row => {
          const period = row.period.instant || `${row.period.start_date} – ${row.period.end_date}`;
          return `${row.concept.split("}").pop()} · ${row.declared_entity} · ${period} · ${row.unit}: ${row.delta ?? row.delta_state}`;
        }).join("\n") || "No supported numeric declarations"]);
        entries.push(["Source records", data.sources.map(source => `${source.record_id} · ${source.classification} · known locally ${source.known_at}`).join("\n")], ["Evidence limits", "Reported literal differences only. Issuer identity, restatement status and financial significance are unverified."]);
      }
      if (data.operation === "dependency-changes") {
        const arrow = data.direction === "UPSTREAM" ? " ← " : " → ";
        const pathText = witness => witness ? witness.path.join(arrow) + " (" + witness.shortest_path_count + " shortest)" : "No witnessed path";
        entries.push(["Path review", data.focus + " · " + data.direction + " · " + data.max_hops + " hops"],
          ["Knowledge window", data.base_as_of + " → " + data.as_of],
          ["Authored disclosures", data.metrics.revised_documents + " revised · " + data.metrics.wording_changes + " wording changes · " + data.metrics.path_changes + " path changes"],
          ["Limits", data.scope + " Commercial exposure remains unknown."]);
        for (const row of data.path_changes) entries.push([row.mention + " · " + row.change.replaceAll("_", " "),
          pathText(row.before) + " → " + pathText(row.after)]);
        for (const row of data.wording_changes) {
          entries.push([row.supplier_mention + " → " + row.customer_mention, row.before + " → " + row.after]);
          for (const [label, values] of [["Earlier", row.before_evidence], ["Later", row.after_evidence]]) {
            for (const {citation: c} of values) entries.push([label + " wording", c.text + " · " + c.source_url +
              " · bytes [" + c.source_start + ", " + c.source_end + ") · " + c.passage_id.slice(0, 12)]);
          }
        }
      }
      if (data.operation === "dependency-paths") {
        entries.push(["Trace from " + data.focus, data.direction + " · up to " + data.max_hops + " hops"],
          ["Path evidence", data.path_state.replaceAll("_", " ") + " · " + data.metrics.excluded_pairs + " excluded pairs"]);
        for (const row of data.witnesses) {
          const arrow = data.direction === "UPSTREAM" ? " ← " : " → ";
          entries.push([row.path.join(arrow), row.shortest_path_count + " shortest · cited through " + row.latest_cited_knowledge]);
        }
      }
      if (data.operation === "dependency-stress") {
        const arrow = data.direction === "UPSTREAM" ? " ← " : " → ";
        const route = row => row ? row.path.join(arrow) + " · " + row.shortest_path_count + " shortest" : "No route within bound";
        entries.push(["Hypothetical exclusion", data.removed_mentions.join(" · ")],
          ["Reachable mentions", data.metrics.reachable_before + " before / " + data.metrics.reachable_after + " after"],
          ["Indirect losses", data.metrics.indirect_losses], ["Financial impact", "Unknown · " + data.scope]);
        for (const item of data.effects) {
          entries.push([item.mention + " · " + item.effect.replaceAll("_", " "), route(item.before) + "\n" + route(item.after)]);
        }
      }
      if (["supply-claims", "dependency-paths", "dependency-stress"].includes(data.operation)) {
        entries.push(["Supply declarations", data.claim_state], ["Knowledge cutoff", data.as_of],
          ["Evidence scope", "Authored synthetic text. Issuer identities and actual supply relationships are unknown."]);
        for (const row of data.rows) {
          entries.push([row.supplier_mention + " → " + row.customer_mention, row.wording_state]);
          for (const claim of row.evidence) {
            const ref = claim.citation;
            entries.push([claim.wording, ref.text + "\n" + ref.source_url + " · bytes [" + ref.source_start + ", " + ref.source_end + ") · " + ref.passage_id.slice(0, 12)]);
          }
        }
      }
      if (data.operation === "statements") {
        entries.push(["Statement state", data.statement_state], ["Periods", data.periods.join(", ") || "None recognized"], ["Value kind", "Parsed cited mentions · not verified issuer facts"]);
        entries.push(["Cited line items", data.facts.slice(0, 24).map(fact => `${fact.item} ${fact.period}: ${fact.decimal_value} ${fact.unit} (quoted ${fact.quoted})${fact.selection_state ? " · conflicting source rows" : ""}`).join("\n") || "No recognized statement rows"]);
        if (data.derived.length) entries.push(["Derived arithmetic", data.derived.slice(0, 24).map(row => `${row.metric} ${row.period}: ${row.value ?? "UNAVAILABLE"}`).join("\n")]);
        if (data.consistency_checks.length) entries.push(["Accounting identity checks", data.consistency_checks.map(row => `${row.check} ${row.period}: ${row.state} (difference ${row.difference})`).join("\n")]);
        if (data.conflicts.length) {
          entries.push(["Conflicting repeated rows", data.conflicts.map(row => `${row.item} ${row.period}: ${row.first} ${row.first_unit || ""} vs ${row.later} ${row.later_unit || ""}`).join("\n")]);
          entries.push(["Calculation policy", data.statement_policy ? "Arithmetic using conflicting rows is withheld." : "Archived calculation used the first reported row."]);
        }
      }
      const companyFigure = (metric, value, unit) => {
        if (unit === "RATIO") return ["liabilities_to_equity", "asset_turnover"].includes(metric) ? Number(value).toFixed(2) + "x" : (Number(value) * 100).toFixed(2) + "%";
        return value.replace(/\B(?=(\d{3})+(?!\d))(?<!\.\d*)/g, ",") + (unit ? " " + human(unit.toLowerCase()) : "");
      };
      if (data.operation === "peer-comparison") {
        entries.push(["Comparison", `${data.period} · ${data.metrics.companies} companies · ${data.metrics.compared} metrics compared`], ["Rank", "1 is the highest value, not the best"]);
        for (const row of data.rows) entries.push([human(row.metric), row.values.map(value => `${value.rank ? value.rank + ". " : ""}${value.company}: ${companyFigure(row.metric, value.value, value.unit)}`).join("\n") +
          (row.state === "COMPARABLE" ? `\nMedian ${companyFigure(row.metric, row.median, row.values[0].unit)}` : `\nNot ranked · ${human(row.state.toLowerCase())}`) + (row.missing.length ? `\nMissing: ${row.missing.join(", ")}` : "")]);
        for (const company of data.companies) {
          if (company.disputed_values.length) entries.push([company.company + " · left out", company.disputed_values.map(row => `${human(row.item)} ${row.period}: ${row.mentions.map(mention => mention.decimal_value).join(" vs ")}`).join("\n")]);
          if (!company.label_found_in_documents) entries.push([company.company + " · check", "This name does not appear in the documents assigned to it"]);
        }
      }
      if (data.operation === "company-brief") {
        entries.push(["Company brief", `${data.company} · ${data.sources.length} documents · ${data.periods.join(", ") || "no periods"}`]);
        if (!data.label_found_in_documents) entries.push(["Check", "This name does not appear in the selected documents"]);
        entries.push(["Warning flags", data.flags.length || "None under the fixed rules"]);
        for (const row of data.flags) entries.push([`${human(row.flag.toLowerCase())} · ${row.period}`, row.detail]);
        if (data.guidance_outcomes.length) entries.push(["Guidance against results", data.guidance_outcomes.map(row => `${row.year} ${row.metric} ${row.low_pct}% to ${row.high_pct}%: ${row.reported_pct == null ? human(row.state.toLowerCase()) : `reported ${row.reported_pct}% · ${human(row.state.toLowerCase())}`}`).join("\n")]);
        if (data.disputed_values.length) entries.push(["Values that differ between documents", data.disputed_values.map(row => `${human(row.item)} ${row.period}: ${row.mentions.map(mention => mention.decimal_value).join(" vs ")}`).join("\n")]);
        for (const row of data.history) entries.push([human(row.metric), row.values.map(value => `${value.period}: ${companyFigure(row.metric, value.value, value.unit)}`).join("\n")]);
        if (data.supply_links.length) entries.push(["Supply links", data.supply_links.map(row => `${row.supplier_mention} → ${row.customer_mention} · ${human(row.wording_state.toLowerCase())}`).join("\n")]);
        entries.push(["Open questions", data.suggested_questions.join("\n") || "None from the fixed rules"]);
      }
      if (data.operation === "digest") {
        entries.push(["Digest", "Extractive cited passages · not generated"], ["Documents matched", `${data.documents_matched} of ${data.documents_visible}`], ["Statement disagreements", data.statement_disagreements]);
        entries.push(["Cited passages by document", data.sections.map(section => `${section.title}\n${section.rows.map(row => `  ${row.text} [${row.passage_id.slice(0, 12)}]`).join("\n")}`).join("\n") || "No matching passage"]);
        const unresolved = data.statement_comparison.filter(row => row.state === "UNKNOWN_CONFLICTING_SOURCE");
        if (unresolved.length) entries.push(["Agreement unknown", unresolved.map(row => `${row.item} ${row.period} · conflicting rows within a source`).join("\n")]);
        const differ = data.statement_comparison.filter(row => row.state === "DIFFER");
        if (differ.length) entries.push(["Values that differ across documents", differ.map(row => `${row.item} ${row.period}: ${row.reports.map(report => report.decimal_value).join(" vs ")}`).join("\n")]);
      }
      if (data.operation === "guidance-history") {
        entries.push(["Local call revisions", data.revisions.length], ["Evidence cutoff", data.as_of],
          ["Range evidence", data.range_evidence], ["Disclosure scope", data.scope]);
        for (const row of data.rows) {
          entries.push([row.full_year_label + " · " + row.metric, row.state === "COMPLETE"
            ? row.net_change_pp + " pp net · " + row.absolute_change_pp + " pp total movement · " +
              row.reversals + (row.reversals === 1 ? " reversal" : " reversals") : "Incomplete · full-period change withheld"]);
          for (const event of row.events) {
            const fact = event.declarations[0], cite = fact?.citation;
            entries.push([event.known_at, event.state === "DECLARED" ?
              fact.speaker_label + " · " + fact.low_pct + "% to " + fact.high_pct + "% · midpoint " +
              event.midpoint_pct + "%" + (event.change_pp == null ? "" : " · change " + event.change_pp + " pp") +
              " · bytes [" + cite.source_start + ", " + cite.source_end + ") · " +
              cite.excerpt_sha256.slice(0, 12) : event.state.replaceAll("_", " ")]);
          }
        }
      }
      if (data.operation === "guidance-change") {
        entries.push(["Range evidence", data.range_evidence], ["Matched year and metric", data.metrics.comparable],
          ["Source limits", data.scope], ["Publication / financial truth", data.publication_state + " / " + data.content_truth_state]);
        for (const row of data.rows.slice(0, 16)) {
          const name = row.full_year_label + " · " + row.metric;
          entries.push([name, row.state === "COMPARABLE"
            ? "Midpoint " + row.midpoint_change_pp + " pp · width " + row.width_change_pp + " pp" : row.state]);
          for (const [when, mentions] of [["Earlier", row.earlier], ["Later", row.later]]) {
            for (const mention of mentions) {
              const c = mention.citation;
              entries.push([when + " · " + mention.speaker_label + " · " + mention.role_label, mention.text +
                " · bytes [" + c.source_start + ", " + c.source_end + ") · " + c.document_id.slice(0, 12) + " · " + c.known_at]);
            }
          }
        }
      }
      if (data.operation === "transcript") {
        entries.push(["Transcript state", data.transcript_state], ["Speaker identity", "Label text only · not verified"], ["Turns", data.turn_count], ["Management share of words", data.management_word_share ?? "UNAVAILABLE"]);
        entries.push(["Speakers", data.speakers.slice(0, 24).map(row => `${row.name} · ${row.role}${row.role_text ? ` (${row.role_text})` : ""}: ${row.turns} turns, ${row.words} words`).join("\n") || "None recognized"]);
        entries.push(["Question-and-answer exchanges", data.exchanges.slice(0, 24).map(row => `${row.analyst}: ${row.answered ? `answered by ${row.responders.join(", ")}` : "no management answer found"} (${row.question_words} / ${row.answer_words} words)`).join("\n") || "None recognized"]);
        entries.push(["Forward-looking sentences", data.forward_looking.slice(0, 24).map(row => `${row.speaker} [${row.cue}${row.hedged ? ", hedged" : ""}]: ${row.sentence} [${row.citation.passage_id.slice(0, 12)}]`).join("\n") || "No cue word found"], ["Cue meaning", "Words appear in the text · not verified or interpreted"]);
        if (isObject(data.financial_mentions)) {
          entries.push(["Cited numerical mentions", data.financial_mentions.facts.slice(0, 8).map(fact => `${fact.metric_mention}: ${fact.quoted_decimal} ${fact.unit}`).join("\n") || "None in the annotated turns"], ["Event mentions", data.financial_mentions.event_mentions.slice(0, 8).map(event => `${event.mention}: occurrence ${event.occurrence}`).join("\n") || "None in the annotated turns"], ["Mention coverage", data.financial_mentions.coverage]);
        }
      }
      if (data.operation === "mention-diff") {
        const mentionLine = row => `${row.metric_mention}: ${row.quoted_decimal} ${row.unit}`;
        entries.push(["Mention comparison", "Parsed source mentions · not verified restatements"], ["Parser", `${data.nlp_profile} · ${data.coverage}`], ["Shared numerical mentions", data.shared_fact_count]);
        entries.push(["Only in the first document", data.base_only_facts.map(mentionLine).join("\n") || "None"], ["Only in the second document", data.revised_only_facts.map(mentionLine).join("\n") || "None"]);
        entries.push(["Events only in the first document", data.base_only_events.map(row => `${row.mention}: occurrence ${row.occurrence}`).join("\n") || "None"], ["Events only in the second document", data.revised_only_events.map(row => `${row.mention}: occurrence ${row.occurrence}`).join("\n") || "None"]);
        entries.push(["Entity text only in one document", [...data.base_only_entities, ...data.revised_only_entities].map(row => `${row.mention}: identity ${row.instrument_identity_state}`).join("\n") || "None"]);
      }
      if (data.operation === "compare") {
        entries.push(["Comparison", "Text differences with citations · not an interpretation"], ["Unchanged passages", data.unchanged_passages], ["Added / removed", `${data.counts.ADDED} / ${data.counts.REMOVED}`], ["Reworded / number-only", `${data.counts.REWORDED} / ${data.counts.NUMERIC_ONLY}`]);
        entries.push(["Changes", data.changes.slice(0, 24).map(row => row.base && row.revised ? `${row.kind}\n  − ${row.base.text}\n  + ${row.revised.text}` : row.base ? `REMOVED\n  − ${row.base.text}` : `ADDED\n  + ${row.revised.text}`).join("\n") || "The documents have identical passages"]);
        if (data.statement_conflicts?.base.length || data.statement_conflicts?.revised.length)
          entries.push(["Excluded from numerical comparison", [...data.statement_conflicts.base, ...data.statement_conflicts.revised].map(row => `${row.item} ${row.period} · conflicting source rows`).join("\n")]);
        entries.push(["Statement values that differ", data.statement_value_changes.map(row => `${row.item} ${row.period}: ${row.base} → ${row.revised} (difference ${row.difference})`).join("\n") || "None among recognized rows"]);
      }
      if (data.operation === "watch") entries.push(["Monitoring", "Explicit checks only · nothing runs in the background"], ["Baseline query", data.query], ["Baseline passages", data.baseline_passage_ids.length]);
      if (data.operation === "watch-history") {
        entries.push(["Watched query", data.query], ["Changes between checks", data.rows.map(row =>
          row.as_of + " · " + row.added.length + " added · " + row.removed.length + " removed").join("\n")]);
      }
      if (data.operation === "watch-check") {
        entries.push(["Watch state", data.alert_state], ["Monitoring", "Explicit check · no notification sent"], ["New passages", data.new_rows.map(row => row.text).join("\n") || "None"], ["Dropped passages", data.dropped_passage_ids.length], ["New documents", data.new_document_ids.length], ["Superseded documents", data.retired_document_ids.length]);
      }
            if (data.option_candidate) {
        entries.push(["Options link", data.link_id], ["Underlying", data.underlying_id], ["Equity stance", data.equity_stance || "None"], ["Option candidate", data.option_candidate], ["Admitted quotes", data.admitted_option_quotes]);
      }
      if (Array.isArray(data.rows) && data.rows[0] && data.rows[0].stance) {
        entries.push(["Research screen", data.screen_id], ["Signal", data.signal_id], ["Buys / sells / holds", `${data.metrics?.research_buys}/${data.metrics?.research_sells}/${data.metrics?.research_holds}`], ["Timing entries / exits / flips", `${data.metrics?.timing_entries}/${data.metrics?.timing_exits}/${data.metrics?.timing_flips}`]);
        data.rows.slice(0, 8).forEach(row => entries.push([row.instrument_id, `${row.stance} · weight ${row.research_weight}`]));
      }
      if (data.operation === "calculator") {
        if (data.source?.factor_model?.method === "OLS_WITH_INTERCEPT_EQUAL_WEIGHT_PANEL_RETURN_V1") {
          const model = data.source.factor_model;
          entries.push(["Factor reference", "Equal-weight selected instruments"], ["Return observations", model.observations],
            ["Dataset cutoff", data.source.factor_knowledge_at], ["Source classification", data.source.dataset_classification],
            ["Historical publication", data.source.historical_publication_time],
            ["Beta target / achieved", `${data.result.factor_targets[0]} / ${data.result.factor_exposures[0].toFixed(6)}`]);
          model.instruments.forEach((symbol, index) => entries.push([symbol, `Beta ${model.instrument_betas[index].toFixed(4)} · weight ${(data.result.weights[index] * 100).toFixed(2)}%`]));
        }
        entries.push(["Saved calculation", data.record_id], ["Calculator", data.kind], ["Persistence", "Local content-addressed record"], ["Replay", data.replay_state || "Saved from these inputs"]);
        if (isObject(data.source)) {
          if (data.source.dataset_id) entries.push(["Dataset", data.source.dataset_id], ["Series", data.source.instrument_id || (data.source.instruments || []).join(", ")], ["Field", data.source.field], ["Dataset classification", data.source.dataset_classification]);
          if (data.source.parent_record_id) entries.push(["Covariance record", data.source.parent_record_id]);
        }
        if (Array.isArray(data.result?.headline)) data.result.headline.forEach(row => entries.push([row.label, row.value]));
      }
      if (data.operation === "investigation") {
        entries.push(["Report", "Extractive cited findings · not generated analysis"], ["Answered", `${data.answered} of ${data.questions.length}`], ["Autonomy", "Single explicit request · no background agent"]);
        entries.push(["Findings", data.findings.map(finding => `${finding.question}\n  ${finding.answer ?? "No cited passage found"}${finding.citations[0] ? ` [${finding.citations[0].passage_id.slice(0, 12)}]` : ""}`).join("\n")]);
        const flagged = data.documents_reviewed.filter(row => row.inconsistent_checks.length || row.conflicts.length);
        entries.push(["Statement checks", flagged.map(row => `${row.document_title}: ${row.inconsistent_checks.map(check => `${check.check} ${check.period}`).join(", ") || "conflicting rows"}`).join("\n") || "No inconsistency found in recognized rows"]);
      }
    }
    if (typeof data.corpus_identity === "string" && typeof data.snapshot_id === "string") {
      entries.push(["Retrieval", data.retrieval_mode === "latent" ? "Corpus-local LSA · cosine relevance" : data.retrieval_mode === "hybrid" ? "Hybrid BM25 + corpus-local LSA · rank fusion" : "BM25 lexical · source citations"], ["Corpus", data.corpus_identity], ["Source scope", data.classification], ["Answer state", data.answer_state], ["Answer mode", data.answer_kind], ["Semantic / generative", `${data.semantic_state} / ${data.generative_state}`]);
      if (typeof data.model_id === "string") entries.push(["Saved retrieval model", data.model_id]);
      if (isObject(data.model) && data.model.model_kind === "CORPUS_LOCAL_LSA") entries.push(["Latent model scope", data.model.training_scope], ["Latent dimensions", data.model.dimensions], ["Feature policy", data.model.feature_policy], ["Latent query state", data.latent_query_state]);
      if (isObject(data.financial_nlp)) {
        entries.push(["Annotation profile", data.nlp_profile || "v1"], ["Annotation implementation", data.financial_nlp.implementation]);
        if (Array.isArray(data.financial_nlp.entity_mentions)) entries.push(["Cited entity mentions", data.financial_nlp.entity_mentions.slice(0, 8).map(item => item.mention || item.surface_text || "UNKNOWN").join("\n") || "No supported entity mentions"]);
        if (Array.isArray(data.financial_nlp.unsupported_mentions) && data.financial_nlp.unsupported_mentions.length) entries.push(["Unsupported mentions", data.financial_nlp.unsupported_mentions.slice(0, 8).map(item => `${item.provenance?.surface_text || "UNKNOWN"}: ${item.reason || "UNSUPPORTED"}`).join("\n")]);
        entries.push(["Financial NLP", "Original rule-based parsed mentions · not verified issuer facts"], ["Sentiment / issuer linking", `${data.financial_nlp.sentiment_state || "UNAVAILABLE"} / ${data.financial_nlp.issuer_linking_state || "UNKNOWN"}`], ["Event occurrence", "UNKNOWN · text mentions only"]);
        const facts = data.financial_nlp.facts || data.financial_nlp.mentions;
        if (Array.isArray(facts)) entries.push(["Cited numerical mentions", facts.slice(0, 8).map(fact => `${fact.metric_mention || fact.kind || fact.type || "Mention"}: ${fact.decimal_value ?? fact.value ?? "UNKNOWN"} ${fact.unit || ""}`).join("\n") || "No supported numerical mentions"]);
      }
      if (typeof data.answer === "string") entries.push(["Exact normalized source passage", data.answer]);
      if (Array.isArray(data.rows) && data.rows.length) entries.push(["Citation", data.rows[0].passage_id], ["Source URL", data.rows[0].source_url], ["Original-byte range", `${data.rows[0].source_start}–${data.rows[0].source_end}`]);
    }
    if (isObject(data.account)) {
      for (const [key, label] of [["cash", "Book cash · USD"], ["available_cash", "Available cash · USD"], ["dividend_receivable", "Dividend receivable · USD"], ["dividend_income", "Recognized dividend income · USD"], ["nav", "Modeled NAV · USD"], ["dividend_accrual_state", "Dividend evidence state"]]) {
        if (Object.hasOwn(data.account, key)) entries.push([label, data.account[key]]);
      }
    }
    if (typeof data.scoring_family === "string" || typeof data.evaluation_id === "string") {
      entries.push(["Scoring family", data.scoring_family || data.prediction_kind], ["Evaluation state", data.evaluation_state], ["Coverage", data.fit_diagnostics?.coverage_state || data.coverage_state]);
      if (isObject(data.fit_diagnostics)) entries.push(["Converged / total models", `${printable(data.fit_diagnostics.converged_models)} / ${printable(data.fit_diagnostics.models)}`]);
      if (isObject(data.metrics)) Object.entries(data.metrics).slice(0, 8).forEach(([key, value]) => entries.push([human(key), value]));
      entries.push(["Economic validation", data.economically_validated === false ? "Not established" : "Unknown"]);
    }
    if (typeof data.reconciliation_state === "string") entries.push(["Independent statement", data.reconciliation_state], ["External reconciliation", data.external_reconciled === false ? "Unverified" : "Unknown"]);
    const calculator = Array.isArray(data.headline) && data.headline.every(row => isObject(row) && typeof row.label === "string");
    if (calculator) {
      data.headline.forEach(row => entries.push([row.label, row.value]));
      Object.entries(data).filter(([key, value]) => key.endsWith("_limits") && typeof value === "string").forEach(([, value]) => entries.push(["Stated limits", value.replace(/_/g, " ").toLowerCase()]));
    }
    const team = typeof data.operation === "string" && data.operation.startsWith("alpha-team-");
    if (team) {
      const percent = value => typeof value === "number" ? (value * 100).toFixed(2) + "%" : null;
      if (data.state) entries.push(["State", human(data.state)]);
      if (data.reason) entries.push(["Outcome", data.reason]);
      if (Array.isArray(data.findings)) data.findings.filter(row => row.role !== "Director").forEach(row => entries.push([`${row.role} · ${human(row.state)}`, row.summary]));
      if (data.attempt) entries.push(["Study of these later dates", `Number ${data.attempt} · evidence required ${data.required_level.toPrecision(2)}`]);
      if (data.typical_dates_to_confirm) entries.push(["Typical dates to confirm", data.typical_dates_to_confirm], ["Typical dates to notice a failure", data.typical_dates_to_notice_failure]);
      if (data.operation === "alpha-team-review") {
        entries.push(["Later dates scored", data.new_dates]);
        if (data.new_dates) entries.push(["Dates already known when approved", data.dates_known_before_approval], ["Mean / expected rank correlation", `${data.mean_ic.toFixed(3)} / ${data.expected_ic.toFixed(3)}`],
          ["Evidence it works / it fails", `${[data.evidence_it_works, data.evidence_it_fails].map(value => value.toLocaleString("en-US", { maximumSignificantDigits: 3 })).join(" / ")} · ${data.evidence_needed} needed`],
          ["Return after costs", percent(data.net_return)], ["Largest fall", percent(data.largest_fall)]);
      }
      if (data.operation === "alpha-team-simulate" && data.days) {
        const money = value => value.toLocaleString("en-US", { maximumFractionDigits: 0 }), points = value => typeof value === "number" ? value.toFixed(1) : "None traded";
        entries.push(["Study state", human(data.study_state)], ["Bars traded", `${data.days} · ${data.days_known_before_approval} already known when approved`],
          ["Account value", `${money(data.ending_value)} from ${money(data.capital)} · ${percent(data.return)}`], ["Profit with free, instant trading", money(data.profit_without_costs)],
          ["Largest fall / worst bar", `${percent(data.largest_fall)} / ${percent(data.worst_day)}`],
          ["Cost per dollar traded, basis points", `${points(data.cost_per_dollar_bps)} · study assumed ${data.assumed_cost_bps}${data.costs_above_assumed ? " · use a higher cost in the next study" : ""}`],
          ["Bars at the volume limit", data.days_volume_limit_met]);
      }
      if (Array.isArray(data.studies)) entries.push(["Studies", data.studies.length], ["Waiting for approval", data.waiting_for_approval], ["Current signals", data.current.join("\n") || "None"]);
      if (Array.isArray(data.reviews)) entries.push(["Reviewed", data.reviewed], ["Not reviewed", data.not_reviewed]);
      if (data.restored_study) entries.push(["Current again", data.restored_study]);
      if (data.replay_state) entries.push(["Replay", human(data.replay_state)]);
      if (data.study_id) entries.push(["Study", data.study_id]);
    }
    if (!entries.length) return;
    $("analysis-summary-values").replaceChildren(...entries.map(([label, value]) => {
      const entry = el("div", "analysis-summary-entry");
      entry.append(el("dt", "context-label", label), el("dd", "context-value", printable(value)));
      return entry;
    }));
    if (window.GigFigures && (calculator || data.operation === "calculator")) {
      const saved = data.operation === "calculator", source = isObject(data.source) ? data.source : {};
      $("analysis-figures").replaceChildren(...window.GigFigures.draw(saved ? data.kind : kind, saved ? data.result : data, saved ? data.inputs : inputs, Array.isArray(source.instruments) ? source.instruments : null));
    }
    if (team && window.GigFigures) $("analysis-figures").replaceChildren(...window.GigFigures.draw(data.operation, data, inputs, null));
    $("analysis-summary-title").textContent = data.operation === "calculator" ? "Saved calculation" : calculator ? "Calculation summary" : "Saved evidence summary";
    $("analysis-summary-note").textContent = data.operation === "calculator" ? "Saved from the inputs in this record and recomputed on replay. No order, allocation or trading approval is established." : calculator ? "Model estimate computed from the inputs you supplied. Nothing was saved or sent. No order, allocation or trading approval is established." : isObject(data.account) ? "SIMULATED supported-scope account. A dividend receivable is not available cash. Unknown valuation remains unknown; funding is not independently certified." : "Saved research diagnostics. Output units, missing folds and uncertainty remain explicit. No profitability, calibrated trading confidence or trading approval is established.";
    if (team) {
      $("analysis-summary-title").textContent = "Alpha research team";
      $("analysis-summary-note").textContent = "Research weights from fixed calculations on stored bars. Fills are assumed at the close with a fixed cost; borrow and financing are not modeled. No order or trading approval is established.";
      if (data.operation === "alpha-team-simulate") $("analysis-summary-note").textContent = "Simulated fills at each bar's average price plus the stated costs. Real fills, borrow and locates can be worse. No order was sent and no trading approval is established.";
    }
    if (data.schema_version === "synthetic-displayed-routing-v1") {
      $("analysis-summary-title").textContent = "Offline venue comparison";
      $("analysis-summary-note").textContent = "Synthetic displayed quantities only. Fill probability and executable liquidity are unknown. No orders sent.";
    }
    if (data.passive_queue) {
      $("analysis-summary-title").textContent = "Passive queue sensitivity";
      $("analysis-summary-note").textContent = data.passive_queue.limitations;
    }
    if (data.version === "executed-cost-evidence-v4") {
      $("analysis-summary-title").textContent = "Execution spread attribution";
      $("analysis-summary-note").textContent = "Full spreads use the submitted quote midpoint and fill direction. The signed midpoint change describes the selected horizon. Venue coverage and causal market impact remain unknown.";
    }
    if (data.wire_schema === "gig.metric_result") {
      $("analysis-summary-title").textContent = "Engine book metrics";
      $("analysis-summary-note").textContent = "Exact fractions and missing codes from the submitted export. Inspection is read only. Market origin and observation time remain unknown.";
    }
    if (data.recovery_status && data.schedule_id) {
      $("analysis-summary-title").textContent = "Schedule recovery";
      $("analysis-summary-note").textContent = "Read-only inspection. Unconfirmed offline effects retain their reconciliation fence.";
    }
    if (bookChange) {
      $("analysis-summary-title").textContent = "Saved book comparison";
      $("analysis-summary-note").textContent = "Exact changes in producer units. Order follows the submitted journal prefixes. Elapsed market time and intervening events remain unknown.";
    }
    if (["SAVED_DISCRETE_SCENARIOS_ONLY", "SAVED_SCENARIOS_AND_MODELED_REPRICING_GRID"].includes(data.scope)) {
      $("analysis-summary-title").textContent = "Funded scenario loss screen";
      $("analysis-summary-note").textContent = data.reverse_stress ? "Spot, volatility and time shocks scale together. Losses between grid points and breach probabilities are unknown." : "The threshold includes equality. Only saved shocks are evaluated. Loss probability and losses outside those scenarios remain unknown.";
    }
    if (data.scope === "FIXED_GREEKS_INDEPENDENT_WORKING_ORDER_FILLS") {
      $("analysis-summary-title").textContent = "Funded delta exposure by underlying";
      $("analysis-summary-note").textContent = data.offset_stress?.scope ?? data.lot_comparison?.scope ?? "Model sensitivity at saved prices and Greeks. The offset assumes fractional shares. Funding, borrow, fees and executable liquidity are unassessed.";
    }
    $("analysis-summary").classList.remove("hidden");
    $("analysis-summary-values").querySelectorAll("dd").forEach(value => {
      if (value.scrollHeight > value.clientHeight + 1 || value.scrollWidth > value.clientWidth + 1) value.tabIndex = 0;
    });
  }
  function rememberExperiment(action, result) {
    if (!["research-model", "pairs-research", "options-research", "research-signals", "economic-research", "microstructure-research"].includes(action)) return;
    const data = result.data, identity = data.run_id || data.signal_id || data.report_id;
    if (typeof identity !== "string" || !/^[a-f0-9]{64}$/.test(identity)) return;
    if (comparisonResults.some(item => item.identity === identity)) return;
    const entry = { identity, action, dataset: data.dataset_id || null, source: result.provenance.source, classification: data.input_classification || result.provenance.classification, as_of: result.provenance.as_of, metrics: isObject(data.metrics) ? data.metrics : {} };
    comparisonResults.push(entry);
    if (comparisonResults.length > 12) comparisonResults.shift();
    for (const field of ["compare-left", "compare-right"]) {
      const selection = $(field), old = selection.value;
      selection.replaceChildren(...comparisonResults.map(item => { const option = el("option", "", `${human(item.action)} · ${item.identity.slice(0, 12)}`); option.value = item.identity; return option; }));
      selection.value = comparisonResults.some(item => item.identity === old) ? old : entry.identity;
    }
    $("compare-right").value = entry.identity;
    if (comparisonResults.length > 1) $("compare-left").value = comparisonResults[comparisonResults.length - 2].identity;
    renderComparison();
  }
  function renderComparison() {
    const left = comparisonResults.find(item => item.identity === $("compare-left").value);
    const right = comparisonResults.find(item => item.identity === $("compare-right").value);
    $("experiment-comparison").classList.toggle("hidden", !left || !right);
    if (!left || !right) return;
    const sameDataset = left.dataset && left.dataset === right.dataset;
    $("comparison-policy").textContent = (sameDataset ? "Same admitted dataset identity." : "Different or unspecified datasets; results are not directly comparable.") + " Metrics retain each experiment's meaning. Session-only comparison; no economic validation or trading approval.";
    const rows = [["Experiment", left.action, right.action], ["Immutable identity", left.identity, right.identity], ["Dataset", left.dataset, right.dataset], ["Source", left.source, right.source], ["Input classification", left.classification, right.classification], ["As of", left.as_of, right.as_of]];
    const keys = [...new Set([...Object.keys(left.metrics), ...Object.keys(right.metrics)])].slice(0, 24);
    keys.forEach(key => rows.push([human(key), left.metrics[key], right.metrics[key]]));
    $("comparison-body").replaceChildren(...rows.map(values => { const row = el("tr"); values.forEach((value, index) => row.append(el(index ? "td" : "th", "", printable(value)))); return row; }));
  }
  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    $("theme-toggle").setAttribute("aria-label", `Switch to ${theme === "dark" ? "light" : "dark"} theme`);
    try { localStorage.setItem("gig-theme", theme); } catch { /* Privacy mode may deny persistence. */ }
    renderChart();
  }
  nav();
  let storedTheme;
  try { storedTheme = localStorage.getItem("gig-theme"); } catch { /* Keep default theme. */ }
  setTheme(["light", "dark"].includes(storedTheme) ? storedTheme : "dark");
  const updateClock = () => { const now = new Date(); $("clock").dateTime = now.toISOString(); $("clock").textContent = `${now.toISOString().slice(11, 19)} UTC`; };
  updateClock(); setInterval(updateClock, 1000);
  $("skip-link").addEventListener("click", (event) => { event.preventDefault(); $("content").focus(); });
  $("theme-toggle").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
  $("data-mode").addEventListener("change", () => { state.mode = $("data-mode").value; $("analysis-engine").disabled = state.mode !== "local"; if (state.mode !== "local") $("analysis-engine").value = "default"; loadSection(); });
  $("analysis-engine").addEventListener("change", loadSection);
  $("universe-id").addEventListener("change", loadSection);
  $("depth-instrument").addEventListener("change", loadSection);
  $("context-expand").addEventListener("click", () => { const expanded = $("context-expand").getAttribute("aria-expanded") !== "true"; $("context-expand").setAttribute("aria-expanded", String(expanded)); $("context-expand").textContent = expanded ? "Show less" : "Show full provenance"; $("analysis-grid").classList.toggle("context-expanded", expanded); });
  $("orbit-toggle").addEventListener("click", () => setOrbit(!state.orbit));
  if (typeof motionPreference.addEventListener === "function") motionPreference.addEventListener("change", () => { if (motionPreference.matches) setOrbit(false); });
  $("freshness-policy").addEventListener("change", loadSection);
  $("replay-asof").addEventListener("change", loadSection);
  $("refresh").addEventListener("click", loadSection);
  $("table-search").addEventListener("input", renderTable);
  $("evidence-table-view").addEventListener("change", () => {
    state.rows = state.tables && state.tables[$("evidence-table-view").value] || [];
    state.sort = null;
    $("table-search").value = "";
    renderTable();
  });
  $("export-csv").addEventListener("click", exportCsv);
  $("authored-pdf").addEventListener("change", async () => {
    const picker = $("authored-pdf"), editor = $("analytics-input"), status = $("pdf-status");
    const file = picker.files[0], kind = $("analytics-kind").value, fileType = authoredFileTypes[kind];
    if (!fileType) return;
    try {
      const request = JSON.parse(editor.value);
      request[fileType.field] = "";
      editor.value = JSON.stringify(request, null, 2);
      if (!file) { status.textContent = ""; return; }
      if (!file.size || file.size > fileType.maxBytes) throw new Error();
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (picker.files[0] !== file || $("analytics-kind").value !== kind) return;
      const current = JSON.parse(editor.value);
      current[fileType.field] = btoa(Array.from(bytes, b => String.fromCharCode(b)).join(""));
      editor.value = JSON.stringify(current, null, 2);
      status.textContent = file.name + " selected locally. Review the document identity before submitting.";
    } catch {
      if (picker.files[0] === file) status.textContent = fileType.label + ". Check the file size and JSON inputs.";
    }
  });
  $("analytics-kind").addEventListener("change", loadExample);
  $("load-example").addEventListener("click", loadExample);
  $("run-analysis").addEventListener("click", runAnalysis);
  $("compare-left").addEventListener("change", renderComparison);
  $("compare-right").addEventListener("change", renderComparison);
  window.addEventListener("hashchange", selectSection);
  const setNav = (collapsed) => {
    document.body.classList.toggle("nav-collapsed", collapsed);
    $("nav-toggle").setAttribute("aria-expanded", String(!collapsed));
    $("nav-toggle").setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
    $("nav-toggle").title = collapsed ? "Expand navigation" : "Collapse navigation";
    try { localStorage.setItem("gig-nav-collapsed", collapsed ? "1" : "0"); } catch { /* Keep the choice for this page only. */ }
  };
  let navCollapsed = false;
  try { navCollapsed = localStorage.getItem("gig-nav-collapsed") === "1"; } catch { /* Default expanded. */ }
  setNav(navCollapsed);
  $("nav-toggle").addEventListener("click", () => setNav(!document.body.classList.contains("nav-collapsed")));
  [2, 3].forEach((dimension) => $(`view-${dimension}d`).addEventListener("click", () => { state.dimension = dimension; [2, 3].forEach((d) => $(`view-${d}d`).setAttribute("aria-pressed", String(d === dimension))); renderChart(); }));
  $("chart-reset").addEventListener("click", () => { state.angle = -.55; state.tilt = .40; state.zoom = 1; renderChart(); });
  const canvas = $("analytics-chart");
  canvas.addEventListener("pointerenter", () => setOrbit(false));
  canvas.addEventListener("pointerdown", (event) => { if (event.button !== 0) return; setOrbit(false); state.drag = { x: event.clientX, y: event.clientY }; canvas.setPointerCapture(event.pointerId); });
  canvas.addEventListener("pointermove", chartPointer);
  canvas.addEventListener("pointerup", () => { state.drag = null; });
  canvas.addEventListener("pointercancel", () => { state.drag = null; });
  canvas.addEventListener("pointerleave", () => $("chart-tooltip").classList.add("hidden"));
  canvas.addEventListener("wheel", (event) => { if (!state.points.length) return; event.preventDefault(); state.zoom = Math.max(.45, Math.min(2.5, state.zoom * (event.deltaY > 0 ? .92 : 1.08))); renderChart(); }, { passive: false });
  canvas.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "+", "=", "-", "0"].includes(event.key)) return;
    event.preventDefault();
    setOrbit(false);
    if (event.key === "ArrowLeft") state.angle -= .1;
    if (event.key === "ArrowRight") state.angle += .1;
    if (event.key === "ArrowUp") state.tilt = Math.min(1.2, state.tilt + .1);
    if (event.key === "ArrowDown") state.tilt = Math.max(-1.2, state.tilt - .1);
    if (event.key === "+" || event.key === "=") state.zoom = Math.min(2.5, state.zoom * 1.1);
    if (event.key === "-") state.zoom = Math.max(.45, state.zoom / 1.1);
    if (event.key === "0") { state.angle = -.55; state.tilt = .40; state.zoom = 1; }
    renderChart();
  });
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(renderChart).observe($("chart-container"));
  else window.addEventListener("resize", renderChart);
  selectSection();
})();
