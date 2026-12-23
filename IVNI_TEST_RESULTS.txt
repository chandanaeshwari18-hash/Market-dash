IVNI v1.1 + Hub/Kite integration - test run 2026-12-23 10:13 UTC, python 3.13.18
Suite 1: ivni_tests.py (70 tests, from the reviewed handoff package, unchanged)
Suite 2: ivni_hub_tests.py (21 integration tests, stub Kite + the Hub's real risk.py)

=== SUITE 1 ===
test_aligned_15m_mode (__main__.T1_Swing.test_aligned_15m_mode) ... ok
test_close_must_be_beyond_not_wick (__main__.T1_Swing.test_close_must_be_beyond_not_wick) ... ok
test_confirmation_rules (__main__.T1_Swing.test_confirmation_rules) ... ok
test_direction_and_rolling_window (__main__.T1_Swing.test_direction_and_rolling_window) ... ok
test_excludes_trigger_candle_and_needs_3 (__main__.T1_Swing.test_excludes_trigger_candle_and_needs_3) ... ok
test_fresh_break_rule_on_fixed_level (__main__.T1_Swing.test_fresh_break_rule_on_fixed_level) ... ok
test_gap_in_candles_returns_none (__main__.T1_Swing.test_gap_in_candles_returns_none) ... ok
test_opening_range_model3 (__main__.T1_Swing.test_opening_range_model3) ... ok
test_prior_3x5_definition (__main__.T1_Swing.test_prior_3x5_definition) ... ok
test_m1_boundary (__main__.T2_Regime.test_m1_boundary) ... ok
test_m1_needs_two_of_three_up (__main__.T2_Regime.test_m1_needs_two_of_three_up) ... ok
test_m2_boundary_and_direction (__main__.T2_Regime.test_m2_boundary_and_direction) ... ok
test_m3_band_is_strict (__main__.T2_Regime.test_m3_band_is_strict) ... ok
test_m3_excludes_big_moves_and_no_fallthrough (__main__.T2_Regime.test_m3_excludes_big_moves_and_no_fallthrough) ... ok
test_m3_percentile_rule (__main__.T2_Regime.test_m3_percentile_rule) ... ok
test_m3_requires_low_and_inside_band (__main__.T2_Regime.test_m3_requires_low_and_inside_band) ... ok
test_missing_data (__main__.T2_Regime.test_missing_data) ... ok
test_percentile_needs_min_history (__main__.T2_Regime.test_percentile_needs_min_history) ... ok
test_percentile_uses_past_only (__main__.T2_Regime.test_percentile_uses_past_only) ... ok
test_ties_count_as_neither (__main__.T2_Regime.test_ties_count_as_neither) ... ok
test_gap_through_stop_fills_at_open (__main__.T3_Trailing.test_gap_through_stop_fills_at_open) ... ok
test_index_invalidation_ce_and_pe (__main__.T3_Trailing.test_index_invalidation_ce_and_pe) ... ok
test_initial_sl_label_and_fill (__main__.T3_Trailing.test_initial_sl_label_and_fill) ... ok
test_levels (__main__.T3_Trailing.test_levels) ... ok
test_matches_original_class_semantics (__main__.T3_Trailing.test_matches_original_class_semantics)
Original IVNITradeManager rule: SL = max(old, best - trail) once price >= activation; exit when price <= SL. ... ok
test_pdf_example_ratchet (__main__.T3_Trailing.test_pdf_example_ratchet) ... ok
test_same_candle_high_then_stop_uses_old_stop (__main__.T3_Trailing.test_same_candle_high_then_stop_uses_old_stop) ... ok
test_session_end_and_missing_data (__main__.T3_Trailing.test_session_end_and_missing_data) ... ok
test_slippage_applied_to_exit (__main__.T3_Trailing.test_slippage_applied_to_exit) ... ok
test_stop_never_moves_down_random (__main__.T3_Trailing.test_stop_never_moves_down_random) ... ok
test_wick_only_does_not_invalidate_in_close_mode (__main__.T3_Trailing.test_wick_only_does_not_invalidate_in_close_mode) ... ok
test_db_refuses_second_open_position (__main__.T4_Lock.test_db_refuses_second_open_position) ... ok
test_engine_logs_signal_during_lock_as_blocked (__main__.T4_Lock.test_engine_logs_signal_during_lock_as_blocked) ... ok
test_signal_duplicate_rejected (__main__.T4_Lock.test_signal_duplicate_rejected) ... ok
test_unlock_only_by_close (__main__.T4_Lock.test_unlock_only_by_close) ... ok
test_cancelled_when_confirmation_fails (__main__.T5_Engine.test_cancelled_when_confirmation_fails) ... ok
test_causality_truncation (__main__.T5_Engine.test_causality_truncation)
Decisions up to candle N must be identical whether or not the future exists. ... ok
test_data_error_blocks_entry (__main__.T5_Engine.test_data_error_blocks_entry) ... ok
test_future_vix_cannot_change_past_regime (__main__.T5_Engine.test_future_vix_cannot_change_past_regime) ... ok
test_initial_sl_loss (__main__.T5_Engine.test_initial_sl_loss) ... ok
test_inside_range_no_trade_even_with_rising_vix (__main__.T5_Engine.test_inside_range_no_trade_even_with_rising_vix) ... ok
test_last_entry_time (__main__.T5_Engine.test_last_entry_time) ... ok
test_never_overlapping_positions_synthetic (__main__.T5_Engine.test_never_overlapping_positions_synthetic) ... ok
test_no_regime_no_signal (__main__.T5_Engine.test_no_regime_no_signal) ... ok
test_quality_gate (__main__.T5_Engine.test_quality_gate) ... ok
test_reentry_after_close_and_max_two_trades (__main__.T5_Engine.test_reentry_after_close_and_max_two_trades) ... ok
test_replay_is_idempotent (__main__.T5_Engine.test_replay_is_idempotent) ... ok
test_same_level_not_reused (__main__.T5_Engine.test_same_level_not_reused) ... ok
test_session_end_liquidation (__main__.T5_Engine.test_session_end_liquidation) ... ok
test_size_block_reports_capital_needed (__main__.T5_Engine.test_size_block_reports_capital_needed) ... ok
test_trailing_winner_with_exact_numbers (__main__.T5_Engine.test_trailing_winner_with_exact_numbers) ... ok
test_trigger_before_exit_cannot_reuse (__main__.T5_Engine.test_trigger_before_exit_cannot_reuse) ... ok
test_two_consecutive_losses_stop_day (__main__.T5_Engine.test_two_consecutive_losses_stop_day) ... ok
test_agent_card_live_replay (__main__.T6_Misc.test_agent_card_live_replay) ... ok
test_bs_put_call_parity_and_monotone (__main__.T6_Misc.test_bs_put_call_parity_and_monotone) ... ok
test_costs_match_existing_engine_formula (__main__.T6_Misc.test_costs_match_existing_engine_formula) ... ok
test_csv_provider_real_quotes_with_bid_ask (__main__.T6_Misc.test_csv_provider_real_quotes_with_bid_ask) ... ok
test_metrics (__main__.T6_Misc.test_metrics) ... ok
test_no_order_placement_code_and_paper_guard (__main__.T6_Misc.test_no_order_placement_code_and_paper_guard) ... ok
test_proxy_provider_prices_are_sane (__main__.T6_Misc.test_proxy_provider_prices_are_sane) ... ok
test_sizing (__main__.T6_Misc.test_sizing) ... ok
test_agent_passes_central_risk_request_and_approval (__main__.T7_ReleaseHardening.test_agent_passes_central_risk_request_and_approval) ... ok
test_agent_requires_central_risk_callback_by_default (__main__.T7_ReleaseHardening.test_agent_requires_central_risk_callback_by_default) ... ok
test_config_rejects_non_five_minute_candles (__main__.T7_ReleaseHardening.test_config_rejects_non_five_minute_candles) ... ok
test_config_rejects_non_paper_mode (__main__.T7_ReleaseHardening.test_config_rejects_non_paper_mode) ... ok
test_enabled_hub_gate_without_callback_blocks_entry (__main__.T7_ReleaseHardening.test_enabled_hub_gate_without_callback_blocks_entry) ... ok
test_real_contract_requires_two_sided_quote_and_volume (__main__.T7_ReleaseHardening.test_real_contract_requires_two_sided_quote_and_volume) ... ok
test_runner_rejects_duplicate_nifty_timestamps (__main__.T7_ReleaseHardening.test_runner_rejects_duplicate_nifty_timestamps) ... ok
test_runner_rejects_invalid_nifty_ohlc (__main__.T7_ReleaseHardening.test_runner_rejects_invalid_nifty_ohlc) ... ok
test_unverified_contract_metadata_blocks_paper_entry (__main__.T7_ReleaseHardening.test_unverified_contract_metadata_blocks_paper_entry) ... ok

----------------------------------------------------------------------
Ran 70 tests in 7.971s

OK

=== SUITE 2 ===
test_approves_clean_context (__main__.T_Gate.test_approves_clean_context) ... ok
test_core_rejects_non_explicit_gate_results (__main__.T_Gate.test_core_rejects_non_explicit_gate_results) ... ok
test_decision_is_taken_once (__main__.T_Gate.test_decision_is_taken_once) ... ok
test_fail_closed_on_exception_missing_and_ambiguous (__main__.T_Gate.test_fail_closed_on_exception_missing_and_ambiguous) ... ok
test_hub_state_vetoes (__main__.T_Gate.test_hub_state_vetoes) ... ok
test_stale_signal_rejected (__main__.T_Gate.test_stale_signal_rejected) ... ok
test_vetoes_reach_the_gate (__main__.T_Gate.test_vetoes_reach_the_gate) ... ok
test_adapter_has_no_order_calls (__main__.T_Live.test_adapter_has_no_order_calls) ... ok
test_crossed_or_zero_volume_or_stale_quote_rejected (__main__.T_Live.test_crossed_or_zero_volume_or_stale_quote_rejected) ... ok
test_end_to_end_paper_entry (__main__.T_Live.test_end_to_end_paper_entry) ... ok
test_expiry_day_blocked_by_central_gate (__main__.T_Live.test_expiry_day_blocked_by_central_gate) ... ok
test_hist_feed_down_no_trade (__main__.T_Live.test_hist_feed_down_no_trade) ... ok
test_journal_rows_once (__main__.T_Live.test_journal_rows_once) ... ok
test_missing_vix_history_blocks (__main__.T_Live.test_missing_vix_history_blocks) ... ok
test_no_snapshot_no_entry (__main__.T_Live.test_no_snapshot_no_entry) ... ok
test_replay_stable_after_gate_and_snapshot_stored (__main__.T_Live.test_replay_stable_after_gate_and_snapshot_stored) ... ok
test_risk_veto_blocks_and_is_logged (__main__.T_Live.test_risk_veto_blocks_and_is_logged) ... ok
test_tz_aware_feed_rejected (__main__.T_Live.test_tz_aware_feed_rejected) ... ok
test_unverified_metadata_blocks (__main__.T_Live.test_unverified_metadata_blocks) ... ok
test_unverified_cases (__main__.T_Meta.test_unverified_cases) ... ok
test_verified (__main__.T_Meta.test_verified) ... ok

----------------------------------------------------------------------
Ran 21 tests in 0.523s

OK

=== APP BLOCK (exec of the new app.py section with stubs) ===
err: '' ran: True
OK ACTIVE_LOCKED | regime M1 | trades 0/2
State: ACTIVE_LOCKED
VIX regime: M1 - VIX +8.33% >= 3.0% and 3/3 candles up
Trades today 0/2, realized net 0, consecutive losses 0
OPEN M1 CE 22050 2025-01-09 lots 1: entry 101.50, stop 76.13, peak 101.50, trailing off, index invalidation 21998.0
Setup waiting for next-candle confirmation: M1 CE beyond 22022.0
signal 09:30 M1 CE -> ACCEPTED q=98.0
signal 09:35 M1 CE -> PENDING
[('ACCEPTED', '{"regime_strength": 1.0, "vix_direction": 1.0, "breakout": 0'), ('PENDING', '')]
second run ran: False
