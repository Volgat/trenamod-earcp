# EARCP Chess Orchestrator

This project compares a multi-agent orchestration strategy (EARCP) against a strong single-model opponent in a chess environment. It logs rich metrics for offline analysis and supports optional Stockfish-based evaluation.

## Objectives

- Win rate, draw rate, loss rate, average score, estimated ELO
- Performance vs strong model, vs Stockfish, vs baseline
- Architecture comparison: single model, naive vote, fixed-weight vote, EARCP
- Move quality: centipawn evaluation, ACPL, blunders, mistakes, top-1/top-3
- Multi-agent dynamics: consensus, disagreement, entropy, selection frequency
- Robustness: API failures, empty responses, illegal moves, recovery rate
- Latency: average, std-dev, min/max, per-agent timing
- Cost: tokens and API cost placeholders for later analysis

## Quick Start

Backend:

```bash
cd chess_demo/backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Frontend:

```bash
cd chess_demo/frontend
npm install
npm run dev -- --host 0.0.0.0 --port 5173 --strictPort
```

Open:

```
http://localhost:5173/
```

## Configuration

Environment variables:

- STOCKFISH_PATH: absolute path to a Stockfish binary (optional)
- HUGGINGFACE_TOKEN and other provider keys as needed

Reset with orchestration mode:

```
POST /reset?num_experts=3&mode=earcp
```

Available modes for Team B:

- earcp
- fixed_weight
- majority
- single

## Metrics Logging

All metrics are stored under:

```
chess_demo/backend/metrics_data/
```

Files:

- moves.jsonl
- moves.csv
- games.jsonl
- games.csv

If STOCKFISH_PATH is set, per-move centipawn metrics and ACPL are populated. Without it, these fields remain null for later analysis.

## Minimum Credible Baseline

- Win rate over 100 games
- Average ACPL
- Blunder rate
- Model-only vs EARCP comparison
- 95% confidence interval

## Usage

1. Start backend and frontend.
2. Use Auto-Play or Manual Move to generate games.
3. Analyze logs in metrics_data using Python/R or notebooks.

## Screenshots

![Board View](docs/screenshots/board.png)
![Metrics View](docs/screenshots/metrics.png)
![Mobile View](docs/screenshots/mobile.png)

## GitHub Publishing

Initialize the repository:

```bash
cd chess_demo
git init
git add .
git status
```

Create a GitHub repository, then set the remote and push:

```bash
git remote add origin https://github.com/<your-username>/<your-repo>.git
git commit -m "Initial release"
git branch -M main
git push -u origin main
```
