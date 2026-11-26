"""PROTOCOL_A_v1 §2.9(i): wallet x market fill-side P&L sums, both sides, trade months <= 2025-12 ONLY.

Reads the dataset in place (read-only). One parquet per trade month (optionally split in wallet-hash buckets).
Filters (§2.2): binary markets (predictions.n_outcomes = 2, negative_token non-null), maker <> taker,
0 < price < 1, quantity > 0, event_id non-null, token winner non-null. The 'exactly one winner per market'
resolution rule is applied at analysis time from predictions.parquet.
Fill-side P&L (§2.3): taker y = d*q*(w - p), d = +1 if taker_bought else -1; maker gets -y. Gross of fees.
Hygiene (§4): refuses any month >= 2026-01.

Usage: BUCKETS=K python agg_wallet_market.py YYYY-MM [...]
"""
import os, sys, time, duckdb, pathlib

D = "data/users_v1.3"
OUT = pathlib.Path("experiment_A/out/agg")
OUT.mkdir(parents=True, exist_ok=True)
K = int(os.environ.get("BUCKETS", "1"))

con = duckdb.connect()
con.sql("SET threads=" + os.environ.get('THR','6') + "; SET memory_limit='" + os.environ.get('MEM','5GB') + "'; SET preserve_insertion_order=false")
con.sql("SET temp_directory='experiment_A/out/duck_tmp'")
con.sql(f"""CREATE TEMP TABLE binp AS SELECT prediction_id FROM '{D}/predictions.parquet'
            WHERE n_outcomes = 2 AND negative_token IS NOT NULL""")

for ym in sys.argv[1:]:
    y, m = ym.split("-")
    assert (int(y), int(m)) <= (2025, 12), f"hygiene: {ym} is a holdout month"
    for b in range(K):
        dst = OUT / (f"ym={y}{m}.parquet" if K == 1 else f"ym={y}{m}_b{b}of{K}.parquet")
        if dst.exists():
            print("skip", dst); continue
        t = time.time()
        bucket_where = "TRUE" if K == 1 else f"hash(s.wallet) % {K} = {b}"
        src = f"{D}/trades/year={y}/month={m}/*/data.parquet"
        tmp = dst.with_suffix(".tmp")
        con.sql(f"""
        COPY (
          WITH f AS (
            SELECT market_id, event_id, timestamp, price, quantity, winner, maker_address, taker_address,
                   CASE WHEN taker_bought THEN 1 ELSE -1 END AS dt
            FROM read_parquet('{src}', hive_partitioning=false)
            WHERE winner IS NOT NULL AND maker_address <> taker_address AND price > 0 AND price < 1
              AND quantity > 0 AND event_id IS NOT NULL
              AND prediction_id IN (SELECT prediction_id FROM binp)
          ), s AS (
            SELECT taker_address AS wallet, 0 AS is_maker, dt AS d, * EXCLUDE (maker_address, taker_address, dt) FROM f
            UNION ALL
            SELECT maker_address AS wallet, 1 AS is_maker, -dt AS d, * EXCLUDE (maker_address, taker_address, dt) FROM f
          )
          SELECT s.wallet, s.market_id, any_value(s.event_id) event_id,
                 count(*) n_fills, sum(is_maker) n_maker_fills,
                 sum(d * quantity * (winner::INT - price)) pnl,
                 sum(power(quantity * (winner::INT - price), 2)) sum_y2_fill,
                 min(timestamp) first_ts
          FROM s WHERE {bucket_where}
          GROUP BY s.wallet, s.market_id
        ) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)""")
        tmp.rename(dst)
        n = con.sql(f"SELECT count(*) FROM '{dst}'").fetchall()[0][0]
        print(ym, b, n, f"{time.time()-t:.0f}s", dst.stat().st_size // 2**20, "MB", flush=True)
