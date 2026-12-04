---
paths:
  - 'packages/routing/bench/**'
  - 'scripts/gtfs/**'
  - 'scripts/speed/**'
---

# Benchmarks on the real data

Benchmarks live in `packages/routing/bench/`:

- `suite.ts`: the route quality suite with its targets; `--gtfs` replays rides against the raw feed, `--vbb` asks VBB, `--ci` is the speed job's sample.
- `speed.ts`: the speed job's probe.
- `providers.ts`: the trip on tap against VBB's planner and Transitous for random trips, answers cached.
- `goal.ts`: map to a Ziel leaving at a time.
- `swap.ts`: same trip from both ends.
- `chains.ts`: the walk on the junction graph against a main checkout, every cell, on foot and by bike (S044).

Benches of finished tasks are in git history.

## Data

- The release downloads are public: if `fetch-data` gets a 401, run it without `GITHUB_TOKEN`/`GH_TOKEN`.
- The GTFS feed is the release `gtfs-latest`: `pnpm gtfs:fetch` unpacks it into `data/gtfs` (for `suite.ts --gtfs data/gtfs`), and `pnpm build-timetable --gtfs data/gtfs --out <dir>` builds all hourly files in about 30 s.

## Route quality measurements (decisions 0016, 0017)

They need data that is not in git, so a new machine makes it again: the raw GTFS feed (above), `work/suite-*` outputs (`bench/suite.ts`), and the planners' answers in `packages/routing/.data/providers/` (asking VBB again takes about 15 min per 1,000 trips; Transitous and VBB need network access).
