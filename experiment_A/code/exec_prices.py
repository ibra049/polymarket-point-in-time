"""PROTOCOL_A_v1 §5: evaluation entry bets of all eligible wallets + executable price after lag. OUTCOME-BLIND.

Evaluation bets: valid entry bets (0.05 <= c <= 0.95, clarification C2) of eligible wallets, entry in the fold's
evaluation window, kappa's market expiration_time <= X.
Long-kappa print: taker-normalised fill (same §2.2 filters) with normalised token = kappa and notional q*c >= $5.
p' = highest normalised price at the first print timestamp in [t+L, t+L+60min]. No winner column is read.

Usage: python exec_prices.py fold1|holdout
Output: expA/out/<fold>/evalbets_exec.parquet
"""
import sys, pathlib, datetime as dt, duckdb, time

FOLD = sys.argv[1]
W0, W1, X = {"fold1": ("2025-07-01", "2025-12-31", "2026-01-07"),
             "holdout": ("2026-01-01", "2026-03-15", "2026-03-22"),
             "holdout_r1": ("2026-01-01", "2026-03-15", "2026-03-22")}[FOLD]
D = "data/users_v1.3"
E = "experiment_A/out/entry"
OUT = pathlib.Path(f"experiment_A/out/{FOLD}")
LAGS = {"l1m": 60, "l1h": 3600, "l1d": 86400}

con = duckdb.connect()
con.sql("SET threads=4; SET memory_limit='3GB'; SET preserve_insertion_order=false")
con.sql("SET temp_directory='experiment_A/out/duck_tmp'")
con.sql(f"""CREATE TEMP TABLE binp AS SELECT prediction_id, negative_token FROM '{D}/predictions.parquet'
            WHERE n_outcomes = 2 AND negative_token IS NOT NULL""")
con.sql(f"""CREATE TEMP TABLE ev AS
  SELECT e.wallet, e.event_id, e.ts, e.kappa, e.c, CAST(e.market_id AS VARCHAR) market_id, m.category
  FROM read_parquet('{E}/entry_b*of8.parquet') e
  JOIN (SELECT wallet FROM '{OUT}/wallets.parquet') w USING (wallet)
  JOIN (SELECT CAST(market_id AS VARCHAR) market_id, expiration_time, category FROM '{D}/markets.parquet') m
       ON m.market_id = CAST(e.market_id AS VARCHAR)
  WHERE e.ts >= TIMESTAMPTZ '{W0} 00:00:00+00' AND e.ts <= TIMESTAMPTZ '{W1} 23:59:59+00'
    AND m.expiration_time <= TIMESTAMPTZ '{X} 23:59:59+00' AND e.c >= 0.05 AND e.c <= 0.95""")
print("eval bets", con.sql("SELECT count(*) FROM ev").fetchall()[0][0], flush=True)

parts = []
d = dt.date.fromisoformat(W0); dend = dt.date.fromisoformat(W1)
tmpdir = OUT / "exec_days"; tmpdir.mkdir(exist_ok=True)
while d <= dend:
    dst = tmpdir / f"{d}.parquet"
    if not dst.exists():
        t = time.time()
        days = [d + dt.timedelta(k) for k in range(3)]
        srcs = [f"{D}/trades/year={x.year}/month={x.month:02d}/day={x.day:02d}/data.parquet" for x in days
                if pathlib.Path(f"{D}/trades/year={x.year}/month={x.month:02d}/day={x.day:02d}/data.parquet").exists()]
        con.sql(f"""CREATE OR REPLACE TEMP TABLE pr AS
          SELECT kappa, ts, max(c) c FROM (
            SELECT CASE WHEN t.taker_bought THEN t.prediction_id ELSE bp.negative_token END kappa, t.timestamp ts,
                   CASE WHEN t.taker_bought THEN t.price ELSE 1 - t.price END c, t.quantity q
            FROM read_parquet({srcs!r}, hive_partitioning=false) t JOIN binp bp ON bp.prediction_id = t.prediction_id
            WHERE t.maker_address <> t.taker_address AND t.price > 0 AND t.price < 1 AND t.quantity > 0
              AND t.event_id IS NOT NULL)
          WHERE q * c >= 5 GROUP BY kappa, ts""")
        con.sql(f"""CREATE OR REPLACE TEMP TABLE b AS SELECT * FROM ev
                    WHERE ts >= TIMESTAMPTZ '{d} 00:00:00+00' AND ts < TIMESTAMPTZ '{d + dt.timedelta(1)} 00:00:00+00'""")
        sel = ["b.*"]
        joins = ""
        for k, (lag, sec) in enumerate(LAGS.items()):
            joins += f"""
          ASOF LEFT JOIN pr p{k} ON p{k}.kappa = b.kappa AND p{k}.ts >= b.ts + INTERVAL {sec} SECOND"""
            sel += [f"CASE WHEN p{k}.ts <= b.ts + INTERVAL {sec + 3600} SECOND THEN p{k}.c END AS p_{lag}",
                    f"CASE WHEN p{k}.ts <= b.ts + INTERVAL {sec + 3600} SECOND THEN p{k}.ts END AS ts_{lag}"]
        con.sql(f"COPY (SELECT {', '.join(sel)} FROM b {joins}) TO '{dst}' (FORMAT parquet)")
        print(d, con.sql("SELECT count(*) FROM b").fetchall()[0][0], f"{time.time()-t:.0f}s", flush=True)
    d += dt.timedelta(1)
con.sql(f"COPY (SELECT * FROM read_parquet('{tmpdir}/*.parquet')) TO '{OUT}/evalbets_exec.parquet' (FORMAT parquet)")
print("done", con.sql(f"SELECT count(*) FROM '{OUT}/evalbets_exec.parquet'").fetchall()[0][0])
