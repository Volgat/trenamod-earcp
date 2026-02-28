import chess
import chess.engine
import numpy as np
import os
import time
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
import sys

# Ensure earcp is in path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from earcp import EARCP

load_dotenv()

class ChessExpert:
    """Base class for chess experts."""
    def __init__(self, name: str, prompt_style: str):
        self.name = name
        self.prompt_style = prompt_style

    def predict(self, board: chess.Board) -> Dict[str, Any]:
        """Returns a dict with move and reasoning."""
        raise NotImplementedError()
    
    def _create_system_prompt(self, board: chess.Board) -> str:
        legal_moves = [move.uci() for move in board.legal_moves]
        return f"You are a chess expert named {self.name}. {self.prompt_style} Available legal moves: {', '.join(legal_moves)}. You MUST provide your move in UCI format (e.g. e2e4)."

    def _create_user_prompt(self, board: chess.Board) -> str:
        fen = board.fen()
        return f"Current position (FEN): {fen}\nThink step-by-step and provide your move."

    def _parse_response(self, text: str, board: chess.Board) -> Dict[str, Any]:
        legal_moves = [move.uci() for move in board.legal_moves]
        text_lower = text.lower()
        
        move_found = None
        # Simple heuristic: find last occurrence of a legal move
        found_moves = []
        for m in legal_moves:
            if m in text_lower:
                found_moves.append(m)
        
        if found_moves:
            # We take the one that appears last in the text, assuming it's the conclusion
            # But we need to check position in text
            found_moves.sort(key=lambda m: text_lower.rfind(m))
            move_found = found_moves[-1]
            
        final_move = move_found or np.random.choice(legal_moves)
        
        # Clean up reasoning
        reasoning = text
        if len(reasoning) > 500:
            reasoning = reasoning[:500] + "..."
            
        return {
            "move": final_move,
            "reasoning": reasoning,
            "is_fallback": move_found is None
        }
        
    def _handle_error(self, e: Exception, board: chess.Board) -> Dict[str, Any]:
        print(f"Error calling {self.name}: {e}")
        legal_moves = [move.uci() for move in board.legal_moves]
        fallback = np.random.choice(legal_moves)
        return {
            "move": fallback,
            "reasoning": f"API FAILURE: {str(e)}",
            "is_fallback": True
        }

# --- Provider Implementations ---

class MistralExpert(ChessExpert):
    def __init__(self, name: str, prompt_style: str):
        super().__init__(name, prompt_style)
        from mistralai import Mistral
        api_key = os.getenv("MISTRAL_API_KEY")
        self.client = Mistral(api_key=api_key)
        self.model = "mistral-large-latest"

    def predict(self, board: chess.Board) -> Dict[str, Any]:
        try:
            response = self.client.chat.complete(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._create_system_prompt(board)},
                    {"role": "user", "content": self._create_user_prompt(board)}
                ],
                temperature=0.1,
                max_tokens=150
            )
            text = response.choices[0].message.content
            return self._parse_response(text, board)
        except Exception as e:
            return self._handle_error(e, board)

class GLMExpert(ChessExpert):
    def __init__(self, name: str, prompt_style: str):
        super().__init__(name, prompt_style)
        from zhipuai import ZhipuAI
        self.client = ZhipuAI(api_key=os.getenv("ZHIPUAI_API_KEY"))
        self.model = "glm-4"

    def predict(self, board: chess.Board) -> Dict[str, Any]:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._create_system_prompt(board)},
                    {"role": "user", "content": self._create_user_prompt(board)}
                ],
                temperature=0.1,
                max_tokens=150
            )
            text = response.choices[0].message.content
            return self._parse_response(text, board)
        except Exception as e:
            return self._handle_error(e, board)

class MoonshotExpert(ChessExpert):
    def __init__(self, name: str, prompt_style: str):
        super().__init__(name, prompt_style)
        from openai import OpenAI
        self.client = OpenAI(
            api_key=os.getenv("MOONSHOT_API_KEY"),
            base_url="https://api.moonshot.cn/v1",
        )
        self.model = "moonshot-v1-8k"

    def predict(self, board: chess.Board) -> Dict[str, Any]:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._create_system_prompt(board)},
                    {"role": "user", "content": self._create_user_prompt(board)}
                ],
                temperature=0.3, # Moonshot likes higher temp sometimes
                max_tokens=150
            )
            text = response.choices[0].message.content
            return self._parse_response(text, board)
        except Exception as e:
            return self._handle_error(e, board)

