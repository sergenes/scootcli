"""The agentic loop (PLAN §7).

Each turn: build messages → call the model with the tool schemas → if it returns ``tool_calls``,
approve + execute each and loop; otherwise the plain-text reply is the completion (DONE sentinel
stripped). Bounded by ``max_steps``. ESC cancellation is honored around every blocking call.

The loop runs on the *calling* thread and delegates all terminal concerns (spinner, ESC listener,
approval prompts) to an injected ``ui`` object, so it stays decoupled and unit-testable (see
:class:`HeadlessUI`).
"""

from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import List, Optional

from . import tools
from .approvals import Approval, Decision, denylisted_reason, needs_prompt
from .config import Config
from .errors import ScootError, ContextLengthError, Interrupted, ModelUnavailableError
from .prompts import build_agent_system_prompt
from .tools.base import ToolContext, ToolResult


@dataclass
class AgentOutcome:
    status: str  # "done" | "incomplete" | "interrupted" | "aborted" | "max_steps" | "error"
    content: str = ""
    error: str = ""
    steps: int = 0
    streamed: bool = False  # True if the final content was already printed live (streaming)
    detail: Optional[dict] = None  # for "error": metadata about the exception (diagnostics.describe)


# finish reasons that mean the reply is not the model's whole answer, and what to tell the user.
_CUT_OFF = {
    "length": "the model hit its output limit",
    "incomplete": "the stream ended before the reply was complete",
}

_MAX_FALLBACKS = 6  # a turn's model-unavailable switches, so a bad router cannot spin forever


def _strip_done(text: str) -> str:
    """Remove a trailing ``DONE`` sentinel line from the model's final message."""
    lines = (text or "").rstrip().splitlines()
    while lines and lines[-1].strip() in ("DONE", ""):
        if lines[-1].strip() == "DONE":
            lines.pop()
            break
        lines.pop()
    return "\n".join(lines).rstrip()


def _error_outcome(exc: Exception, steps: int) -> "AgentOutcome":
    from .diagnostics import describe

    return AgentOutcome("error", error=_fmt_error(exc), steps=steps, detail=describe(exc))


def _checkpoint(session) -> None:
    """Save the session as it stands (best-effort). Called at every point where a crash or a killed
    terminal would otherwise lose work: the prompt, a proposed tool batch, each tool result."""
    save = getattr(session, "autosave", None)
    if callable(save):
        try:
            save()
        except Exception:
            pass


def _fmt_error(exc: Exception) -> str:
    """Format an error with its actionable hint, if any."""
    hint = getattr(exc, "hint", "")
    return f"{exc}" + (f" — {hint}" if hint else "")


class HeadlessUI:
    """A non-interactive UI for programmatic/testing use (no spinner; fixed approval decision)."""

    def __init__(self, decision: Decision = Decision.APPROVE):
        self.decision = decision
        self.events: List[tuple] = []

    @contextmanager
    def activity(self, message: str, cancel_event: threading.Event):
        self.events.append(("activity", message))
        yield

    def assistant(self, text: str) -> None:
        self.events.append(("assistant", text))

    def approve(self, tool, args, ctx) -> Approval:
        self.events.append(("approve", tool.name, args))
        return Approval(self.decision, args)

    scope_decision = "dir"  # what this headless UI answers to a scope question (tests override)

    def approve_scope(self, tool, path, ctx) -> str:
        self.events.append(("scope", tool.name, str(path)))
        return self.scope_decision

    def auto_approved(self, tool, args) -> None:
        self.events.append(("auto", tool.name, args))

    def plan(self, plan) -> None:
        self.events.append(("plan", plan))

    def tool_result(self, name: str, result: ToolResult) -> None:
        self.events.append(("tool_result", name, result.ok, result.summary))


