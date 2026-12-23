-- IVNI (Agent 11) SQLite schema. Paper trading only. Nine tables named in the spec + schema_meta.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (k TEXT PRIMARY KEY, v TEXT);

CREATE TABLE IF NOT EXISTS vix_ticks (            -- 5-minute India VIX candles (completed only)
  ts TEXT PRIMARY KEY,                            -- candle START time, IST, 'YYYY-MM-DD HH:MM:SS'
  open REAL, high REAL, low REAL, close REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS nifty_candles (        -- 5-minute NIFTY 50 spot candles (completed only)
  ts TEXT PRIMARY KEY,
  open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS vix_regimes (          -- one row per evaluated completed candle
  ts TEXT PRIMARY KEY,                            -- candle START time evaluated
  trade_date TEXT NOT NULL,
  vix_now REAL, vix_prev_close REAL, chg_pct REAL,
  ups INTEGER, downs INTEGER, p25 REAL,
  regime TEXT NOT NULL CHECK (regime IN ('M1','M2','M3','NONE','DATA_ERROR')),
  reason TEXT
);

CREATE TABLE IF NOT EXISTS ivni_signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  signal_key TEXT NOT NULL UNIQUE,                -- duplicate prevention: date|model|side|trigger_ts
  trade_date TEXT NOT NULL,
  model TEXT NOT NULL CHECK (model IN ('M1','M2','M3')),
  side TEXT NOT NULL CHECK (side IN ('CE','PE')),
  level REAL NOT NULL, level_kind TEXT NOT NULL,  -- swing / opening_range
  trigger_ts TEXT NOT NULL, confirm_ts TEXT,
  quality REAL,
  status TEXT NOT NULL CHECK (status IN
    ('PENDING','CANCELLED','ACCEPTED','NO_TRADE_QUALITY','BLOCKED_LOCK','BLOCKED_REENTRY',
     'BLOCKED_LIMIT','BLOCKED_SIZE','BLOCKED_DATA','BLOCKED_TIME','BLOCKED_LEVEL_USED','BLOCKED_NO_QUOTE')),
  detail TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_sig_date ON ivni_signals(trade_date);

CREATE TABLE IF NOT EXISTS ivni_option_quotes (   -- option candles used for execution simulation
  ts TEXT NOT NULL, expiry TEXT NOT NULL, strike REAL NOT NULL, cp TEXT NOT NULL CHECK (cp IN ('CE','PE')),
  open REAL, high REAL, low REAL, close REAL, bid REAL, ask REAL, volume REAL,
  source TEXT NOT NULL,                           -- 'REAL' or 'PROXY'
  PRIMARY KEY (ts, expiry, strike, cp, source)
);

CREATE TABLE IF NOT EXISTS ivni_positions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  signal_id INTEGER NOT NULL REFERENCES ivni_signals(id),
  trade_date TEXT NOT NULL, model TEXT NOT NULL, side TEXT NOT NULL,
  expiry TEXT, strike REAL, lot_size INTEGER, lots INTEGER,
  entry_ts TEXT NOT NULL, entry_ref REAL, entry_fill REAL,
  sl REAL, activation REAL, trail_dist REAL, peak REAL,
  idx_invalid REAL,
  status TEXT NOT NULL CHECK (status IN ('ACTIVE_LOCKED','TRAILING_ACTIVE','EXIT_PENDING','CLOSED')),
  lock_flag INTEGER NOT NULL DEFAULT 1 CHECK (lock_flag IN (0,1)),
  source TEXT NOT NULL
);
-- ONE-ACTIVE-TRADE LOCK enforced by the database itself: at most one row can have lock_flag = 1.
CREATE UNIQUE INDEX IF NOT EXISTS uq_one_active_position ON ivni_positions(lock_flag) WHERE lock_flag = 1;

CREATE TABLE IF NOT EXISTS ivni_trades (          -- closed trades
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  position_id INTEGER NOT NULL UNIQUE REFERENCES ivni_positions(id),
  trade_date TEXT NOT NULL, model TEXT NOT NULL, side TEXT NOT NULL,
  entry_ts TEXT, exit_ts TEXT NOT NULL,
  entry_fill REAL, exit_fill REAL, peak REAL, final_stop REAL,
  exit_reason TEXT NOT NULL,
  lots INTEGER, lot_size INTEGER,
  gross REAL, charges REAL, slippage_cost REAL, net REAL,
  trailing_was_active INTEGER, source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ivni_model_results (   -- aggregated per model / split / source
  run_id TEXT NOT NULL, model TEXT NOT NULL, split TEXT NOT NULL, source TEXT NOT NULL,
  signals INTEGER, trades INTEGER, wins INTEGER, win_rate REAL,
  avg_win REAL, avg_loss REAL, expectancy REAL, profit_factor REAL,
  max_drawdown REAL, max_consec_losses INTEGER, net_pnl REAL,
  PRIMARY KEY (run_id, model, split, source)
);

CREATE TABLE IF NOT EXISTS ivni_audit_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL, event TEXT NOT NULL, detail TEXT
);
CREATE TABLE IF NOT EXISTS ivni_gate_log (       -- Central Risk Engine decision per signal, taken ONCE (replay-stable)
  signal_key TEXT PRIMARY KEY, ts TEXT NOT NULL, ok INTEGER NOT NULL, reason TEXT, ctx TEXT
);
INSERT OR IGNORE INTO schema_meta(k,v) VALUES ('schema_version','1.1');