class GoogleExpert(ChessExpert):
    def __init__(self, name: str, prompt_style: str):
        super().__init__(name, prompt_style)
        import google.generativeai as genai
        genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))
        # Try gemini-pro if flash fails, or gemini-1.5-flash-latest
        self.model = genai.GenerativeModel('gemini-pro')

    def predict(self, board: chess.Board) -> Dict[str, Any]:
        try:
            # Google Generative AI doesn't support system prompt in same way always, but 1.5 does
            # We'll just put it in the prompt
            prompt = f"{self._create_system_prompt(board)}\n\n{self._create_user_prompt(board)}"
            response = self.model.generate_content(
                prompt,
                generation_config=dict(max_output_tokens=150, temperature=0.1)
            )
            text = response.text
            return self._parse_response(text, board)
        except Exception as e:
            return self._handle_error(e, board)

class QwenExpert(ChessExpert):
    def __init__(self, name: str, prompt_style: str):
        super().__init__(name, prompt_style)
        import dashscope
        self.api_key = os.getenv("DASHSCOPE_API_KEY")
        # Try turbo as fallback if max fails or key issue
        self.model = "qwen-turbo" 

    def predict(self, board: chess.Board) -> Dict[str, Any]:
        try:
            print(f"Calling Qwen ({self.model})...")
            import dashscope
            from http import HTTPStatus
            messages = [
                {'role': 'system', 'content': self._create_system_prompt(board)},
                {'role': 'user', 'content': self._create_user_prompt(board)}
            ]
            response = dashscope.Generation.call(
                self.model,
                messages=messages,
                api_key=self.api_key,
                result_format='message',
                max_tokens=150,
                temperature=0.1
            )
            
            if response.status_code == HTTPStatus.OK:
                text = response.output.choices[0]['message']['content']
                return self._parse_response(text, board)
            else:
                raise Exception(f"DashScope Error: {response.code} - {response.message}")
        except Exception as e:
            return self._handle_error(e, board)

class DeepSeekExpert(ChessExpert):
    def __init__(self, name: str, prompt_style: str):
        super().__init__(name, prompt_style)
        from openai import OpenAI
        self.client = OpenAI(
            api_key=os.getenv("DEEPSEEK_API_KEY"),
            base_url="https://api.deepseek.com",
        )
        self.model = "deepseek-chat"

    def predict(self, board: chess.Board) -> Dict[str, Any]:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._create_system_prompt(board)},
                    {"role": "user", "content": self._create_user_prompt(board)}
                ],
                temperature=0.1,
                max_tokens=150
            )
            text = response.choices[0].message.content
            return self._parse_response(text, board)
        except Exception as e:
            return self._handle_error(e, board)

class HFChessExpert(ChessExpert):
    """Expert using Hugging Face Inference API via huggingface_hub."""
    def __init__(self, name: str, model_id: str, prompt_style: str):
        super().__init__(name, prompt_style)
        from huggingface_hub import InferenceClient
        token = os.getenv("HUGGINGFACE_TOKEN")
        self.client = InferenceClient(model=model_id, token=token, timeout=10.0)

    def predict(self, board: chess.Board) -> Dict[str, Any]:
        try:
            # Using chat_completion for instruction models
            response = self.client.chat_completion(
                messages=[
                    {"role": "system", "content": self._create_system_prompt(board)},
                    {"role": "user", "content": self._create_user_prompt(board)}
                ],
                max_tokens=150,
                temperature=0.1
            )
            text = response.choices[0].message.content
            return self._parse_response(text, board)
        except Exception as e:
            return self._handle_error(e, board)

# --- Teams ---

class TeamA:
    """Team A: Strong Models (Qwen, GLM, Moonshot/Kimi)"""
    def __init__(self):
        self.experts = [
            # Qwen causing issues with key? Commenting out temporarily to debug server crash
            # QwenExpert("Qwen-Max", "Play with deep strategic understanding and precise calculation."),
            GLMExpert("GLM-4", "Use tactical precision and aggressive play."),
            # Moonshot causing auth error.
            # MoonshotExpert("Kimi (Moonshot)", "Apply long-context understanding and positional play.")
            # Fallback to HF models for Team A stability test
            HFChessExpert("Qwen-2.5 (HF Fallback)", "Qwen/Qwen2.5-7B-Instruct", "Play strong chess."),
        ]
        self.current_expert = 0
        
    def get_move(self, board: chess.Board) -> Dict[str, Any]:
        """Get move from the current strong expert"""
        expert = self.experts[self.current_expert]
        start_time = time.perf_counter()
        result = expert.predict(board)
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        
        # Rotate through experts for variety
        self.current_expert = (self.current_expert + 1) % len(self.experts)
        
        return {
            "move": result["move"],
            "expert": expert.name,
            "reasoning": result["reasoning"],
            "is_fallback": result.get("is_fallback", False),
            "latency_ms": latency_ms
        }

