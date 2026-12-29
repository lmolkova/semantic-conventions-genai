"""Record trajectory starts from Claude CLI and SDK hooks."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import anyio
from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, ClaudeSDKClient, HookMatcher, ResultMessage
from opentelemetry._logs import SeverityNumber
from reference_shared import flush_and_shutdown, reference_event_logger, setup_otel
from trajectory_mock import REVIEW_PROMPT, local_model


async def run_session(work, roots, prompts, *, resume=None, fork=False, reviewers=False):
    # The Python SDK does not register SessionStart callbacks. The CLI runs this
    # command on connection, even if the client never submits a prompt.
    pending = work.parent / "session-start.json"
    command = [sys.executable, str(Path(__file__).with_name("session_start.py").resolve())]
    hook = {"type": "command", "command": subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)}
    started = []

    async def on_prompt(data, tool_use_id, context):
        if not pending.exists():
            return {}
        start = json.loads(pending.read_text(encoding="utf-8"))
        pending.unlink()
        session_id = data["session_id"]
        if start["session_id"] != session_id:
            raise AssertionError("SessionStart and UserPromptSubmit disagree on the session ID")
        if start["source"] not in ("startup", "fork"):
            return {}

        attributes = {"gen_ai.conversation.id": session_id, "gen_ai.trajectory.id": session_id}
        if start["source"] == "startup":
            roots[session_id] = session_id
        elif options.resume:
            attributes["gen_ai.trajectory.parent_id"] = options.resume
            if options.resume in roots:
                roots[session_id] = roots[options.resume]
        if session_id in roots:
            attributes["gen_ai.trajectory.root_id"] = roots[session_id]
        reference_event_logger().emit(
            event_name="gen_ai.trajectory.started", severity_number=SeverityNumber.INFO, attributes=attributes
        )
        started.append(session_id)
        return {}

    async def on_subagent(data, tool_use_id, context):
        session_id = data["session_id"]
        trajectory_id = f"{session_id}:{data['agent_id']}"
        # Only direct children run here. The hook omits a nested worker's parent.
        attributes = {
            "gen_ai.conversation.id": session_id,
            "gen_ai.trajectory.id": trajectory_id,
            "gen_ai.trajectory.parent_id": session_id,
        }
        if session_id in roots:
            attributes["gen_ai.trajectory.root_id"] = roots[session_id]
        if options.agents and data["agent_type"] in options.agents:
            attributes["gen_ai.agent.name"] = data["agent_type"]
            attributes["gen_ai.agent.description"] = options.agents[data["agent_type"]].description
        reference_event_logger().emit(
            event_name="gen_ai.trajectory.started", severity_number=SeverityNumber.INFO, attributes=attributes
        )
        started.append(trajectory_id)
        return {}

    agents = {
        "editor": AgentDefinition(description="Reviews wording.", prompt="Check the wording.", tools=[]),
        "translator": AgentDefinition(description="Reviews translations.", prompt="Check the translation.", tools=[]),
    }
    options = ClaudeAgentOptions(
        cwd=work,
        model="claude-sonnet-4-6",
        tools=["Agent"] if reviewers else [],
        allowed_tools=[f"Agent({name})" for name in agents] if reviewers else [],
        permission_mode="default",
        agents=agents if reviewers else None,
        max_turns=4,
        resume=resume,
        fork_session=fork,
        setting_sources=[],
        settings=json.dumps({"hooks": {"SessionStart": [{"hooks": [hook]}]}}),
        env={"SESSION_START_PATH": str(pending)},
        hooks={
            "UserPromptSubmit": [HookMatcher(hooks=[on_prompt])],
            "SubagentStart": [HookMatcher(hooks=[on_subagent])],
        },
    )
    session_id = None
    async with ClaudeSDKClient(options=options) as client:
        for prompt in prompts:
            await client.query(prompt)
            async for message in client.receive_response():
                if isinstance(message, ResultMessage):
                    if message.is_error:
                        raise RuntimeError(message.result)
                    if session_id is not None and message.session_id != session_id:
                        raise AssertionError("A follow-up changed the session ID")
                    session_id = message.session_id

    if not prompts:
        if started or not pending.exists():
            raise AssertionError("An empty session should fire SessionStart without starting a trajectory")
        pending.unlink()
        return None
    if session_id is None or pending.exists():
        raise RuntimeError("Missing session result or first prompt hook")
    expected = int(fork or resume is None) + (2 if reviewers else 0)
    if len(started) != expected or len(set(started)) != expected:
        raise AssertionError(f"Expected {expected} distinct trajectory starts, got {started}")
    return session_id


async def run_trajectories(work):
    roots = {}
    await run_session(work, roots, [])
    root = await run_session(work, roots, ["Say hello.", "Say it again in French."])
    resumed = await run_session(work, roots, ["What did you just say?"], resume=root)
    if resumed != root:
        raise AssertionError("Resuming changed the session ID")
    fork = await run_session(work, roots, [REVIEW_PROMPT], resume=root, fork=True, reviewers=True)
    nested = await run_session(work, roots, ["Try another greeting."], resume=fork, fork=True)
    if len({root, fork, nested}) != 3 or roots.get(nested) != root:
        raise AssertionError("Forks should have distinct IDs and share the original root")


def main():
    tp, lp, mp = setup_otel()
    try:
        with local_model() as (work, env, url):
            env.update(
                CLAUDE_CONFIG_DIR=str(work.parent / "config"),
                CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
                CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
                ANTHROPIC_BASE_URL=url,
                ANTHROPIC_API_KEY="local-test",
            )
            with patch.dict(os.environ, env, clear=True):
                anyio.run(run_trajectories, work)
    finally:
        flush_and_shutdown(tp, lp, mp)


if __name__ == "__main__":
    main()
