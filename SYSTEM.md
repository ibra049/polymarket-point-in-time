# The PolySignal system

The paper in this repository is the public output of a larger project: **PolySignal**, a read-only research system
for Polymarket that I designed and ran from August 2026. This page describes what that system was, how it was
operated, and how a small "lab" of AI coding agents worked inside it.

The system's own repository stays private because it holds deployment and operations configuration. The numbers
below come from its dated records (commits, audits and operations logs) and are labeled with their dates. PolySignal
never held a wallet, placed an order or traded.

## At a glance

| | |
|---|---|
| **Market catalogue** | Every six hours, the full list of listed markets, with each version of a market's text stored under a content hash. 43 complete runs from Aug 22 to Sep 5, 2026, each covering 63,824–108,209 markets; about 3.5 million catalogue observations. |
| **Order books** | Snapshots of the top five levels, depth and fees, plus a Rust client that recorded the live order-book stream (2,385 recording files, about 4.5 GB). |
| **Storage** | A 19.8 GB main SQLite database, a content-addressed payload store and historical shards, with integrity checks and checksummed archives. |
| **Codebase** | About 29,000 lines of Python and a Rust streaming client; 344 automated tests (339 Python, 5 Rust) running offline in CI. |
| **Development record** | 282 commits and 64 merged pull requests from Aug 21 to Nov 28, 2026, with a written decision log and dated operations records. |
| **Forecasting pilot** | Language models priced live markets from frozen prompts and dated evidence bundles, behind budget and execution gates. It made 38 forecasts on 7 events, which is too few to evaluate. |
| **Agent lab** | A sandboxed runner that started AI research sessions every two hours under token budgets, with pause and resume from my phone. |

## Architecture

```mermaid
flowchart LR
  subgraph Collect["Collection (read-only)"]
    A[Catalogue discovery<br/>every 6 h]
    B[Order-book and fee<br/>snapshots]
    C[Live order-book stream<br/>Rust client]
  end
  subgraph Store["Storage"]
    D[(SQLite database)]
    E[(Content-addressed<br/>payload store)]
    F[(Stream archives)]
  end
  subgraph Research["Research"]
    G[Frozen protocols<br/>and analyses]
    H[LLM forecasting pilot<br/>with gates]
  end
  subgraph Ops["Operations"]
    I[Nightly offsite backups<br/>and restore tests]
    J[Disk guard and alerts]
  end
  A --> D
  A --> E
  B --> D
  C --> F
  D --> G
  E --> G
  D --> H
  D -.-> I
  F -.-> I
  J -.-> Collect
```

## Failure and recovery

In September 2026 the system failed for real, and the recovery became part of the research.

| Date (2026) | What happened |
|---|---|
| Sep 6 | The disk filled and collection stopped. An audit later found the cause: the catalogue was recording the whole market universe every six hours, not just the small forecasting set. |
| Sep 18–19 | Read-only audit of production; the local baseline was hardened (explicit retries and budgets, backup consistency, deterministic demo, offline test suite and CI). |
| Sep 20–22 | Data moved to new storage while the originals stayed frozen. SQLite integrity checks passed, and a 26 GB recovery archive matched its frozen manifest file by file (size and SHA-256). The first offsite backup attempt failed on quota and was treated as a failure, not worked around. |
| Sep 22–24 | Backup monitoring made fail-closed; a one-minute disk guard with an 80% ceiling and alerts; collection capacity measured from physical bytes (about 16 MB per market-year), giving a planning cap of 1,500 detailed markets. |
| Sep 28 | A complete, independent restore from a fresh encrypted offsite backup passed: SQLite integrity, full table counts and byte checks of 3.8 million catalogue blobs. |
| Sep 28 – Oct 6 | Five 24-hour validation windows failed, each for a different reason (a deployed file that did not match the repository, an OS update restarting a running backup, a database lock during backup, and others). Each cause was fixed and covered by a test before the next window. |
| Oct 7 | The restart gate passed its exact 24-hour audit: four scheduled collection cycles and a real nightly offsite backup, with every disk-guard sample under the ceiling. |

The lesson I took from it: backups, restore tests, monitoring and capacity budgets are part of research, because a
dataset you cannot recover is a result you cannot check.

## How the AI-agent lab worked

I set the research questions, approved every decision rule and made the go and no-go calls. AI coding agents
(Claude, from Anthropic, and Codex, from OpenAI) wrote most of the code under my direction, and I used them in
separate roles so that each could check the other.

- **Builder and checker.** One model built an analysis and the other reviewed it; whoever built a study did not
  interpret its result. The merge rule was CI passing plus the other model's approval.
- **Rules first.** Each test had a written protocol, frozen and checksummed before the data it judges was read.
- **Independent recomputation.** For the headline results, the second model re-implemented the analysis from the
  written protocol alone, without seeing the first implementation. In experiment A this caught a real date-boundary
  bug in the first implementation, which was fixed, disclosed, and followed by one permitted rerun
  (`experiment_A/RUN_LOG.md`).
- **Scheduled, sandboxed sessions.** A separate runner started a research session every two hours: one model did
  at most one work step and could queue one step for the other. The runner had no production access, no wallet and
  no backup credentials, ran under daily token budgets, and could be paused or resumed by a comment from my phone.
- **What I learned about process.** The checks caught real errors, but over time the governance grew heavier than
  the research it protected. In November 2026 I cut it back to what earned its cost: timestamped records before
  outcomes, independent recomputation for headline numbers, and kept failures.

## What it fed into the paper

- The order-book capture behind two of the null results in `negative_results/`.
- The working rules used throughout this repository: frozen protocols, independent recomputation, kept failures.
- The paper's case for recording market terms as they happen (Section "Recording terms as they happen" and the
  appendix "The data system" in `note_v2/paper_v2.pdf`).

## Limits

- PolySignal was a research system. It never traded, and no profitable edge was established.
- The forecasting pilot is too small to say anything about forecasting skill.
- The repository history starts on Aug 21, 2026; earlier work is not reconstructed here.