class EARCPChessOrchestrator:
    """Team B: Basic models orchestrated by EARCP using HF API."""
    def __init__(self, num_experts=3, mode="earcp"):
        # Using requested basic models: Mistral 7B, Gemma, Llama 3
        # Using Zephyr (Mistral based) for better stability on free API
        available_experts = [
            HFChessExpert("Strategist (Mistral 7B)", "HuggingFaceH4/zephyr-7b-beta", "Play for center control and development."),
            HFChessExpert("Defender (Gemma 7B)", "google/gemma-1.1-7b-it", "Play defensively, protect your king and pieces."),
            HFChessExpert("Aggressor (Llama 3)", "meta-llama/Meta-Llama-3-8B-Instruct", "Play aggressively, look for attacks.")
        ]
        
        # Ensure we have enough experts if num_experts > len(available_experts)
        while len(available_experts) < num_experts:
             i = len(available_experts)
             if i % 3 == 0:
                 available_experts.append(HFChessExpert(f"Agent-{i+1} (Mistral)", "HuggingFaceH4/zephyr-7b-beta", "Play standard chess."))
             elif i % 3 == 1:
                 available_experts.append(HFChessExpert(f"Agent-{i+1} (Gemma)", "google/gemma-1.1-7b-it", "Play standard chess."))
             else:
                 available_experts.append(HFChessExpert(f"Agent-{i+1} (Llama)", "meta-llama/Meta-Llama-3-8B-Instruct", "Play standard chess."))
             
        self.experts = available_experts[:num_experts]
        self.mode = mode
        
        # Initialize EARCP
        self.ensemble = EARCP(
            experts=self.experts,
            alpha_P=0.9,
            alpha_C=0.85,
            beta=0.7,
            eta_s=5.0,
            w_min=0.05
        )
        self.fixed_weights = self.ensemble.weights.copy()
        
    def get_move(self, board: chess.Board) -> Dict[str, Any]:
        # Get predictions (UCI strings)
        expert_results = []
        expert_preds = []
        expert_details = {}
        for expert in self.experts:
            start_time = time.perf_counter()
            res = expert.predict(board)
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            expert_results.append(res)
            expert_preds.append(res["move"])
            expert_details[expert.name] = {
                "move": res["move"],
                "is_fallback": res.get("is_fallback", False),
                "latency_ms": latency_ms
            }
            
        # Calculate coherence (Agreement between experts)
        n = len(self.experts)
        coherence_matrix = np.zeros((n, n))
        for i in range(n):
            for j in range(n):
                if expert_preds[i] == expert_preds[j]:
                    coherence_matrix[i, j] = 1.0
        
        coherence_scores = np.mean(coherence_matrix, axis=1)
        
        current_weights = self.ensemble.weights
        if self.mode in ["fixed_weight", "fixed"]:
            vote_weights = self.fixed_weights
        elif self.mode in ["majority", "naive"]:
            vote_weights = np.ones(n, dtype=float)
        elif self.mode in ["single", "model_only"]:
            vote_weights = np.zeros(n, dtype=float)
            vote_weights[0] = 1.0
        else:
            vote_weights = current_weights
        
        # Weighted voting for the best move
        move_counts = {}
        for i, move in enumerate(expert_preds):
            move_counts[move] = move_counts.get(move, 0) + vote_weights[i]
            
        final_move_uci = max(move_counts, key=move_counts.get)
        
        return {
            "final_move": final_move_uci,
            "expert_moves": {self.experts[i].name: expert_preds[i] for i in range(n)},
            "expert_reasoning": {self.experts[i].name: expert_results[i]["reasoning"] for i in range(n)},
            "weights": current_weights.tolist(),
            "vote_weights": vote_weights.tolist(),
            "mode": self.mode,
            "coherence": coherence_scores.tolist(),
            "expert_details": expert_details
        }

    def update_performance(self, expert_preds: List[str], final_move_uci: str, board_after: chess.Board):
        # We need to map moves to a performance score [0, 1]
        perf_scores = []
        for move_uci in expert_preds:
            # Basic evaluation: material gain/loss
            score = self._evaluate_move_quality(move_uci, board_after)
            perf_scores.append(score)
            
        # Update EARCP (internal update)
        self.ensemble.performance_tracker.update(np.array(perf_scores), np.array([1.0]*len(perf_scores))) 
        self.ensemble.weights = self.ensemble.weighting.update_weights(
            np.array(perf_scores),
            self.ensemble.coherence_metrics.get_scores()
        )

    def _evaluate_move_quality(self, move_uci: str, board: chess.Board) -> float:
        try:
            move = chess.Move.from_uci(move_uci)
            if move not in board.legal_moves:
                return 0.1
            
            # Simple heuristic
            score = 0.5
            if board.is_capture(move):
                score = 0.8
            if board.gives_check(move):
                score = 0.9
            return score
        except:
            return 0.0
