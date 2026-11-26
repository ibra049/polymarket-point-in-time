"""PROTOCOL_A_v1 §2.4–2.5 and §2.9(ii): entry bets, stored WITHOUT the outcome.

Stage 1 (per trade month): taker fills after §2.2 filters (binary market, maker <> taker, 0<p<1, q>0, event_id
non-null). Resolution status is NOT used to define entries (clarification C1 in RUN_LOG). Taker normalisation: every
taker fill buys token kappa at price c: kappa = prediction_id, c = p if taker_bought; else kappa = negative_token,
c = 1 - p. Per (wallet, event) keep the earliest timestamp in the month; among fills at that timestamp group by kappa,
keep the kappa with largest sum q (tie: smallest kappa string); c = sum(q c)/sum(q).
Stage 2: across months keep the earliest record per (wallet, event) (earliest month wins; months are disjoint).
No column derived from `winner` is read or written.

Usage: BUCKETS=K python entry_bets.py stage1 YYYY-MM [...]   |   python entry_bets.py stage2
"""
import os, sys, time, glob, duckdb, pathlib

D = "data/users_v1.3"
OUT = pathlib.Path("experiment_A/out/entry")
S1 = OUT / "stage1"; S1.mkdir(parents=True, exist_ok=True)
K = int(os.environ.get("BUCKETS", "1"))

con = duckdb.connect()
con.sql("SET threads=" + os.environ.get('THR','6') + "; SET memory_limit='" + os.environ.get('MEM','5GB') + "'; SET preserve_insertion_order=false")
con.sql("SET temp_directory='experiment_A/out/duck_tmp'")
con.sql(f"""CREATE TEMP TABLE binp AS SELECT prediction_id, negative_token, market_id FROM '{D}/predictions.parquet'
            WHERE n_outcomes = 2 AND negative_token IS NOT NULL""")

if sys.argv[1] == "stage1":
    for ym in sys.argv[2:]:
        y, m = ym.split("-")
        for b in range(K):
            dst = S1 / (f"ym={y}{m}.parquet" if K == 1 else f"ym={y}{m}_b{b}of{K}.parquet")
            if dst.exists():
                print("skip", dst); continue
            t = time.time()
            bw = "TRUE" if K == 1 else f"hash(taker_address) % {K} = {b}"
            src = f"{D}/trades/year={y}/month={m}/*/data.parquet"
            tmp = dst.with_suffix(".tmp")
            con.sql(f"""
            COPY (
              WITH f AS (
                SELECT t.taker_address AS wallet, t.event_id, t.timestamp AS ts, t.quantity AS q,
                       CASE WHEN t.taker_bought THEN t.prediction_id ELSE bp.negative_token END AS kappa,
                       CASE WHEN t.taker_bought THEN t.price ELSE 1 - t.price END AS c
                FROM read_parquet('{src}', hive_partitioning=false) t
                JOIN binp bp ON bp.prediction_id = t.prediction_id
                WHERE t.maker_address <> t.taker_address AND t.price > 0 AND t.price < 1 AND t.quantity > 0
                  AND t.event_id IS NOT NULL AND {bw}
              ), first AS (
                SELECT wallet, event_id, min(ts) AS t0 FROM f GROUP BY ALL
              ), g AS (
                SELECT f.wallet, f.event_id, f.ts, f.kappa, sum(f.q) sq, sum(f.q * f.c) / sum(f.q) c
                FROM f JOIN first ON f.wallet = first.wallet AND f.event_id = first.event_id AND f.ts = first.t0
                GROUP BY ALL
              )
              SELECT wallet, event_id, ts, kappa, sq, c FROM g
              QUALIFY row_number() OVER (PARTITION BY wallet, event_id ORDER BY sq DESC, kappa ASC) = 1
            ) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)""")
            tmp.rename(dst)
            n = con.sql(f"SELECT count(*) FROM '{dst}'").fetchall()[0][0]
            print("stage1", ym, b, n, f"{time.time()-t:.0f}s", dst.stat().st_size // 2**20, "MB", flush=True)

elif sys.argv[1] == "stage2":
    files = sorted(glob.glob(str(S1 / "ym=*.parquet")))
    KB = 8
    for b in range(KB):
        dst = OUT / f"entry_b{b}of{KB}.parquet"
        if dst.exists():
            print("skip", dst); continue
        t = time.time()
        tmp = dst.with_suffix(".tmp")
        con.sql(f"""
        COPY (
          SELECT e.wallet, e.event_id, e.ts, e.kappa, e.sq, e.c, bp.market_id
          FROM read_parquet({files!r}) e JOIN binp bp ON bp.prediction_id = e.kappa
          WHERE hash(e.wallet) % {KB} = {b}
          QUALIFY row_number() OVER (PARTITION BY e.wallet, e.event_id ORDER BY e.ts ASC, e.sq DESC, e.kappa ASC) = 1
        ) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)""")
        tmp.rename(dst)
        n = con.sql(f"SELECT count(*) FROM '{dst}'").fetchall()[0][0]
        print("stage2", b, n, f"{time.time()-t:.0f}s", flush=True)
