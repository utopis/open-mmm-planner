#!/usr/bin/env Rscript
# =============================================================================
# run_robyn.R — Meta Robyn (facebookexperimental/Robyn, MIT) Cross-Check Script
#
# Usage:
#   1. Export your weekly dataset CSV from Open MMM Planner:
#        curl http://localhost:8108/api/dataset?format=csv -o data/weekly_mmm.csv
#   2. Install Robyn in R (one-time):
#        install.packages(c("Robyn", "jsonlite", "dplyr"))
#   3. Run:
#        Rscript scripts/run_robyn.R data/weekly_mmm.csv data/robyn_output.json
# =============================================================================

suppressPackageStartupMessages({
  library(Robyn)
  library(jsonlite)
  library(dplyr)
})

args <- commandArgs(trailingOnly = TRUE)
input_csv  <- ifelse(length(args) >= 1, args[1], "data/weekly_mmm.csv")
output_json <- ifelse(length(args) >= 2, args[2], "data/robyn_output.json")
plot_folder <- "data/robyn_plots"
dir.create(plot_folder, showWarnings = FALSE, recursive = TRUE)

cat(sprintf("[Robyn] Loading weekly dataset from %s ...\n", input_csv))
dt_input <- read.csv(input_csv, stringsAsFactors = FALSE)
dt_input$week_start <- as.Date(dt_input$week_start)

paid_media_spends <- c(
  "spend_meta_prospecting",
  "spend_meta_retargeting",
  "spend_tiktok",
  "spend_google_brand",
  "spend_google_nonbrand_pmax",
  "spend_youtube",
  "spend_email_sms"
)

context_vars <- c(
  "promo_flag",
  "holiday_bfcm",
  "holiday_valentines",
  "holiday_mothers_day",
  "holiday_gifting",
  "price_index"
)

InputCollect <- robyn_inputs(
  dt_input = dt_input,
  dt_holidays = dt_prophet_holidays,
  date_var = "week_start",
  dep_var = "revenue",
  dep_var_type = "revenue",
  prophet_vars = c("trend", "season", "holiday"),
  prophet_country = "US",
  context_vars = context_vars,
  paid_media_spends = paid_media_spends,
  paid_media_vars = paid_media_spends,
  adstock = "geometric",
  window_start = min(dt_input$week_start),
  window_end = max(dt_input$week_start)
)

# Geometric adstock + Hill saturation hyperparameter bounds
hyperparameters <- list(
  spend_meta_prospecting_alphas = c(0.5, 3.0),
  spend_meta_prospecting_gammas = c(0.3, 1.0),
  spend_meta_prospecting_thetas = c(0.05, 0.70),
  spend_meta_retargeting_alphas = c(0.5, 3.0),
  spend_meta_retargeting_gammas = c(0.3, 1.0),
  spend_meta_retargeting_thetas = c(0.05, 0.50),
  spend_tiktok_alphas = c(0.5, 3.0),
  spend_tiktok_gammas = c(0.3, 1.0),
  spend_tiktok_thetas = c(0.05, 0.65),
  spend_google_brand_alphas = c(0.5, 3.0),
  spend_google_brand_gammas = c(0.3, 1.0),
  spend_google_brand_thetas = c(0.02, 0.35),
  spend_google_nonbrand_pmax_alphas = c(0.5, 3.0),
  spend_google_nonbrand_pmax_gammas = c(0.3, 1.0),
  spend_google_nonbrand_pmax_thetas = c(0.05, 0.55),
  spend_youtube_alphas = c(0.5, 3.0),
  spend_youtube_gammas = c(0.3, 1.0),
  spend_youtube_thetas = c(0.15, 0.75),
  spend_email_sms_alphas = c(0.5, 3.0),
  spend_email_sms_gammas = c(0.3, 1.0),
  spend_email_sms_thetas = c(0.02, 0.35),
  train_size = c(0.75, 0.90)
)

InputCollect <- robyn_inputs(InputCollect = InputCollect, hyperparameters = hyperparameters)

cat("[Robyn] Running Nevergrad multi-objective search (NRMSE + DECOMP.RSSD)...\n")
OutputModels <- robyn_run(
  InputCollect = InputCollect,
  cores = max(1L, parallel::detectCores() - 1L),
  iterations = 1500,
  trials = 3,
  ts_validation = TRUE,
  add_penalty_factor = FALSE
)

OutputCollect <- robyn_outputs(
  InputCollect,
  OutputModels,
  pareto_fronts = "auto",
  csv_out = "pareto",
  clusters = TRUE,
  plot_pareto = TRUE,
  plot_folder = plot_folder
)

# Select top Pareto model by combined NRMSE + RSSD score
pareto_summary <- OutputCollect$resultHypParam %>%
  mutate(score = nrmse + decomp.rssd) %>%
  arrange(score)
best_sol <- pareto_summary$solID[1]
cat(sprintf("[Robyn] Best Pareto solution: %s (NRMSE=%.4f, RSSD=%.4f)\n",
            best_sol, pareto_summary$nrmse[1], pareto_summary$decomp.rssd[1]))

# Run Meta Robyn budget allocator for next 4 weeks at current average budget
AllocatorCollect <- robyn_allocator(
  InputCollect = InputCollect,
  OutputCollect = OutputCollect,
  select_model = best_sol,
  scenario = "max_response",
  channel_constr_low = 0.5,
  channel_constr_up = 2.0,
  date_range = "last_4"
)

# Export summary in Open MMM Planner compatible JSON format
decomp_best <- OutputCollect$xDecompAgg %>% filter(solID == best_sol)
payload <- list(
  engine = "robyn",
  solution_id = best_sol,
  r2_train = pareto_summary$rsq_train[1],
  r2_holdout = pareto_summary$rsq_val[1],
  nrmse = pareto_summary$nrmse[1],
  rssd = pareto_summary$decomp.rssd[1],
  channels = decomp_best %>% select(rn, total_spend, xDecompAgg, roi_total, roi_mean),
  allocator = AllocatorCollect$dt_optimOut
)

write_json(payload, output_json, auto_unbox = TRUE, pretty = TRUE)
cat(sprintf("[Robyn] Wrote summary to %s\n", output_json))
