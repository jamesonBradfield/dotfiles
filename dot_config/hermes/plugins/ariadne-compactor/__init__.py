import copy
import json
import os
import sys
from typing import Any, Dict, List, Optional

# Make the ariadne package importable (editable install may not be on path in all contexts)
_ARIADNE_ROOT = "/home/jamesontb/projects/ariadne"
if _ARIADNE_ROOT not in sys.path:
    sys.path.insert(0, _ARIADNE_ROOT)

from agent.context_engine import ContextEngine

try:
    from ariadne.payloads import JobPayload
except Exception:  # pragma: no cover
    JobPayload = None
try:
    from ariadne.components import TreeSitterSensor, SyntaxGate
except Exception:  # pragma: no cover
    TreeSitterSensor = None
    SyntaxGate = None
try:
    from ariadne.primitives import BlockSplice
except Exception:  # pragma: no cover
    BlockSplice = None
try:
    from ariadne.primitives import QueryOpenJev
    QueryClef = QueryOpenJev  # backwards compat
except Exception:  # pragma: no cover
    try:
        from ariadne.primitives import QueryClef
    except Exception:
        QueryClef = None
try:
    from ariadne.profiles.base import DynamicProfile
except Exception:  # pragma: no cover
    DynamicProfile = None


def _load_profile_for_file(filepath: str):
    """Map file extension to ariadne JSON profile under ariadne/profiles/."""
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".rs":
        name = "rust"
    elif ext == ".py":
        name = "python"
    else:
        name = "python"
    profile_path = os.path.join(_ARIADNE_ROOT, "ariadne", "profiles", f"{name}.json")
    if not os.path.exists(profile_path):
        # fall back to installed package location
        try:
            import ariadne as _a

            base = os.path.dirname(_a.__file__)
            profile_path = os.path.join(base, "profiles", f"{name}.json")
        except Exception:
            pass
    if DynamicProfile is None:
        return None
    with open(profile_path, "r") as f:
        import json as _j

        config = _j.load(f)
    return DynamicProfile(config)


