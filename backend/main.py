
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import chess
import chess.engine
import asyncio
import json
import csv
import uuid
import math
import time
from datetime import datetime
from typing import List, Dict, Any, Optional
import os
import sys

# Ensure backend and earcp are in path
sys.path.append(os.path.dirname(__file__))
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from earcp_chess import EARCPChessOrchestrator, TeamA

app = FastAPI()

# Enable CORS for frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # For demo, allow all
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def now_iso():
    return datetime.utcnow().isoformat()

class MetricsRecorder:
    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        os.makedirs(base_dir, exist_ok=True)
        self.moves_jsonl = os.path.join(base_dir, "moves.jsonl")
        self.games_jsonl = os.path.join(base_dir, "games.jsonl")
        self.moves_csv = os.path.join(base_dir, "moves.csv")
        self.games_csv = os.path.join(base_dir, "games.csv")
        self.engine = None
        self.engine_failed = False

    def _append_jsonl(self, path: str, data: Dict[str, Any]):
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")

    def _append_csv(self, path: str, fieldnames: List[str], row: Dict[str, Any]):
        exists = os.path.exists(path)
        with open(path, "a", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            if not exists:
                writer.writeheader()
            writer.writerow(row)

    def _get_engine(self):
        if self.engine:
            return self.engine
        if self.engine_failed:
            return None
        path = os.getenv("STOCKFISH_PATH")
        if not path:
            self.engine_failed = True
            return None
        try:
            self.engine = chess.engine.SimpleEngine.popen_uci(path)
            return self.engine
        except Exception:
            self.engine_failed = True
            return None

    def analyze_move(self, board_before: chess.Board, move_uci: str):
        engine = self._get_engine()
        if not engine:
            return None
        try:
            limit = chess.engine.Limit(depth=12)
            analysis = engine.analyse(board_before, limit, multipv=3)
            if not isinstance(analysis, list):
                analysis = [analysis]
            mover = board_before.turn
            best = analysis[0]
            best_move = best["pv"][0] if "pv" in best and best["pv"] else None
            best_score = best["score"].pov(mover).score(mate_score=100000) if "score" in best else None
            top_moves = []
            for item in analysis:
                if "pv" in item and item["pv"]:
                    top_moves.append(item["pv"][0])
            move = chess.Move.from_uci(move_uci) if move_uci else None
            if move is None:
                return None
            board_after = board_before.copy(stack=False)
            board_after.push(move)
            chosen_analysis = engine.analyse(board_after, limit)
            chosen_score = chosen_analysis["score"].pov(mover).score(mate_score=100000) if "score" in chosen_analysis else None
            cp_loss = None
            if best_score is not None and chosen_score is not None:
                cp_loss = best_score - chosen_score
            return {
                "best_move": best_move.uci() if best_move else None,
                "best_score_cp": best_score,
                "chosen_score_cp": chosen_score,
                "cp_loss": cp_loss,
                "top_moves": [m.uci() for m in top_moves],
                "top1": bool(best_move and move == best_move),
                "top3": bool(move in top_moves)
            }
        except Exception:
            return None

    def record_move(self, record: Dict[str, Any]):
        self._append_jsonl(self.moves_jsonl, record)
        fieldnames = [
            "timestamp","game_id","move_number","ply","team","move_uci","is_legal","is_correction",
            "result","num_experts","mode","architecture","consensus_rate","disagreement_total",
            "entropy","weights","vote_weights","coherence","expert_moves","expert_fallback_rate",
            "api_failures","empty_responses","illegal_moves","selected_agent","reflection_time_sec",
            "latency_ms","agent_latencies","stockfish_best_cp","stockfish_move_cp","cp_loss",
            "top1","top3","acpl"
        ]
        row = {k: record.get(k) for k in fieldnames}
        self._append_csv(self.moves_csv, fieldnames, row)

    def record_game(self, record: Dict[str, Any]):
        self._append_jsonl(self.games_jsonl, record)
        fieldnames = [
            "timestamp","game_id","start_ts","end_ts","total_moves","result","team_b_score",
            "team_a_score","num_experts","mode","architecture","win_rate","draw_rate","loss_rate",
            "elo_estimated","avg_score","avg_reflection_time","reflection_time_std","reflection_time_min",
            "reflection_time_max","consensus_rate_avg","entropy_avg","api_failure_rate","empty_response_rate",
            "illegal_move_rate","acpl","blunder_rate","mistake_rate","top1_rate","top3_rate",
            "selection_counts","weights_delta_avg","weights_delta_max"
        ]
        row = {k: record.get(k) for k in fieldnames}
        self._append_csv(self.games_csv, fieldnames, row)

    def close(self):
        if self.engine:
            try:
                self.engine.quit()
            except Exception:
                pass

class GameSession:
    def __init__(self):
        self.metrics = MetricsRecorder(os.path.join(os.path.dirname(__file__), "metrics_data"))
        self.team_a = TeamA()
        self._start_new_game(num_experts=3, mode="earcp")

    def _start_new_game(self, num_experts: int, mode: str):
        self.board = chess.Board()
        self.orchestrator = EARCPChessOrchestrator(num_experts=num_experts, mode=mode)
        self.game_over = False
        self.history = []
        self.stats = {
            "errors_detected": 0,
            "corrections": 0,
            "avg_reflection_time": 0,
            "total_moves": 0
        }
        self.last_diagnostics = {}
        self.team_b_turn = True
        self.game_id = str(uuid.uuid4())
        self.game_start_ts = time.time()
        self.config = {"num_experts": num_experts, "mode": mode}
        self.team_b_architecture = mode
        self.api_failures = 0
        self.empty_responses = 0
        self.illegal_moves = 0
        self.consensus_rates = []
        self.entropy_values = []
        self.move_times = []
        self.agent_latencies = {}
        self.cp_losses = []
        self.blunders = 0
        self.mistakes = 0
        self.top1_hits = 0
        self.top3_hits = 0
        self.weights_deltas = []
        self.last_weights = None
        self.selection_counts = {}
        self.moves_logged = 0

    def reset(self, num_experts: int, mode: str):
        if self.history:
            self.finalize_game()
        self._start_new_game(num_experts=num_experts, mode=mode)

    def finalize_game(self):
        end_ts = time.time()
        total_moves = len(self.history)
        result = self.board.result() if self.board.is_game_over() else None
        team_b_score = 0.0
        team_a_score = 0.0
        if result == "1-0":
            team_b_score = 1.0
        elif result == "0-1":
            team_a_score = 1.0
        elif result == "1/2-1/2":
            team_b_score = 0.5
            team_a_score = 0.5
        win_rate = 1.0 if result == "1-0" else 0.0
        draw_rate = 1.0 if result == "1/2-1/2" else 0.0
        loss_rate = 1.0 if result == "0-1" else 0.0
        avg_score = team_b_score
        times = self.move_times
        avg_time = sum(times) / len(times) if times else 0.0
        variance = sum((t - avg_time) ** 2 for t in times) / len(times) if times else 0.0
        std_time = math.sqrt(variance) if times else 0.0
        min_time = min(times) if times else 0.0
        max_time = max(times) if times else 0.0
        consensus_avg = sum(self.consensus_rates) / len(self.consensus_rates) if self.consensus_rates else 0.0
        entropy_avg = sum(self.entropy_values) / len(self.entropy_values) if self.entropy_values else 0.0
        total_calls = self.moves_logged
        api_failure_rate = self.api_failures / total_calls if total_calls else 0.0
        empty_response_rate = self.empty_responses / total_calls if total_calls else 0.0
        illegal_move_rate = self.illegal_moves / total_calls if total_calls else 0.0
        acpl = sum(self.cp_losses) / len(self.cp_losses) if self.cp_losses else None
        blunder_rate = self.blunders / len(self.cp_losses) if self.cp_losses else None
        mistake_rate = self.mistakes / len(self.cp_losses) if self.cp_losses else None
        top1_rate = self.top1_hits / len(self.cp_losses) if self.cp_losses else None
        top3_rate = self.top3_hits / len(self.cp_losses) if self.cp_losses else None
        weights_delta_avg = sum(self.weights_deltas) / len(self.weights_deltas) if self.weights_deltas else 0.0
        weights_delta_max = max(self.weights_deltas) if self.weights_deltas else 0.0
        record = {
            "timestamp": now_iso(),
            "game_id": self.game_id,
            "start_ts": self.game_start_ts,
            "end_ts": end_ts,
            "total_moves": total_moves,
            "result": result,
            "team_b_score": team_b_score,
            "team_a_score": team_a_score,
            "num_experts": self.config.get("num_experts"),
            "mode": self.config.get("mode"),
            "architecture": self.team_b_architecture,
            "win_rate": win_rate,
            "draw_rate": draw_rate,
            "loss_rate": loss_rate,
            "elo_estimated": None,
            "avg_score": avg_score,
            "avg_reflection_time": avg_time,
            "reflection_time_std": std_time,
            "reflection_time_min": min_time,
            "reflection_time_max": max_time,
            "consensus_rate_avg": consensus_avg,
            "entropy_avg": entropy_avg,
            "api_failure_rate": api_failure_rate,
            "empty_response_rate": empty_response_rate,
            "illegal_move_rate": illegal_move_rate,
            "acpl": acpl,
            "blunder_rate": blunder_rate,
            "mistake_rate": mistake_rate,
            "top1_rate": top1_rate,
            "top3_rate": top3_rate,
            "selection_counts": json.dumps(self.selection_counts, ensure_ascii=False),
            "weights_delta_avg": weights_delta_avg,
            "weights_delta_max": weights_delta_max
        }
        self.metrics.record_game(record)

    def get_state(self):
        return {
            "fen": self.board.fen(),
            "is_game_over": self.board.is_game_over(),
            "result": self.board.result() if self.board.is_game_over() else None,
            "turn": "white" if self.board.turn == chess.WHITE else "black",
            "history": self.history,
            "stats": self.stats,
            "diagnostics": self.last_diagnostics
        }

game_session = GameSession()

# WebSocket Manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: str):
        for connection in self.active_connections:
            await connection.send_text(message)

manager = ConnectionManager()

@app.on_event("shutdown")
async def shutdown_event():
    game_session.metrics.close()

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    # Send initial state
    await websocket.send_text(json.dumps(game_session.get_state()))
    try:
        while True:
            data = await websocket.receive_text()
            # Handle client messages if needed
    except WebSocketDisconnect:
        manager.disconnect(websocket)

@app.post("/reset")
async def reset_game(num_experts: int = 3, mode: str = "earcp"):
    game_session.reset(num_experts=num_experts, mode=mode)
    state = game_session.get_state()
    await manager.broadcast(json.dumps(state))
    return state

@app.post("/move")
async def make_move():
    if game_session.board.is_game_over():
        raise HTTPException(status_code=400, detail="Game is over")

    board = game_session.board
    board_before = board.copy(stack=False)
    start_time = time.time()
    
    # Check whose turn it is
    if board.turn == chess.WHITE: # Team B (EARCP)
        result = game_session.orchestrator.get_move(board)
        move_uci = result["final_move"]
        move = chess.Move.from_uci(move_uci)
        is_legal = move in board.legal_moves
        if not is_legal:
            move = next(iter(board.legal_moves))
            move_uci = move.uci()
        
        # Performance calculation
        reflection_time = time.time() - start_time
        game_session.stats["total_moves"] += 1
        game_session.stats["avg_reflection_time"] = (game_session.stats["avg_reflection_time"] * (game_session.stats["total_moves"]-1) + reflection_time) / game_session.stats["total_moves"]

        # Detect corrections and errors
        errors_in_turn = 0
        for expert_name, expert_move in result["expert_moves"].items():
            try:
                m = chess.Move.from_uci(expert_move)
                if m not in board.legal_moves:
                    errors_in_turn += 1
            except:
                errors_in_turn += 1
        expert_details = result.get("expert_details", {})
        api_failures = sum(1 for d in expert_details.values() if d.get("is_fallback"))
        empty_responses = sum(1 for name in result["expert_reasoning"] if not result["expert_reasoning"][name])
        illegal_moves = errors_in_turn + (0 if is_legal else 1)
        game_session.stats["errors_detected"] += errors_in_turn
        is_correction = errors_in_turn > 0

        # Store diagnostics for UI
        game_session.last_diagnostics = {
            "team": "Team B (EARCP)",
            "expert_moves": result["expert_moves"],
            "expert_reasoning": result["expert_reasoning"],
            "weights": result["weights"],
            "coherence": result["coherence"],
            "move": move_uci,
            "is_correction": is_correction,
            "reflection_time": reflection_time
        }
        
        # Add to history with metadata
        game_session.history.append({
            "move": move_uci,
            "team": "Team B",
            "status": "accepted",
            "is_correction": is_correction
        })
        expert_moves = result["expert_moves"]
        move_counts = {}
        for mv in expert_moves.values():
            move_counts[mv] = move_counts.get(mv, 0) + 1
        n = len(expert_moves)
        max_count = max(move_counts.values()) if move_counts else 0
        consensus_rate = max_count / n if n else 0.0
        disagreement_total = 1.0 if max_count == 1 and n > 1 else 0.0
        entropy = 0.0
        for count in move_counts.values():
            p = count / n
            entropy -= p * math.log2(p)
        selected_agent = None
        selected_index = None
        vote_weights = result.get("vote_weights", result.get("weights", []))
        for i, name in enumerate(expert_moves.keys()):
            if expert_moves[name] == move_uci:
                if selected_agent is None:
                    selected_agent = name
                    selected_index = i
                else:
                    if i < len(vote_weights) and selected_index is not None and vote_weights[i] > vote_weights[selected_index]:
                        selected_agent = name
                        selected_index = i
        if selected_agent:
            game_session.selection_counts[selected_agent] = game_session.selection_counts.get(selected_agent, 0) + 1
        game_session.api_failures += api_failures
        game_session.empty_responses += empty_responses
        game_session.illegal_moves += illegal_moves
        game_session.consensus_rates.append(consensus_rate)
        game_session.entropy_values.append(entropy)
        game_session.move_times.append(reflection_time)
        game_session.moves_logged += 1
        current_weights = result.get("weights", [])
        if game_session.last_weights and len(current_weights) == len(game_session.last_weights):
            delta = sum(abs(current_weights[i] - game_session.last_weights[i]) for i in range(len(current_weights)))
            game_session.weights_deltas.append(delta)
        game_session.last_weights = current_weights
        analysis = game_session.metrics.analyze_move(board_before, move_uci)
        cp_loss = analysis["cp_loss"] if analysis else None
        if cp_loss is not None:
            game_session.cp_losses.append(cp_loss)
            if cp_loss > 200:
                game_session.blunders += 1
            if cp_loss > 100:
                game_session.mistakes += 1
            if analysis.get("top1"):
                game_session.top1_hits += 1
            if analysis.get("top3"):
                game_session.top3_hits += 1
        agent_latencies = {name: expert_details[name].get("latency_ms") for name in expert_details}
        record = {
            "timestamp": now_iso(),
            "game_id": game_session.game_id,
            "move_number": len(game_session.history),
            "ply": board.fullmove_number,
            "team": "Team B",
            "move_uci": move_uci,
            "is_legal": is_legal,
            "is_correction": is_correction,
            "result": None,
            "num_experts": n,
            "mode": result.get("mode", game_session.config.get("mode")),
            "architecture": game_session.team_b_architecture,
            "consensus_rate": consensus_rate,
            "disagreement_total": disagreement_total,
            "entropy": entropy,
            "weights": json.dumps(result.get("weights", [])),
            "vote_weights": json.dumps(vote_weights),
            "coherence": json.dumps(result.get("coherence", [])),
            "expert_moves": json.dumps(expert_moves),
            "expert_fallback_rate": api_failures / n if n else 0.0,
            "api_failures": api_failures,
            "empty_responses": empty_responses,
            "illegal_moves": illegal_moves,
            "selected_agent": selected_agent,
            "reflection_time_sec": reflection_time,
            "latency_ms": reflection_time * 1000.0,
            "agent_latencies": json.dumps(agent_latencies),
            "stockfish_best_cp": analysis["best_score_cp"] if analysis else None,
            "stockfish_move_cp": analysis["chosen_score_cp"] if analysis else None,
            "cp_loss": cp_loss,
            "top1": analysis["top1"] if analysis else None,
            "top3": analysis["top3"] if analysis else None,
            "acpl": None
        }
        game_session.metrics.record_move(record)
    else: # Team A (Strong)
        result = game_session.team_a.get_move(board)
        move_uci = result["move"]
        move = chess.Move.from_uci(move_uci)
        is_legal = move in board.legal_moves
        if not is_legal:
            move = next(iter(board.legal_moves))
            move_uci = move.uci()
        
        game_session.last_diagnostics = {
            "team": "Team A (Strong)",
            "expert": result["expert"],
            "reasoning": result["reasoning"],
            "move": move_uci
        }
        
        game_session.history.append({
            "move": move_uci,
            "team": "Team A",
            "status": "accepted",
            "is_correction": False,
            "expert": result["expert"]
        })
        api_failures = 1 if result.get("is_fallback") else 0
        empty_responses = 1 if not result.get("reasoning") else 0
        illegal_moves = 0 if is_legal else 1
        game_session.api_failures += api_failures
        game_session.empty_responses += empty_responses
        game_session.illegal_moves += illegal_moves
        game_session.move_times.append(time.time() - start_time)
        game_session.moves_logged += 1
        analysis = game_session.metrics.analyze_move(board_before, move_uci)
        cp_loss = analysis["cp_loss"] if analysis else None
        if cp_loss is not None:
            game_session.cp_losses.append(cp_loss)
            if cp_loss > 200:
                game_session.blunders += 1
            if cp_loss > 100:
                game_session.mistakes += 1
            if analysis.get("top1"):
                game_session.top1_hits += 1
            if analysis.get("top3"):
                game_session.top3_hits += 1
        record = {
            "timestamp": now_iso(),
            "game_id": game_session.game_id,
            "move_number": len(game_session.history),
            "ply": board.fullmove_number,
            "team": "Team A",
            "move_uci": move_uci,
            "is_legal": is_legal,
            "is_correction": False,
            "result": None,
            "num_experts": 1,
            "mode": "single",
            "architecture": "strong_single",
            "consensus_rate": 1.0,
            "disagreement_total": 0.0,
            "entropy": 0.0,
            "weights": json.dumps([]),
            "vote_weights": json.dumps([]),
            "coherence": json.dumps([]),
            "expert_moves": json.dumps({result["expert"]: move_uci}),
            "expert_fallback_rate": api_failures,
            "api_failures": api_failures,
            "empty_responses": empty_responses,
            "illegal_moves": illegal_moves,
            "selected_agent": result["expert"],
            "reflection_time_sec": time.time() - start_time,
            "latency_ms": result.get("latency_ms"),
            "agent_latencies": json.dumps({result["expert"]: result.get("latency_ms")}),
            "stockfish_best_cp": analysis["best_score_cp"] if analysis else None,
            "stockfish_move_cp": analysis["chosen_score_cp"] if analysis else None,
            "cp_loss": cp_loss,
            "top1": analysis["top1"] if analysis else None,
            "top3": analysis["top3"] if analysis else None,
            "acpl": None
        }
        game_session.metrics.record_move(record)

    # Execute move
    board.push(move)
    
    # Broadcast updated state
    state = game_session.get_state()
    await manager.broadcast(json.dumps(state))
    
    if board.is_game_over():
        game_session.finalize_game()
    return state

@app.get("/state")
async def get_state():
    return game_session.get_state()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