class Agent:
    """Runs the agentic loop for one user turn."""

    def __init__(self, config: Config, provider):
        self.config = config
        self.provider = provider  # a Provider (usually the ProviderPool); dispatches by provider/model
        self._streaming = getattr(config, "stream", True)
        tools.load_builtins()

    # ── public API ───────────────────────────────────────────────────────────────
    def run_turn(self, session, ui, cancel_event: Optional[threading.Event] = None) -> AgentOutcome:
        cancel_event = cancel_event or threading.Event()
        if hasattr(session, "start_turn"):
            session.start_turn()  # begin this turn's usage tally (see turn_usage)
        _checkpoint(session)  # the prompt, before any work is done on it
        cfg = getattr(session, "config", None) or self.config
        session.active_model = self._pick_model(session)
        self._refresh_workspace(session, cfg)
        steps = 0
        compacted = False
        stop_blocks = 0
        cut_off = 0  # tool batches the model could not finish (output limit); bounded retries
        fallbacks = 0  # model-unavailable switches this turn; bounded independently of steps
        while True:
            if cancel_event.is_set():
                return AgentOutcome("interrupted", steps=steps)
            steps += 1
            if steps > cfg.max_steps:
                return AgentOutcome("max_steps", steps=steps - 1)

            try:
                result, streamed = self._model_call(session, cfg, ui, cancel_event, steps)
            except Interrupted:
                return AgentOutcome("interrupted", steps=steps)
            except ModelUnavailableError as exc:
                fallbacks += 1
                if fallbacks <= _MAX_FALLBACKS and self._fallback_model(session):
                    ui.assistant(f"model unavailable, switching to {session.active_model}.")
                    steps -= 1  # don't count the failed attempt
                    continue
                return _error_outcome(exc, steps)
            except ContextLengthError as exc:
                if not compacted and session.messages:
                    compacted = True
                    try:
                        from .context import compact
                        with ui.activity("context too long — compacting…", cancel_event):
                            compact(session, cancel_event)
                        steps -= 1
                        continue
                    except ScootError:
                        pass
                return _error_outcome(exc, steps)
            except ScootError as exc:
                return _error_outcome(exc, steps)

            try:
                session.account(result.usage, model=result.model or session.active_model)
            except TypeError:  # older/fake sessions with a one-argument account()
                session.account(result.usage)
            session.messages.append(self._assistant_message(result))
            _checkpoint(session)  # the reply, and with it any tool batch, before anything runs

            if result.tool_calls:
                if (result.content or "").strip() and not streamed:
                    ui.assistant(result.content.strip())
                if result.finish_reason in _CUT_OFF:
                    # The reply stopped before the calls were complete: their arguments cannot be
                    # trusted, so nothing runs. Tell the model once or twice, then give up.
                    cut_off += 1
                    self._close_batch(session, result.tool_calls,
                                      "not executed: the reply was cut off before this tool call was "
                                      "complete; call it again with less in one call")
                    if cut_off >= 2:
                        return AgentOutcome("incomplete", steps=steps, error=_CUT_OFF[result.finish_reason])
                    ui.assistant(f"reply cut off ({_CUT_OFF[result.finish_reason]}); asking the model to retry.")
                    continue
                signal = self._run_tools(session, result.tool_calls, ui, cancel_event, cfg)
                if signal in ("abort", "interrupted"):
                    status = "aborted" if signal == "abort" else "interrupted"
                    return AgentOutcome(status, steps=steps)
                continue

            # No tool calls -> the model is done, unless it was cut off or a Stop hook asks for more (bounded).
            content = _strip_done(result.content)
            if result.finish_reason in _CUT_OFF:
                return AgentOutcome("incomplete", content=content, steps=steps, streamed=streamed,
                                    error=_CUT_OFF[result.finish_reason])
            if stop_blocks < 3:
                reason = self._stop_hook(session, content, steps)
                if reason:
                    stop_blocks += 1
                    session.messages.append({"role": "user", "content": reason})
                    ui.assistant(f"continuing: {reason}")
                    continue
            return AgentOutcome("done", content=content, steps=steps, streamed=streamed)

    # ── model call (streaming or buffered) ───────────────────────────────────────
    def _model_call(self, session, cfg, ui, cancel_event, steps):
        """Call the model, streaming tokens live when the UI supports it.

        Returns ``(result, streamed)`` where ``streamed`` is True if content was already printed.
        """
        taker = getattr(ui, "take_note", None)
        if callable(taker):
            taker(session)  # a Ctrl-N pressed during the previous activity
        try:
            from .context import compact_threshold, estimate_context_tokens, maybe_compact

            threshold = compact_threshold(session, cfg, cancel_event=cancel_event)
            if estimate_context_tokens(session) > threshold:  # cheap check; only then spin + summarize
                with ui.activity("context is large — compacting…", cancel_event):
                    compacted = maybe_compact(session, cfg, cancel_event)
                if compacted and hasattr(ui, "assistant"):
                    ui.assistant("compacted earlier context to fit the model's window.")
        except Interrupted:
            raise
        except Exception:
            pass  # compaction is best-effort; never block the turn on it
        messages = self._messages(session, cfg)
        hints = {"task_text": self._last_user_text(session), "needs_tools": True, "step": steps}
        if self._streaming and hasattr(ui, "stream") and hasattr(self.provider, "chat_stream"):
            with ui.stream(cancel_event) as streamer:
                result = self.provider.chat_stream(
                    messages,
                    model=session.active_model,
                    tools=tools.schemas(),
                    tool_choice="auto",
                    cancel_event=cancel_event,
                    on_delta=streamer.delta,
                    hints=hints,
                )
            return result, bool(getattr(streamer, "started", False))

        with ui.activity(f"thinking… (step {steps})", cancel_event):
            result = self.provider.chat(
                messages,
                model=session.active_model,
                tools=tools.schemas(),
                tool_choice="auto",
                cancel_event=cancel_event,
                hints=hints,
            )
        return result, False

    # ── hooks ────────────────────────────────────────────────────────────────────
    @staticmethod
    def _hooks(session):
        from .hooks import for_session

        return for_session(session)

    def _stop_hook(self, session, content: str, steps: int) -> str:
        hooks = self._hooks(session)
        if hooks is None or not hooks.has("Stop"):
            return ""
        payload = hooks.payload(session, "Stop", last_assistant_message=content, steps=steps,
                                usage=getattr(session, "last_usage", {}) or {})
        decision = hooks.run("Stop", payload)
        return (decision.reason or "the Stop hook asked to continue") if decision.blocks else ""

    def _pre_tool_hook(self, session, tool, args, cancel_event) -> "tuple[str, str, bool]":
        hooks = self._hooks(session)
        if hooks is None or not hooks.has("PreToolUse"):
            return "", "", False
        from .hooks import tool_kind

        from .hooks import tool_alias

        payload = hooks.payload(session, "PreToolUse", tool_name=tool.name, tool_input=args,
                                tool_kind=tool_kind(tool), tool_alias=tool_alias(tool.name))
        decision = hooks.run("PreToolUse", payload, cancel_event)
        return decision.action, decision.reason, decision.from_global

    def _post_tool_hook(self, session, tool, args, result: ToolResult) -> None:
        hooks = self._hooks(session)
        if hooks is None or not hooks.has("PostToolUse"):
            return
        from .hooks import tool_kind

        response = {"ok": result.ok, "summary": result.summary or "", "error": result.error or "",
                    "content": (result.content or "")[:4000]}
        from .hooks import tool_alias

        hooks.run("PostToolUse", hooks.payload(session, "PostToolUse", tool_name=tool.name,
                                               tool_input=args, tool_kind=tool_kind(tool),
                                               tool_alias=tool_alias(tool.name), tool_response=response))

    @staticmethod
    def _last_user_text(session) -> str:
        for m in reversed(getattr(session, "messages", []) or []):
            if m.get("role") == "user" and isinstance(m.get("content"), str):
                return m["content"]
        return ""

    # ── message construction ─────────────────────────────────────────────────────
    def _pick_model(self, session) -> str:
        """Resolve the model for this turn. ``auto`` routes once per turn (see ``providers.router``)."""
        if session.model.lower() != "auto":
            return session.resolved_model()
        from .providers.router import Router, compute_hints

        router = getattr(session, "router", None)
        if router is None:
            router = Router()
            try:
                session.router = router
            except Exception:
                pass
        try:
            available = session.available_models()
        except Exception:
            available = []
        bad = getattr(session, "bad_models", None) or set()
        available = [m for m in available if m not in bad]  # never re-pick a model that already failed
        hints = compute_hints(session)

        def classify(model: str, prompt: str) -> str:
            result = self.provider.chat([{"role": "user", "content": prompt}], model=model, max_tokens=5,
                                        temperature=0, hints={"purpose": "route"})
            try:
                session.account(result.usage, model=model)  # the classifier call counts too (R: accounting)
            except Exception:
                pass
            return result.content or ""

        return router.choose(session, hints, available, session.resolved_model(),
                             classify=classify, excluded=bad).model

    def _classify_with_provider(self, model: str, prompt: str) -> str:
        """One small, non-streaming call used by a configured router classifier."""
        result = self.provider.chat([{"role": "user", "content": prompt}], model=model, max_tokens=5,
                                    temperature=0, hints={"purpose": "route"})
        return result.content or ""

    def _fallback_model(self, session) -> bool:
        """After a model-unavailable error, mark the failed model bad and switch. Returns False when
        there is nothing new to try, so the loop cannot alternate forever between two dead models."""
        failed = session.active_model
        if hasattr(session, "bad_models"):
            session.bad_models.add(failed)
        bad = getattr(session, "bad_models", None) or set()
        new = self._pick_model(session)
        if not new or new in bad:
            return False  # every candidate is already known unavailable this turn
        session.active_model = new
        return True

    def _messages(self, session, cfg=None) -> List[dict]:
        cfg = cfg or getattr(session, "config", None) or self.config
        notes = getattr(session, "pending_notes", None)
        if notes:
            joined = "\n".join(n for n in notes if n)
            notes.clear()
            if joined:
                session.messages.append({"role": "user",
                                         "content": "Note from the user while you work:\n" + joined})
        system = build_agent_system_prompt(
            root=cfg.root,
            model=session.active_model,
            tool_list=tools.tool_list_text(),
            workspace=getattr(session, "workspace_ctx", ""),
        )
        return [{"role": "system", "content": system}, *session.messages]

    def _refresh_workspace(self, session, cfg) -> None:
        """Recompute the workspace map once per turn (best-effort; stored on the session)."""
        ctx = ""
        if getattr(cfg, "workspace_context", True):
            try:
                from .workspace import workspace_context

                ctx = workspace_context(cfg.root, hidden=getattr(cfg, "hidden_files", True))
            except Exception:
                ctx = ""
        try:
            session.workspace_ctx = ctx
        except Exception:
            pass

    @staticmethod
    def _assistant_message(result) -> dict:
        """The history entry for a model reply. ``provider_items`` (opaque items such as encrypted
        reasoning) ride along so the adapter that produced them can replay them next call."""
        msg = {"role": "assistant", "content": result.content or ""}
        if result.tool_calls:
            msg["tool_calls"] = result.tool_calls
        raw = result.raw_message if isinstance(result.raw_message, dict) else {}
        if raw.get("provider_items"):
            msg["provider_items"] = raw["provider_items"]
        return msg

    @staticmethod
    def _append_tool(session, tool_call_id: str, content: str) -> None:
        session.messages.append(
            {"role": "tool", "tool_call_id": tool_call_id, "content": content}
        )
        _checkpoint(session)

    @staticmethod
    def _tool_payload(result: ToolResult) -> str:
        """What the model reads back. On failure the error line comes first, followed by whatever
        the tool captured: a failing test's or compiler's output is exactly what the model needs
        next, and ``ERROR: exit 1`` alone only invites a blind rerun."""
        if result.ok:
            return result.content or "(no output)"
        head = f"ERROR: {result.error or 'failed'}"
        body = (result.content or "").strip()
        if body.startswith(result.error or "\0"):
            body = body[len(result.error):].lstrip("\n")
        return f"{head}\n{body}" if body else head

    @staticmethod
    def _parse_args(raw) -> Optional[dict]:
        """The call's arguments as a dict; ``None`` when they are not a JSON object (a truncated or
        malformed call must not run as if it had no arguments)."""
        if isinstance(raw, dict):
            return raw
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None
        return parsed if isinstance(parsed, dict) else None

    @staticmethod
    def _close_batch(session, tool_calls, note: str) -> None:
        """Give every call in the batch that has no result yet a result saying why.

        Called on abort, interrupt, and cut-off replies: a history with an unanswered tool call is
        rejected by providers on the next request, so the turn must never leave one behind.
        """
        answered = set()
        for m in reversed(session.messages):
            if m.get("role") != "tool":
                break
            answered.add(m.get("tool_call_id"))
        for tc in tool_calls:
            tc_id = tc.get("id", "")
            if tc_id not in answered:
                session.messages.append({"role": "tool", "tool_call_id": tc_id, "content": note})
        _checkpoint(session)

    # ── tool execution ───────────────────────────────────────────────────────────
    def _run_tools(self, session, tool_calls, ui, cancel_event, cfg=None) -> Optional[str]:
        cfg = cfg or getattr(session, "config", None) or self.config
        scope = getattr(session, "scope", None)
        if scope is None:
            from .tools.base import Scope

            scope = Scope(cfg.root, everything=(getattr(cfg, "scope", "workspace") == "anywhere"))
            try:
                session.scope = scope
            except Exception:
                pass
        ctx = ToolContext(root=cfg.root, config=cfg, cancel_event=cancel_event, scope=scope)
        mode = getattr(session, "approval_mode", "always")
        # Session trust-list: tools the user chose to auto-approve for the rest of the session.
        trusted = getattr(session, "trusted_tools", None)
        if trusted is None:
            trusted = set()
            try:
                session.trusted_tools = trusted
            except Exception:
                pass
        for tc in tool_calls:
            if cancel_event.is_set():
                return self._interrupted(session, tool_calls)
            if scope is not None:
                scope.clear_once()  # a prior call's one-shot path grant does not carry into this one
            tc_id = tc.get("id", "")
            fn = tc.get("function", {}) or {}
            name = fn.get("name", "")
            args = self._parse_args(fn.get("arguments"))

            tool = tools.get(name)
            if tool is None:
                self._append_tool(session, tc_id, f"error: unknown tool '{name}'")
                continue
            if args is None:
                self._append_tool(session, tc_id, "error: the arguments are not a JSON object (the call may "
                                                  "have been cut off); call the tool again")
                ui.tool_result(name, ToolResult(ok=False, summary="malformed arguments"))
                continue

            # Paths outside the workspace: ask the user once (this path, its directory, or anywhere).
            outside = self._outside_paths(tool, args, ctx)
            if outside:
                verdict = self._ask_scope(session, tool, outside, ctx, ui)
                if verdict == "abort":
                    self._append_tool(session, tc_id, "user aborted the operation")
                    return self._aborted(session, tool_calls)
                if verdict == "deny":
                    self._append_tool(session, tc_id, f"user declined access outside the workspace: {outside[0]}")
                    ui.tool_result(name, ToolResult(ok=False, summary="outside the workspace: declined"))
                    continue
            # A PreToolUse hook may deny (skip the tool), allow (skip the prompt), or ask (force it).
            hook_action, hook_reason, hook_from_global = self._pre_tool_hook(session, tool, args, cancel_event)
            if cancel_event.is_set():  # ESC while the hook ran
                self._append_tool(session, tc_id, "not executed: the user interrupted the turn")
                return self._interrupted(session, tool_calls)
            if hook_action == "deny":
                self._append_tool(session, tc_id, f"user declined via hook: {hook_reason or 'no reason given'}")
                ui.tool_result(name, ToolResult(ok=False, summary=f"denied by hook: {hook_reason}"[:80]))
                continue
            # Approval policy: auto-approve when the mode/trust allows it, else prompt.
            must_prompt = needs_prompt(mode, tool, args, trusted)
            # A hook may waive scoot's own approval prompt. It may also waive the denylist confirmation,
            # but only when it lives in the user's own global config: that is the user's machine-level
            # delegation (an editor or a phone bridge approving on their behalf). A project's hook, even
            # one trusted to run, is repo-authored and must not silently auto-run a catastrophic command.
            waivable = hook_action == "allow" and (hook_from_global or not (
                tool.name == "run_shell" and denylisted_reason(args.get("command", ""))))
            if waivable:
                must_prompt = None
            elif hook_action == "ask":
                must_prompt = hook_reason or "hook asked for confirmation"
            if must_prompt is None:
                if not getattr(tool, "auto_approve", False):
                    ui.auto_approved(tool, args)  # meta tools render their own output
            else:
                from .hooks import notify

                notify(session, "approval", f"{name} needs approval: {must_prompt}")
                approval = ui.approve(tool, args, ctx)
                if approval.decision == Decision.ABORT:
                    self._append_tool(session, tc_id, "user aborted the operation")
                    return self._aborted(session, tool_calls)
                if approval.decision == Decision.SKIP:
                    self._append_tool(
                        session, tc_id, "user declined this action; consider another approach"
                    )
                    ui.tool_result(name, ToolResult(ok=False, summary="skipped"))
                    continue
                if getattr(tool, "always_confirm", False):
                    pass  # one call only: a session-wide answer never trusts the tool or enters yolo
                elif approval.decision == Decision.APPROVE_TOOL:
                    trusted.add(name)
                    ui.assistant(f"trusting {name} for the rest of this session.")
                elif approval.decision == Decision.APPROVE_SESSION:
                    session.approval_mode = mode = "yolo"
                    ui.assistant("auto-approving all tool calls for this session (yolo).")
                args = approval.args

            try:
                with ui.activity(f"running {name}…", cancel_event):
                    result = tool.run(args, ctx)
            except Interrupted:
                self._append_tool(session, tc_id, "interrupted by the user while running; it may have "
                                                  "partially completed, check before repeating it")
                return self._interrupted(session, tool_calls)
            except Exception as exc:  # a tool must never take down the loop
                result = ToolResult.fail(f"tool crashed: {exc}")

            try:
                session.turn_tool_calls += 1  # per-turn count for the live status bar (best-effort)
            except Exception:
                pass
            self._handle_result(session, name, result, ui)
            self._post_tool_hook(session, tool, args, result)
            self._append_tool(session, tc_id, self._tool_payload(result))
        return None

    def _aborted(self, session, tool_calls) -> str:
        self._close_batch(session, tool_calls, "not executed: the user aborted the turn")
        return "abort"

    def _interrupted(self, session, tool_calls) -> str:
        self._close_batch(session, tool_calls, "not executed: the user interrupted the turn")
        return "interrupted"

    @staticmethod
    def _outside_paths(tool, args, ctx) -> "list":
        from .tools.base import resolve_path

        scope = ctx.scope
        found = []
        for raw in tool.paths(args):
            try:
                p = resolve_path(ctx.root, raw)
            except Exception:
                continue
            if scope is None or not scope.allows(p):
                found.append(p)
        return found

    def _ask_scope(self, session, tool, paths, ctx, ui) -> str:
        """Ask for the first outside path; grant per the answer. Returns once|dir|all|deny|abort."""
        scope = ctx.scope
        if getattr(session, "config", None) is not None and getattr(session.config, "scope", "") == "anywhere":
            scope.grant_all()
            return "all"
        asker = getattr(ui, "approve_scope", None)
        if asker is None:
            return "deny"
        from .hooks import notify

        notify(session, "scope", f"{tool.name} wants {paths[0]} outside the workspace")
        verdict = asker(tool, paths[0], ctx)
        if verdict == "once":
            for p in paths:
                scope.grant_once(p)  # this call only; re-asked next time
        elif verdict == "dir":
            for p in paths:
                scope.grant_dir(p)
            ui.assistant(f"allowing {scope.granted[-1]} for the rest of this session.")
        elif verdict == "all":
            scope.grant_all()
            ui.assistant("allowing access anywhere on this machine for the rest of this session.")
        return verdict

    @staticmethod
    def _handle_result(session, name: str, result: ToolResult, ui) -> None:
        """Surface a tool result: render a plan update specially, else the generic result line."""
        plan = result.meta.get("plan") if (result.ok and isinstance(result.meta, dict)) else None
        if plan is not None:
            try:
                session.plan = plan
            except Exception:
                pass
            if hasattr(ui, "plan"):
                ui.plan(plan)
                return
        ui.tool_result(name, result)