class AriadneAmnesiacEngine(ContextEngine):
    """Ariadne amnesic context compaction engine for Hermes."""

    # class-level counter/threshold attrs (Hermes reads directly)
    last_prompt_tokens: int = 0
    last_completion_tokens: int = 0
    last_total_tokens: int = 0
    threshold_tokens: int = 0
    context_length: int = 0
    compression_count: int = 0
    threshold_percent: float = 0.75
    protect_first_n: int = 3
    protect_last_n: int = 6
    emit_automatic_compaction_status: bool = True

    def __init__(self, context_length: int = 200000, threshold_pct: float = 0.75):
        self.context_length = context_length
        self.threshold_percent = threshold_pct
        self.threshold_tokens = int(context_length * threshold_pct)
        self._config_threshold_percent = threshold_pct

        # amnesic state
        self.intent: str = ""
        self._pending_gate_reset: bool = False
        self.lim_feedback: Optional[str] = None
        self.tracked_nodes: List[Dict[str, Any]] = []
        self._completed_edits: List[Dict[str, Any]] = []
        self._actuated_flush: bool = False
        self._nav_stack: List[Any] = []
        self._ast_state: Dict[str, Dict[str, Any]] = {}
        self._session_id: Optional[str] = None
        self._job = None
        self.state_Anchor = None
        self.stop_requested: bool = False
        self.sufficiency_threshold: float = 0.75
        self.slice_threshold: float = 0.45
        self._aperture_mask: set = set()
        self._last_aperture: Any = None

        # Turn awareness, OpenJev decision verification & escalation
        self.turn_count: int = 0
        self.estimated_turns: int = 15
        self.max_turn_budget: int = 30
        self.warmup_turns: int = 3
        self.directive_nudge: Optional[str] = None
        self.escalated_to_planning: bool = False

    @property
    def name(self) -> str:
        return "ariadne"

    # ---- checkpointing & lifecycle ----
    def _checkpoint_path(self) -> Optional[str]:
        if not self._session_id:
            return None
        hermes_home = os.getenv("HERMES_HOME", os.path.expanduser("~/.hermes"))
        ckpt_dir = os.path.join(hermes_home, "sessions")
        try:
            os.makedirs(ckpt_dir, exist_ok=True)
            return os.path.join(ckpt_dir, f"{self._session_id}_ariadne_ckpt.json")
        except Exception:
            return None

    def save_checkpoint(self) -> None:
        path = self._checkpoint_path()
        if not path:
            return
        data = {
            "session_id": self._session_id,
            "intent": self.intent,
            "tracked_nodes": self.tracked_nodes,
            "completed_edits": self._completed_edits,
            "turn_count": self.turn_count,
            "estimated_turns": self.estimated_turns,
            "max_turn_budget": self.max_turn_budget,
            "directive_nudge": self.directive_nudge,
            "escalated_to_planning": self.escalated_to_planning,
        }
        tmp = f"{path}.tmp.{os.getpid()}"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, path)
        except Exception:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass

    def load_checkpoint(self) -> None:
        path = self._checkpoint_path()
        if not path or not os.path.exists(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.intent = data.get("intent", self.intent)
            self.tracked_nodes = data.get("tracked_nodes", self.tracked_nodes)
            self._completed_edits = data.get("completed_edits", self._completed_edits)
            self.turn_count = data.get("turn_count", self.turn_count)
            self.estimated_turns = data.get("estimated_turns", self.estimated_turns)
            self.max_turn_budget = data.get("max_turn_budget", self.max_turn_budget)
            self.directive_nudge = data.get("directive_nudge", self.directive_nudge)
            self.escalated_to_planning = data.get("escalated_to_planning", self.escalated_to_planning)
        except Exception:
            pass

    def on_session_start(self, session_id: str, **kwargs) -> None:
        self._session_id = session_id
        if "model" in kwargs:
            pass
        if "intent" in kwargs:
            self.intent = kwargs.get("intent") or self.intent
        self.load_checkpoint()

        # Initial turn estimation via Clef Flash if available and at turn 0
        if self.turn_count == 0 and QueryClef is not None and self.intent:
            try:
                qc = QueryClef()
                status, est_res = qc.tick({"mode": "estimate_turns", "state": f"Objective: {self.intent}"}, None)
                if status == "SUCCESS" and isinstance(est_res, dict):
                    self.estimated_turns = est_res.get("estimated_turns", self.estimated_turns)
                    self.max_turn_budget = est_res.get("max_budget", self.max_turn_budget)
            except Exception:
                pass

    def on_session_end(self, session_id: str, messages: List[Dict[str, Any]]) -> None:
        self.save_checkpoint()
        return None

    def on_session_reset(self) -> None:
        path = self._checkpoint_path()
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass
        self.last_prompt_tokens = 0
        self.last_completion_tokens = 0
        self.last_total_tokens = 0
        self.compression_count = 0
        self._pending_gate_reset = False
        self.lim_feedback = None
        self.tracked_nodes = []
        self._completed_edits = []
        self._actuated_flush = False
        self._nav_stack = []
        self._ast_state = {}
        self.turn_count = 0
        self.directive_nudge = None
        self.escalated_to_planning = False

    def update_model(self, model: str = "", context_length: int = 0, base_url: str = "",
                     api_key: str = "", provider: str = "", api_mode: str = "", **kwargs) -> None:
        if context_length:
            self.context_length = context_length
        if not hasattr(self, "_config_threshold_percent"):
            self._config_threshold_percent = self.threshold_percent
        self.threshold_tokens = int(self.context_length * self.threshold_percent)

    def update_from_response(self, usage: Dict[str, Any]) -> None:
        self.last_prompt_tokens = usage.get("prompt_tokens", 0)
        self.last_completion_tokens = usage.get("completion_tokens", 0)
        self.last_total_tokens = usage.get("total_tokens", 0)

    # ---- aperture (Column 6) ----
    def dial_amnesiac_context_with_clef(self, state=None, slices=None, sufficiency_threshold=None, slice_threshold=None):
        st = self.sufficiency_threshold if sufficiency_threshold is None else sufficiency_threshold
        sl = self.slice_threshold if slice_threshold is None else slice_threshold
        slices = slices or {}
        questions = {"isolated_node_sufficient": {"type": "noul"}}
        questions["surgical_action"] = {"type": "choice"}
        for key in slices:
            questions[f"need_{key}"] = {"type": "noul"}
        payload = {"state": state if state is not None else self._render_amnesic_view(), "questions": questions}
        status = "ERROR"
        decisions = {"error": "unavailable"}
        if QueryClef is not None:
            try:
                qc = QueryClef()
                status, decisions = qc.tick(payload, None)
            except Exception as e:
                status, decisions = "ERROR", {"error": str(e)}
        if status != "SUCCESS" or not isinstance(decisions, dict):
            # fallback
            if self.lim_feedback:
                return {"parent_skeleton": None}
            return {}
        result = {}
        # Gate 2
        action = decisions.get("surgical_action")
        if isinstance(action, dict):
            result["recommended_action"] = action.get("choice") or action.get("value")
            result["action_confidence"] = action.get("confidence", action.get("probability"))
        else:
            result["recommended_action"] = action
        # Gate 1
        iso = decisions.get("isolated_node_sufficient", {})
        prob = 0.0
        if isinstance(iso, dict):
            prob = float(iso.get("probability", iso.get("score", 0)) or 0)
        if prob >= st and not self.lim_feedback:
            self._last_aperture = result
            return result
        # Gate 3
        for key in slices:
            q = decisions.get(f"need_{key}", {})
            p = 0.0
            if isinstance(q, dict):
                p = float(q.get("probability", q.get("score", 0)) or 0)
            if p >= sl:
                result[key] = slices[key]
        if not any(k in result for k in slices) and self.lim_feedback:
            result["parent_skeleton"] = None
        self._last_aperture = result
        return result

    def escalate_aperture(self):
        self._aperture_mask = set()
        self._aperture_escalated = True
        return None

    # ---- candidate micro-slices (Column 6) ----
    def slice_parent_skeleton(self, filepath=None, byte_offset=0):
        profile = self._get_profile_for_file(filepath) if filepath else None
        if profile is None:
            return ""
        try:
            status, info = profile.get_parent_block(filepath, byte_offset, None)
            if status == "SUCCESS" and info:
                try:
                    return profile.sensor.skeletonize(info["code"].encode(), profile.get_skeleton_query()) if hasattr(profile.sensor, "skeletonize") else info["code"][:150]
                except Exception:
                    return info.get("code", "")[:150]
        except Exception:
            pass
        return ""

    def slice_file_imports(self, filepath=None):
        if not filepath or not os.path.exists(filepath):
            return ""
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()
            imports = [ln for ln in lines if ln.strip().startswith(("import ", "from ", "use ", "mod ", "#include"))]
            return "".join(imports)[:60]
        except Exception:
            return ""

    def slice_lsp_hover(self, filepath=None, line=0, character=0):
        # optional LSP service
        svc = getattr(self, "lsp_service", None)
        if svc is None:
            return ""
        try:
            hover = svc.get_hover(filepath, line, character)
            diags = svc.get_diagnostics(filepath)
            return (str(hover)[:60] + " | " + str(diags)[:40])[:100]
        except Exception:
            return ""

    def slice_call_sites(self, filepath=None, symbol=None):
        svc = getattr(self, "lsp_service", None)
        if svc is None:
            return ""
        try:
            refs = svc.find_references(filepath, 0, 0) if hasattr(svc, "find_references") else []
            snippets = []
            for r in (refs or [])[:5]:
                snippets.append(str(r)[:40])
            return " ".join(snippets)[:120]
        except Exception:
            return ""

    def slice_test_contract_assertions(self):
        # from job.test_code if present
        test_code = None
        if self._job is not None:
            test_code = getattr(self._job, "test_code", None)
        if not test_code and hasattr(self, "test_code"):
            test_code = self.test_code
        if not test_code:
            return ""
        lines = [ln for ln in str(test_code).splitlines() if "assert" in ln.lower()]
        return "\n".join(lines)[:60]

    def slice_last_attempted_diff(self):
        if not self._completed_edits and not self.lim_feedback:
            return ""
        parts = []
        if self._completed_edits:
            last = self._completed_edits[-1]
            parts.append(str(last.get("new_code", ""))[:40])
        if self.lim_feedback:
            parts.append(str(self.lim_feedback)[:40])
        return " ".join(parts)[:80]

    def build_candidate_slices(self, filepath=None, byte_offset=0, symbol=None):
        return {
            "parent_skeleton": self.slice_parent_skeleton(filepath, byte_offset),
            "file_imports": self.slice_file_imports(filepath),
            "lsp_hover": self.slice_lsp_hover(filepath),
            "call_sites": self.slice_call_sites(filepath, symbol),
            "test_contract_assertions": self.slice_test_contract_assertions(),
            "last_attempted_diff": self.slice_last_attempted_diff(),
        }

    # ---- micro-decision on failure (Column 6) ----
    def classify_failure(self, error_text):
        text = (error_text or "").lower()
        if "e0599" in text or "no method named" in text or "cannot find" in text and "method" in text:
            return "MISSING_FIELD_OR_SELF_METHOD"
        if "mismatched types" in text or "expected" in text and "found" in text:
            return "TYPE_MISMATCH_OR_SIGNATURE"
        if "cannot find type" in text or "undeclared" in text or "not found in this scope" in text:
            return "UNDECLARED_TYPE_OR_TRAIT"
        if "assert" in text or "test failed" in text or "panicked" in text:
            return "LOGIC_ASSERTION_FAILED"
        return "LOGIC_ASSERTION_FAILED"

    def micro_decision_on_failure(self, error_text):
        cls = self.classify_failure(error_text)
        toggle_map = {
            "MISSING_FIELD_OR_SELF_METHOD": "parent_skeleton",
            "TYPE_MISMATCH_OR_SIGNATURE": "lsp_hover",
            "UNDECLARED_TYPE_OR_TRAIT": "file_imports",
            "LOGIC_ASSERTION_FAILED": "test_contract_assertions",
        }
        slice_key = toggle_map.get(cls)
        self._aperture_mask = {slice_key} if slice_key else set()
        return cls, slice_key

    # ---- clone / deepcopy ----
    def clone_for_agent(self):
        return copy.deepcopy(self)

    def __deepcopy__(self, memo):
        new = self.__class__.__new__(self.__class__)
        memo[id(self)] = new
        for k, v in self.__dict__.items():
            setattr(new, k, copy.deepcopy(v, memo))
        return new

    def __copy__(self):
        return self.clone_for_agent()

    # ---- tail safety ----
    def _sanitize_tail_boundary(self, tail: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        i = 0
        while i < len(tail) and isinstance(tail[i], dict) and tail[i].get("role") == "tool":
            i += 1
        return list(tail[i:])

    def _safe_tail(self, messages: List[Dict[str, Any]], n: int) -> List[Dict[str, Any]]:
        if n <= 0:
            return []
        tail = list(messages[-n:]) if messages else []
        return self._sanitize_tail_boundary(tail)

    # ---- compaction ----
    def should_compress(self, prompt_tokens: int = None) -> bool:
        tokens = prompt_tokens if prompt_tokens is not None else self.last_prompt_tokens
        if self._pending_gate_reset:
            return True
        return bool(self.threshold_tokens and tokens >= self.threshold_tokens)

    def should_compress_info(self, prompt_tokens: int = None):
        return self.should_compress(prompt_tokens), None

    def _render_amnesic_view(self) -> str:
        parts = []
        if self.directive_nudge:
            parts.append(self.directive_nudge)
            parts.append("=" * 60)
        parts.append(f"Objective: {self.intent or 'current task'}")
        parts.append(f"Turn Progress: {self.turn_count}/{self.estimated_turns} (Budget: {self.max_turn_budget})")
        parts.append(f"Completed Slices: {len(self._completed_edits)}")
        if self.lim_feedback:
            parts.append(f"PREVIOUS ATTEMPT FAILED: {self.lim_feedback}")
        n = len(self.tracked_nodes)
        parts.append(f"Active Queue: 1 of {n} tracked nodes")
        if self.tracked_nodes:
            node = self.tracked_nodes[0]
            parts.append(f"Current Symbol Focus: {node.get('symbol')} ({node.get('node_type')})")
            try:
                with open(node["filepath"], "rb") as f:
                    source = f.read()
                snippet = source[node["start_byte"]:node["end_byte"]].decode("utf-8", errors="replace")
                parts.append(f"Target Node Snippet:\n{snippet}")
            except Exception as e:
                parts.append(f"Target Node Snippet: <error {e}>")
        if self._last_aperture and isinstance(self._last_aperture, dict):
            if "recommended_action" in self._last_aperture and self._last_aperture["recommended_action"]:
                parts.append(f"Recommended Action: {self._last_aperture['recommended_action']}")
            for k, v in self._last_aperture.items():
                if k not in ("recommended_action", "action_confidence") and v:
                    parts.append(f"[{k.upper()}]:\n{v}")
        view = "\n".join(parts)
        # constrain to ~900 tokens (rough char budget)
        if len(view) > 3600:
            view = view[:3600] + "\n...[truncated]"
        return view

    def compress(self, messages: List[Dict[str, Any]], current_tokens: Optional[int] = None,
                 focus_topic: Optional[str] = None, force: bool = False, memory_context: str = "") -> List[Dict[str, Any]]:
        self.compression_count += 1
        self._pending_gate_reset = False

        system_prompt = None
        tail_source = list(messages or [])
        if tail_source and isinstance(tail_source[0], dict) and tail_source[0].get("role") == "system":
            system_prompt = tail_source[0]
            tail_source = tail_source[1:]

        tail = self._safe_tail(tail_source, self.protect_last_n)

        result: List[Dict[str, Any]] = []
        amnesic_view = self._render_amnesic_view()
        if system_prompt is not None:
            merged_sys = dict(system_prompt)
            prev_content = (merged_sys.get("content") or "").rstrip()
            merged_sys["content"] = f"{prev_content}\n\n{amnesic_view}" if prev_content else amnesic_view
            result.append(merged_sys)
        else:
            result.append({"role": "system", "content": amnesic_view})
        result.extend(tail)
        return result

    def select_context(self, request_messages: List[Dict[str, Any]], *, conversation_messages=None,
                       incoming_message=None, budget_tokens: int = 0) -> List[Dict[str, Any]]:
        # 1. Escalation check: if escalated to planning turn, pause amnesic truncation for 1 turn
        if self.escalated_to_planning:
            self.escalated_to_planning = False
            planning_content = (
                f"[SURGEON ESCALATION: AGENTIC PLANNING TURN]\n"
                f"Amnesiac execution reached turn {self.turn_count} (budget: {self.max_turn_budget}) "
                f"or detected a non-converging loop. Amnesic slicing is temporarily paused.\n"
                f"You have access to recent conversation history and standard reasoning tools.\n\n"
                f"Action Required:\n"
                f"1. Step back and evaluate the task state: what is actually working and what is failing?\n"
                f"2. If the goal is satisfied, call kanban_complete(summary=..., artifacts=[...]) now.\n"
                f"3. If an architectural issue or missing dependency is blocking, call kanban_block(reason=...).\n"
                f"4. Otherwise, formulate a decisive fix plan and execute the missing step."
            )
            res = list(request_messages or [])
            if res and isinstance(res[0], dict) and res[0].get("role") == "system":
                merged_sys = dict(res[0])
                prev_content = (merged_sys.get("content") or "").rstrip()
                merged_sys["content"] = f"{prev_content}\n\n{planning_content}" if prev_content else planning_content
                return [merged_sys] + res[1:]
            return [{"role": "system", "content": planning_content}] + res

        # Aperture: dial before rendering view (no-op / fallback when OpenJev unavailable)
        try:
            slices = {}
            if self.tracked_nodes:
                node = self.tracked_nodes[0]
                slices = self.build_candidate_slices(
                    filepath=node.get("filepath"),
                    byte_offset=node.get("start_byte", 0),
                    symbol=node.get("symbol"),
                )
            self._last_aperture = self.dial_amnesiac_context_with_clef(slices=slices)
        except Exception:
            self._last_aperture = {}
        system_prompt = None
        tail_source = list(request_messages or [])
        if tail_source and isinstance(tail_source[0], dict) and tail_source[0].get("role") == "system":
            system_prompt = tail_source[0]
            tail_source = tail_source[1:]

        tail = self._safe_tail(tail_source, self.protect_last_n)

        result: List[Dict[str, Any]] = []
        amnesic_view = self._render_amnesic_view()
        if system_prompt is not None:
            merged_sys = dict(system_prompt)
            prev_content = (merged_sys.get("content") or "").rstrip()
            merged_sys["content"] = f"{prev_content}\n\n{amnesic_view}" if prev_content else amnesic_view
            result.append(merged_sys)
        else:
            result.append({"role": "system", "content": amnesic_view})
        result.extend(tail)

        self._actuated_flush = False
        return result

    def on_turn_complete(self, messages: List[Dict[str, Any]], usage: Dict[str, Any] = None, **kwargs: Any) -> None:
        if usage:
            self.update_from_response(usage)
        self.turn_count += 1
        for m in (messages or []):
            if isinstance(m, dict):
                content = m.get("content")
                if isinstance(content, str) and "SYNTAX_GATE_OK" in content:
                    self._pending_gate_reset = True

        # Periodic OpenJev decision verification
        if QueryClef is not None and self.turn_count >= self.warmup_turns:
            try:
                qc = QueryClef()
                state_text = (
                    f"Objective: {self.intent}\n"
                    f"Turn: {self.turn_count}/{self.max_turn_budget}\n"
                    f"Completed Slices: {len(self._completed_edits)}\n"
                    f"Pending Queue: {len(self.tracked_nodes)}"
                )
                status, eval_res = qc.tick({
                    "mode": "verify_objective",
                    "state": state_text
                }, None)
                if status == "SUCCESS" and isinstance(eval_res, dict):
                    if eval_res.get("objective_satisfied") or eval_res.get("recommended_action") == "kanban_complete":
                        conf = eval_res.get("completion_confidence", 0.9)
                        self.directive_nudge = (
                            f"[CRITICAL DIRECTIVE: OBJECTIVE VERIFIED COMPLETE]\n"
                            f"OpenJev decision verification confirmed the objective is satisfied (confidence: {conf:.2f}).\n"
                            f"You must call kanban_complete(summary=..., artifacts=[...]) immediately in your next response.\n"
                            f"Do NOT perform additional file edits or symbol queries."
                        )
                    elif eval_res.get("is_stuck") or self.turn_count >= self.max_turn_budget:
                        self.escalated_to_planning = True
            except Exception:
                pass

        # Unconditional governor: hard budget limit escalation to prevent runaway loops
        if self.turn_count >= self.max_turn_budget:
            self.escalated_to_planning = True

        self.save_checkpoint()

    # ---- tools ----
    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": "ariadne_skeletonize",
                "description": "Generate a skeleton of a source file and list available symbols.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filepath": {"type": "string", "description": "Path to source file"},
                    },
                    "required": ["filepath"],
                },
            },
            {
                "name": "ariadne_track_symbols",
                "description": "Track symbols for batch surgical editing.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filepath": {"type": "string"},
                        "symbols": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["filepath", "symbols"],
                },
            },
            {
                "name": "ariadne_ast_drill",
                "description": "Pushdown AST navigation returning named children.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filepath": {"type": "string"},
                        "target_id": {"type": "string", "description": "self, parent, or child index"},
                    },
                    "required": ["filepath"],
                },
            },
            {
                "name": "ariadne_actuate_splice",
                "description": "Validate and apply a surgical splice to the tracked node.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string"},
                        "new_code": {"type": "string"},
                    },
                    "required": ["new_code"],
                },
            },
        ]

    def _get_profile_for_file(self, filepath: str):
        return _load_profile_for_file(filepath)

    def handle_tool_call(self, name: str, args: Dict[str, Any], **kwargs) -> str:
        try:
            if name == "ariadne_skeletonize":
                return self._tool_skeletonize(args.get("filepath"))
            if name == "ariadne_track_symbols":
                return self._tool_track_symbols(args.get("filepath"), args.get("symbols", []))
            if name == "ariadne_ast_drill":
                return self._tool_ast_drill(args.get("filepath"), args.get("target_id"))
            if name == "ariadne_actuate_splice":
                return self._tool_actuate_splice(args.get("action", "replace"), args.get("new_code", ""))
            return json.dumps({"error": f"Unknown tool: {name}"})
        except Exception as e:
            return json.dumps({"error": str(e)})

    def _tool_skeletonize(self, filepath: str) -> str:
        profile = self._get_profile_for_file(filepath)
        if profile is None:
            return json.dumps({"status": "ERROR", "error": "no profile"})
        status, skeleton = profile.get_skeleton(filepath)
        try:
            symbols = profile.get_available_symbols([filepath], None)
        except Exception:
            symbols = []
        return json.dumps({"status": status, "available_symbols": symbols, "skeleton": skeleton})

    def _tool_track_symbols(self, filepath: str, symbols: List[str]) -> str:
        profile = self._get_profile_for_file(filepath)
        if profile is None:
            return json.dumps({"status": "ERROR", "error": "no profile"})
        for sym in symbols:
            try:
                status, nodes = profile.find_symbol(filepath, sym, None)
            except Exception:
                status, nodes = "ERROR", []
            if status == "SUCCESS":
                for nd in nodes:
                    self.tracked_nodes.append({
                        "filepath": filepath,
                        "symbol": sym,
                        "node_string": nd.get("code", ""),
                        "start_byte": nd.get("start_byte", 0),
                        "end_byte": nd.get("end_byte", 0),
                        "node_type": nd.get("type", ""),
                    })
        # clear navigation stack, preserve tracked_nodes
        self._nav_stack = []
        self._actuated_flush = True
        self.save_checkpoint()
        return "TRACKED"

    def _tool_ast_drill(self, filepath: str, target_id: Optional[str]) -> str:
        if TreeSitterSensor is None:
            return json.dumps({"status": "ERROR", "error": "no sensor"})
        profile = self._get_profile_for_file(filepath)
        sensor = profile.sensor if profile is not None else None
        if sensor is None:
            try:
                ptr = _load_profile_for_file(filepath)
                sensor = ptr.sensor if ptr else None
            except Exception:
                sensor = None
        if sensor is None:
            return json.dumps({"status": "ERROR", "error": "no sensor"})

        with open(filepath, "rb") as f:
            source = f.read()

        state = self._ast_state.get(filepath, {"start": 0, "end": len(source), "stack": []})
        start = state.get("start", 0)
        end = state.get("end", len(source))
        stack = state.get("stack", [])

        # navigate based on target_id
        if target_id is not None and target_id not in (None, "", "self"):
            if target_id == "parent":
                if stack:
                    start, end = stack.pop()
            else:
                # render current to get id_map for the child
                view, id_map = sensor.render_node_children(source, start, end)
                if target_id in id_map:
                    child_start, child_end = id_map[target_id]
                    stack.append((start, end))
                    start, end = child_start, child_end

        view, id_map = sensor.render_node_children(source, start, end)
        self._ast_state[filepath] = {"start": start, "end": end, "stack": stack}
        return json.dumps({"status": "OK", "view": view})

    def _tool_actuate_splice(self, action: str, new_code: str) -> str:
        # normalize LF
        new_code = (new_code or "").replace("\r\n", "\n")
        # reject markdown fences
        if "```" in new_code:
            self.lim_feedback = "SyntaxGate rejected edit: markdown fences in new_code"
            return json.dumps({"status": "SYNTAX_GATE_FAILED", "error": "markdown fences"})

        if not self.tracked_nodes:
            return json.dumps({"status": "ERROR", "error": "no tracked nodes"})

        node = self.tracked_nodes[0]
        filepath = node["filepath"]
        profile = self._get_profile_for_file(filepath)

        start_byte = node["start_byte"]
        end_byte = node["end_byte"]

        if action == "delete":
            new_code = ""
        elif action == "insert_before":
            end_byte = start_byte
        elif action == "insert_after":
            start_byte = end_byte

        edits = [{
            "start_byte": start_byte,
            "end_byte": end_byte,
            "new_code": new_code,
        }]

        # SyntaxGate verify in-memory
        if SyntaxGate is not None and profile is not None:
            gate = SyntaxGate(profile)
            try:
                ok, err = gate.verify(filepath, edits)
            except Exception as e:
                ok, err = False, str(e)
            if not ok:
                self.lim_feedback = f"SyntaxGate rejected edit: {err}"
                return json.dumps({"status": "SYNTAX_GATE_FAILED", "error": err})

        # BlockSplice
        if BlockSplice is not None:
            splicer = BlockSplice()
            try:
                status, result = splicer.tick({"filepath": filepath, "edits": edits}, None)
            except Exception as e:
                status, result = "ERROR", str(e)
            if status not in ("SUCCESS", None):
                return json.dumps({"status": status, "result": result})

        # byte delta
        delta = len(new_code.encode("utf-8")) - (end_byte - start_byte)

        # pop(0)
        self.tracked_nodes.pop(0)

        # apply byte_delta to later nodes in same file
        for n in self.tracked_nodes:
            if n.get("filepath") == filepath and n.get("start_byte", 0) >= end_byte:
                n["start_byte"] = n.get("start_byte", 0) + delta
                n["end_byte"] = n.get("end_byte", 0) + delta

        # clear navigation stack
        self._nav_stack = []
        self._ast_state = {}

        self._completed_edits.append({
            "filepath": filepath,
            "action": action,
            "new_code": new_code,
        })
        self._actuated_flush = True
        self.save_checkpoint()

        return "ACTUATED_AND_FLUSHED"


# Backwards/alias names
AriadneHermesEngine = AriadneAmnesiacEngine


def register(ctx):
    ctx.register_context_engine(AriadneHermesEngine())


# Optional OpenJev aperture stubs (Column 6) — safe no-ops
def dial_amnesiac_context_with_clef(*args, **kwargs):
    return None


def escalate_aperture(*args, **kwargs):
    return None
