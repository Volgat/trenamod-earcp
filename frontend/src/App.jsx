
import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Chessboard } from 'react-chessboard';
import { Chess } from 'chess.js';
import { Brain, Shield, Sword, RefreshCcw, Play, AlertTriangle, CheckCircle } from 'lucide-react';
import axios from 'axios';

const API_HOST = typeof window !== 'undefined'
  ? (window.location.hostname === 'localhost' ? '127.0.0.1' : window.location.hostname)
  : '127.0.0.1';
const API_PROTOCOL = typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'https' : 'http';
const WS_PROTOCOL = typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'wss' : 'ws';
const API_URL = `${API_PROTOCOL}://${API_HOST}:8000`;
const WS_URL = `${WS_PROTOCOL}://${API_HOST}:8000/ws`;

function App() {
  const [game, setGame] = useState(new Chess());
  const [diagnostics, setDiagnostics] = useState(null);
  const [isGameOver, setIsGameOver] = useState(false);
  const [turn, setTurn] = useState('white');
  const [history, setHistory] = useState([]);
  const [stats, setStats] = useState({ errors_detected: 0, corrections: 0, avg_reflection_time: 0 });
  const [numAgents, setNumAgents] = useState(2);
  const [isThinking, setIsThinking] = useState(false);
  const [isAutoPlay, setIsAutoPlay] = useState(false);
  const [squareGlow, setSquareGlow] = useState({});
  const autoPlayTimer = useRef(null);
  const ws = useRef(null);

  const connectWS = useCallback(() => {
    if (ws.current?.readyState === WebSocket.OPEN) return;
    
    ws.current = new WebSocket(WS_URL);
    ws.current.onopen = () => console.log("WebSocket Connected");
    ws.current.onmessage = (event) => {
      const state = JSON.parse(event.data);
      updateGameState(state);
    };
    ws.current.onclose = () => {
      console.log("WebSocket Disconnected, retrying...");
      setTimeout(connectWS, 2000);
    };
    ws.current.onerror = (err) => {
      console.error("WebSocket Error:", err);
    };
  }, []);

  useEffect(() => {
    connectWS();
    return () => {
      ws.current?.close();
      if (autoPlayTimer.current) clearInterval(autoPlayTimer.current);
    };
  }, [connectWS]);

  const handleNextMove = useCallback(async () => {
    if (isGameOver || isThinking) return;
    setIsThinking(true);
    try {
      await axios.post(`${API_URL}/move`);
    } catch (error) {
      console.error("Move error:", error);
    } finally {
      setIsThinking(false);
    }
  }, [isGameOver, isThinking]);

  useEffect(() => {
    if (isAutoPlay && !isGameOver && !isThinking) {
      autoPlayTimer.current = setTimeout(handleNextMove, 1500);
    } else {
      clearTimeout(autoPlayTimer.current);
    }
  }, [isAutoPlay, turn, isGameOver, isThinking, handleNextMove]);

  const updateGameState = (state) => {
    const newGame = new Chess(state.fen);
    setGame(newGame);
    setDiagnostics(state.diagnostics);
    setIsGameOver(state.is_game_over);
    setTurn(state.turn);
    setHistory(state.history);
    setStats(state.stats);
    const last = state.history && state.history.length ? state.history[state.history.length - 1] : null;
    if (last && last.move && last.move.length >= 4) {
      const from = last.move.substring(0, 2);
      const to = last.move.substring(2, 4);
      const glow = {
        [from]: { boxShadow: 'inset 0 0 0 3px rgba(59,130,246,0.9)', filter: 'brightness(1.2)' },
        [to]: { boxShadow: 'inset 0 0 0 3px rgba(16,185,129,0.9)', filter: 'brightness(1.3)' }
      };
      setSquareGlow(glow);
      setTimeout(() => setSquareGlow({}), 800);
    }
  };

  const handleReset = async () => {
    setIsAutoPlay(false);
    await axios.post(`${API_URL}/reset?num_experts=${numAgents}`);
  };

  const getExpertIcon = (name) => {
    if (name === 'Strategist') return <Brain className="w-5 h-5 text-blue-400" />;
    if (name === 'Defender') return <Shield className="w-5 h-5 text-green-400" />;
    if (name === 'Aggressor') return <Sword className="w-5 h-5 text-red-400" />;
    if (name === 'Positional') return <Brain className="w-5 h-5 text-purple-400" />;
    if (name === 'Tactician') return <Sword className="w-5 h-5 text-orange-400" />;
    return <Brain className="w-5 h-5" />;
  };

  const getCustomArrows = () => {
    if (!diagnostics || diagnostics.team !== "Team B (EARCP)") return [];
    
    const arrows = [];
    Object.entries(diagnostics.expert_moves).forEach(([, move]) => {
      const isAccepted = move === diagnostics.move;
      const color = isAccepted ? 'rgba(52, 211, 153, 0.8)' : 'rgba(239, 68, 68, 0.6)';
      if (move && move.length >= 4) {
        const from = move.substring(0, 2);
        const to = move.substring(2, 4);
        arrows.push([from, to, color]);
      }
    });
    return arrows;
  };

  return (
    <div className="min-h-screen bg-slate-900 text-slate-100 p-8 font-sans">
      <header className="max-w-6xl mx-auto mb-8 flex justify-between items-center">
        <div>
          <h1 className="text-4xl font-bold bg-gradient-to-r from-blue-400 to-emerald-400 bg-clip-text text-transparent">
            EARCP Chess Orchestrator
          </h1>
          <p className="text-slate-400 mt-2">Démonstration d'orchestration de modèles LLM basiques</p>
        </div>
        <div className="flex gap-4 items-center">
          <div className="flex items-center gap-2 bg-slate-800 p-1 rounded-lg border border-slate-700">
            <span className="text-xs px-2 text-slate-400 font-bold">Agents:</span>
            {[3, 4, 5].map(n => (
              <button
                key={n}
                onClick={() => setNumAgents(n)}
                className={`px-3 py-1 rounded-md text-sm font-bold transition ${numAgents === n ? 'bg-purple-600 text-white shadow-lg' : 'text-slate-400 hover:bg-slate-700'}`}
              >
                {n}
              </button>
            ))}
          </div>
          <button 
            onClick={() => setIsAutoPlay(!isAutoPlay)}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg font-bold transition shadow-lg ${isAutoPlay ? 'bg-red-600 hover:bg-red-500 shadow-red-900/20' : 'bg-emerald-600 hover:bg-emerald-500 shadow-emerald-900/20'}`}
          >
            {isAutoPlay ? <Shield className="w-4 h-4" /> : <Play className="w-4 h-4" />}
            {isAutoPlay ? "Stop Auto" : "Auto-Play"}
          </button>
          <button 
            onClick={handleReset}
            className="flex items-center gap-2 bg-slate-800 hover:bg-slate-700 px-4 py-2 rounded-lg transition"
          >
            <RefreshCcw className="w-4 h-4" /> Reset
          </button>
          <button 
            onClick={handleNextMove}
            disabled={isGameOver || isThinking || isAutoPlay}
            className="flex items-center gap-2 bg-slate-700 hover:bg-slate-600 disabled:bg-slate-800 px-6 py-2 rounded-lg font-bold transition"
          >
            {isThinking ? (
              <RefreshCcw className="w-4 h-4 animate-spin" />
            ) : (
              <Play className="w-4 h-4" />
            )}
            Coup Manuel
          </button>
        </div>
      </header>

      <main className="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-8">
        {/* Left: Chessboard */}
        <div className="lg:col-span-7 bg-slate-800 p-6 rounded-2xl shadow-xl">
          <div className="aspect-square max-w-[500px] mx-auto relative">
            <Chessboard 
              position={game.fen()} 
              boardOrientation="white"
              customDarkSquareStyle={{ backgroundColor: '#1e293b' }}
              customLightSquareStyle={{ backgroundColor: '#475569' }}
              customArrows={getCustomArrows()}
              animationDuration={500}
              customSquareStyles={squareGlow}
            />
            {diagnostics?.is_correction && (
              <div className="absolute top-4 right-4 bg-orange-500 text-white px-3 py-1 rounded-full text-xs font-bold shadow-lg flex items-center gap-1">
                <AlertTriangle className="w-3 h-3" /> Correction EARCP
              </div>
            )}
          </div>
          <div className="mt-6 flex justify-between items-center px-4">
            <div className={`flex items-center gap-2 ${turn === 'white' ? 'text-emerald-400' : 'text-slate-400'}`}>
              <div className={`w-3 h-3 rounded-full ${turn === 'white' ? 'bg-emerald-400 animate-pulse' : 'bg-slate-600'}`}></div>
              <span className="font-semibold">Team B (EARCP - Blancs)</span>
            </div>
            <div className={`flex items-center gap-2 ${turn === 'black' ? 'text-blue-400' : 'text-slate-400'}`}>
              <span className="font-semibold">Team A (Strong - Noirs)</span>
              <div className={`w-3 h-3 rounded-full ${turn === 'black' ? 'bg-blue-400 animate-pulse' : 'bg-slate-600'}`}></div>
            </div>
          </div>
        </div>

        {/* Right: Diagnostics */}
        <div className="lg:col-span-5 flex flex-col gap-6">
          {/* Stats Bar */}
          <section className="bg-slate-800 p-4 rounded-xl border border-slate-700 flex justify-around items-center">
            <div className="text-center">
              <p className="text-xs text-slate-400 uppercase font-bold tracking-wider">Erreurs Détectées</p>
              <p className="text-2xl font-black text-red-400">{stats.errors_detected}</p>
            </div>
            <div className="h-8 w-px bg-slate-700"></div>
            <div className="text-center">
              <p className="text-xs text-slate-400 uppercase font-bold tracking-wider">Temps Moyen</p>
              <p className="text-2xl font-black text-blue-400">{(stats.avg_reflection_time || 0).toFixed(1)}s</p>
            </div>
            <div className="h-8 w-px bg-slate-700"></div>
            <div className="text-center">
              <p className="text-xs text-slate-400 uppercase font-bold tracking-wider">Corrections</p>
              <p className="text-2xl font-black text-emerald-400">
                {history.filter(h => h.is_correction).length}
              </p>
            </div>
          </section>

          {/* Team A vs Team B Score */}
          <section className="bg-slate-800 p-4 rounded-xl border border-slate-700">
            <h3 className="text-lg font-bold mb-3 text-center">Score du Match</h3>
            <div className="flex justify-between items-center">
              <div className="text-center">
                <p className="text-xs text-slate-400 uppercase">Team A (LLM Forts)</p>
                <p className="text-2xl font-black text-blue-400">{history.filter(h => h.team === "Team A").length}</p>
              </div>
              <div className="text-center">
                <p className="text-xs text-slate-400 uppercase">Team B (EARCP)</p>
                <p className="text-2xl font-black text-emerald-400">{history.filter(h => h.team === "Team B").length}</p>
              </div>
            </div>
          </section>

          {/* Team A Diagnostics */}
          {diagnostics?.team === "Team A (Strong)" && (
            <section className="bg-slate-800 p-6 rounded-2xl shadow-xl border border-slate-700">
              <h2 className="text-xl font-bold mb-4 flex items-center gap-2">
                <Brain className="w-5 h-5 text-blue-400" />
                Team A (LLM Puissants)
              </h2>
              <div className="bg-blue-900/30 p-4 rounded-lg border border-blue-500/30">
                <p className="text-sm font-semibold text-blue-300 mb-2">{diagnostics.expert}</p>
                <div className="text-xs text-slate-400 italic bg-slate-800/50 p-2 rounded border-l-2 border-blue-500/50">
                  "{diagnostics.reasoning}"
                </div>
                <p className="text-lg font-mono font-bold text-slate-100 mt-3">{diagnostics.move}</p>
              </div>
            </section>
          )}

          {/* EARCP Stats */}
          <section className="bg-slate-800 p-6 rounded-2xl shadow-xl border border-slate-700">
            <h2 className="text-xl font-bold mb-4 flex items-center gap-2">
              <Brain className="w-6 h-6 text-purple-400" /> Orchestrateur EARCP
            </h2>
            
            {diagnostics && diagnostics.team === "Team B (EARCP)" ? (
              <div className="space-y-6">
                <div className="grid grid-cols-1 gap-4">
                  {Object.entries(diagnostics.expert_moves).map(([name, move], idx) => (
                    <motion.div 
                      key={name}
                      initial={{ opacity: 0, x: 20 }}
                      animate={{ opacity: 1, x: 0 }}
                      transition={{ delay: idx * 0.1 }}
                      className="bg-slate-900/50 p-4 rounded-xl border border-slate-700/50"
                    >
                      <div className="flex justify-between items-center mb-2">
                        <div className="flex items-center gap-2 font-medium">
                          {getExpertIcon(name)}
                          {name}
                        </div>
                        <div className="text-xs font-mono bg-slate-800 px-2 py-1 rounded text-slate-400">
                          Poids: {(diagnostics.weights[idx] * 100).toFixed(1)}%
                        </div>
                      </div>
                      
                      {/* Reasoning Box */}
                      <div className="text-xs text-slate-400 italic mb-3 bg-slate-800/50 p-2 rounded border-l-2 border-purple-500/50">
                        "{diagnostics.expert_reasoning[name]}"
                      </div>

                      <div className="flex justify-between items-center">
                        <span className="text-2xl font-mono font-bold text-slate-100">{move}</span>
                        {move === diagnostics.move ? (
                          <div className="flex items-center gap-1 text-xs text-emerald-400 bg-emerald-400/10 px-2 py-1 rounded-full">
                            <CheckCircle className="w-3 h-3" /> Sélectionné
                          </div>
                        ) : (
                          <div className="flex items-center gap-1 text-xs text-slate-500">
                            <AlertTriangle className="w-3 h-3" /> Écarté
                          </div>
                        )}
                      </div>
                      {/* Weight bar */}
                      <div className="mt-3 h-1.5 w-full bg-slate-800 rounded-full overflow-hidden">
                        <motion.div 
                          className="h-full bg-gradient-to-r from-blue-500 to-emerald-500"
                          initial={{ width: 0 }}
                          animate={{ width: `${diagnostics.weights[idx] * 100}%` }}
                        />
                      </div>
                    </motion.div>
                  ))}
                </div>
                
                <div className="bg-emerald-500/10 border border-emerald-500/20 p-4 rounded-xl">
                  <p className="text-sm text-emerald-400 font-medium mb-1">Coup Final Orchestré</p>
                  <p className="text-3xl font-mono font-black text-emerald-300">{diagnostics.move}</p>
                </div>
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center h-48 text-slate-500 italic">
                {turn === 'black' ? "Attente du coup de Team A..." : "En attente de démarrage..."}
              </div>
            )}
          </section>

          {/* History */}
          <section className="bg-slate-800 p-6 rounded-2xl shadow-xl flex-1 overflow-hidden flex flex-col border border-slate-700">
            <h2 className="text-xl font-bold mb-4">Historique des Coups</h2>
            <div className="grid grid-cols-2 gap-2 overflow-y-auto pr-2">
              {history.map((h, i) => (
                <div 
                  key={i} 
                  className={`p-2 rounded font-mono text-sm flex justify-between items-center ${
                    h.status === 'accepted' ? (h.is_correction ? 'bg-orange-500/20 text-orange-400 border border-orange-500/30' : 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30') : 'bg-red-500/20 text-red-400 border border-red-500/30'
                  }`}
                >
                  <span className="text-slate-500 text-xs">{Math.floor(i/2) + 1}.</span>
                  <span className="font-bold">{h.move}</span>
                  <span className="text-[10px] opacity-70">{h.team === "Team B" ? "EARCP" : "Strong"}</span>
                </div>
              ))}
            </div>
            {isGameOver && (
              <div className="mt-4 p-4 bg-red-500/10 border border-red-500/20 rounded-xl text-center">
                <p className="text-red-400 font-bold text-lg">Fin de partie !</p>
                <p className="text-slate-300">Résultat: {game.isCheckmate() ? "Échec et Mat" : "Nul"}</p>
              </div>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}

export default App;
