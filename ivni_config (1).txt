{
  "_note": "IVNI v1.1 configuration. Keys marked SPEC come from the PDF. Keys marked ASSUMPTION are NOT in the PDF and need your approval (see IVNI_DEFINITIONS.md).",
  "mode": "PAPER_ONLY",
  "session": {
    "open": "09:15",
    "candle_min": 5,
    "last_entry": "14:30",
    "flat_by": "15:15",
    "_last_entry": "ASSUMPTION A-12 (set null to disable). flat_by: SPEC says close before a configured cutoff; 15:15 is ASSUMPTION A-11."
  },
  "regime": {
    "rise_pct": 3.0,
    "fall_pct": -3.0,
    "low_abs": 12.0,
    "low_percentile": 25,
    "pct_lookback_sessions": 250,
    "pct_min_sessions": 120,
    "direction_candles": 3,
    "direction_min_count": 2,
    "_note": "rise/fall/low_abs/percentile/direction 2-of-3 are SPEC. Lookback 250 and min 120 sessions are ASSUMPTION A-6."
  },
  "setup": {
    "swing_mode": "prior_3x5",
    "swing_lookback_candles": 3,
    "fresh_break": true,
    "confirm_rule": "close_beyond",
    "or_start": "09:15",
    "or_end": "09:45",
    "direction_filter": {
      "M1": "both",
      "M2": "both",
      "M3": "both"
    },
    "regime_must_hold_at_confirm": true,
    "block_same_level_reuse": true,
    "_note": "swing_mode (A-1), fresh_break (A-2), confirm_rule (A-3), both-direction filter (A-16), regime recheck (A-19), level reuse (A-18) are ASSUMPTIONS. OR 09:15-09:45 is SPEC."
  },
  "trade": {
    "premium_sl_pct": 25.0,
    "activation_pct": 50.0,
    "trail_mode": "pct_of_entry",
    "trail_value": 10.0,
    "index_invalidation_mode": "close",
    "contract": "ATM",
    "slippage_pct": 1.0,
    "max_missing_option_bars": 3,
    "_note": "premium_sl_pct 25 = SPEC test parameter. activation 50% and trail 10% of entry derive from the PDF illustration (100/150/10) = ASSUMPTION A-8. Index invalidation rule A-9/A-10. Contract ATM default A-20."
  },
  "risk": {
    "paper_capital": 1500000,
    "risk_per_trade_pct": 0.25,
    "daily_loss_pct": 0.75,
    "max_trades_day": 2,
    "max_consecutive_losses": 2,
    "_note": "pct values and limits are SPEC. paper_capital 15 lakh is ASSUMPTION: at 0.25% risk and a 25% premium stop one Nifty lot needs roughly Rs 10 lakh+ (see definitions doc, section 7)."
  },
  "quality": {
    "min_score": 70,
    "high_score": 85,
    "weights": {
      "regime_strength": 25,
      "vix_direction": 20,
      "breakout": 30,
      "confirmation": 15,
      "execution": 10
    },
    "regime_full_pct": 6.0,
    "spread_best_pct": 1.0,
    "spread_worst_pct": 5.0,
    "assumed_spread_pct": 2.0,
    "_note": "weights and 70/85 cut-offs are SPEC. All component formulas are ASSUMPTION A-17."
  },
  "contract": {
    "strike_step": 50,
    "lot_size_by_date": [
      [
        "2000-01-01",
        75
      ]
    ],
    "expiry_weekday_by_date": [
      [
        "2000-01-01",
        3
      ],
      [
        "2025-09-01",
        1
      ]
    ],
    "expiry_day_policy": "trade",
    "_note": "VERIFY lot size and weekly-expiry weekday against NSE circulars for each period you test. Values here are placeholders, not authoritative. metadata_verified=false is a release safety interlock: replace lot-size and expiry tables with verified date-effective exchange data and explicitly set true before paper entries are permitted.",
    "metadata_verified": false
  },
  "proxy": {
    "enabled_label": "PROXY - Black-Scholes with India VIX as ATM IV. NOT evidence of real option P&L.",
    "risk_free_pct": 6.5,
    "iv_scale": 1.0
  },
  "costs": {
    "brokerage_per_order": 20.0,
    "stt_sell_pct": 0.15,
    "exchange_pct": 0.03553,
    "sebi_pct": 0.0001,
    "ipft_pct": 1e-07,
    "stamp_buy_pct": 0.003,
    "gst_pct": 18.0,
    "_note": "Same rates as the existing app engine (Zerodha-style). Statutory rates change: VERIFY against the broker calculator."
  },
  "backtest": {
    "split": [
      0.6,
      0.2,
      0.2
    ],
    "min_signals_target": 100
  },
  "hub_gates": {
    "enabled": false,
    "_note": "PROPOSED P-4. The PDF says Central Risk Engine approval is mandatory but says IVNI must not import rules of other strategies. Off until you decide."
  }
}
