"""Record GitHub Copilot trajectories from SDK hooks and live session events."""

import asyncio
from collections import Counter, defaultdict

from copilot import CopilotClient, PermissionNoResult
from opentelemetry import trace
from opentelemetry._logs import SeverityNumber
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind
from reference_shared import (
    flush_and_shutdown,
    mock_server_host_port,
    reference_event_logger,
    reference_tracer,
    setup_otel,
)
from trajectory_mock import REVIEW_PROMPT, local_model


def trajectory(session_id, agent_id=None):
    return {
        "gen_ai.conversation.id": session_id,
        "gen_ai.trajectory.id": f"{session_id}:{agent_id}" if agent_id else session_id,
        "gen_ai.trajectory.root_id": session_id,
    }


async def run_trajectories(work, env, url):
    started = []
    tracer = reference_tracer()
    agents = {}

    def emit(agent_id, attributes):
        reference_event_logger().emit(
            event_name="gen_ai.trajectory.started",
            severity_number=SeverityNumber.INFO,
            context=trace.set_span_in_context(agents[agent_id]),
            attributes=attributes,
        )
        started.append(attributes["gen_ai.trajectory.id"])

    async def on_session_start(data, invocation):
        if data["source"] in ("new", "startup"):
            emit(None, trajectory(data["sessionId"]))

    async def on_subagent_start(data, invocation):
        session_id = data["sessionId"]
        agent_id = data["agentId"]
        attributes = trajectory(session_id, agent_id)
        attributes["gen_ai.agent.name"] = data["agentName"]
        if parent := data.get("parentAgentId"):
            # Copilot uses the session ID for the top-level agent.
            attributes["gen_ai.trajectory.parent_id"] = session_id if parent == session_id else f"{session_id}:{parent}"
        if description := data.get("agentDescription"):
            attributes["gen_ai.agent.description"] = description
        emit(agent_id, attributes)

    async def invoke(session, prompt):
        session_id = session.session_id
        provider = options["provider"]
        host, port = mock_server_host_port(provider["base_url"])
        tools = {}
        calls = {}
        usage = defaultdict(Counter)

        def on_event(event):
            # Parallel reviewers share a session stream. Each event identifies its own agent.
            agent_id = event.agent_id
            data = event.data
            ids = trajectory(session_id, agent_id)
            match event.type.value:
                case "model.call_start":
                    calls[agent_id] = tracer.start_span(
                        f"chat {data.model}",
                        kind=SpanKind.CLIENT,
                        context=trace.set_span_in_context(agents[agent_id]),
                        attributes={
                            **ids,
                            "gen_ai.operation.name": "chat",
                            "gen_ai.provider.name": provider["type"],
                            "gen_ai.request.model": data.model,
                            "server.address": host,
                            "server.port": port,
                        },
                    )
                case "assistant.usage":
                    tokens = {
                        "gen_ai.usage.input_tokens": data.input_tokens,
                        "gen_ai.usage.output_tokens": data.output_tokens,
                    }
                    usage[agent_id].update(tokens)
                    agents[agent_id].set_attributes(usage[agent_id])
                    agents[agent_id].set_attribute("gen_ai.response.finish_reasons", [data.finish_reason])
                    calls[agent_id].set_attributes(
                        {
                            **tokens,
                            "gen_ai.response.id": data.api_call_id,
                            "gen_ai.response.model": data.response_model,
                            "gen_ai.response.finish_reasons": [data.finish_reason],
                        }
                    )
                case "model.call_finished":
                    calls.pop(agent_id).end()
                case "tool.execution_start":
                    tools[data.tool_call_id] = tracer.start_span(
                        f"execute_tool {data.tool_name}",
                        context=trace.set_span_in_context(agents[agent_id]),
                        attributes={
                            **ids,
                            "gen_ai.operation.name": "execute_tool",
                            "gen_ai.tool.name": data.tool_name,
                            "gen_ai.tool.type": "function",
                            "gen_ai.tool.call.id": data.tool_call_id,
                        },
                    )
                case "subagent.started":
                    tool = tools[data.tool_call_id]
                    tool.set_attribute("gen_ai.transfer.mode", "return_to_caller")
                    tool.set_attribute("gen_ai.transfer.target.name", data.agent_name)
                    agents[agent_id] = tracer.start_span(
                        f"invoke_agent {data.agent_name}",
                        context=trace.set_span_in_context(tool),
                        attributes={
                            **ids,
                            "gen_ai.operation.name": "invoke_agent",
                            "gen_ai.agent.name": data.agent_name,
                            "gen_ai.agent.description": data.agent_description,
                            "gen_ai.request.model": data.model,
                        },
                    )
                case "subagent.completed":
                    agents.pop(agent_id).end()
                case "tool.execution_complete":
                    tools.pop(data.tool_call_id).end()

        attributes = {
            **trajectory(session_id),
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.invocation.root": True,
            "gen_ai.request.model": options["model"],
        }
        with tracer.start_as_current_span("invoke_agent", attributes=attributes) as agent:
            agents[None] = agent
            unsubscribe = session.on(on_event)
            try:
                await session.send_and_wait(prompt, timeout=20)
            finally:
                unsubscribe()
                agents.pop(None)
        assert not (agents or calls or tools)

    config = str(work.parent / "config")
    env.update(COPILOT_HOME=config, COPILOT_TELEMETRY="off")
    options = dict(
        model="claude-sonnet-4.6",
        provider={"type": "anthropic", "base_url": url, "api_key": "local-test"},
        hooks={"on_session_start": on_session_start, "on_subagent_start": on_subagent_start},
        on_permission_request=lambda request, invocation: PermissionNoResult(),
        enable_config_discovery=False,
        available_tools=["task"],
        custom_agents=[
            {"name": "editor", "description": "Reviews wording.", "prompt": "Check the wording.", "tools": []},
            {
                "name": "translator",
                "description": "Reviews translations.",
                "prompt": "Check the translation.",
                "tools": [],
            },
        ],
    )

    def new_client():
        return CopilotClient(
            working_directory=str(work), base_directory=config, use_logged_in_user=False, env=env, log_level="error"
        )

    client = new_client()
    try:
        empty = await client.create_session(**options)
        await empty.disconnect()
        session = await client.create_session(**options)
        session_id = session.session_id
        if started:
            raise AssertionError("Opening a session should not start a trajectory")
        await invoke(session, "Say hello.")
        if started != [session_id]:
            raise AssertionError("The first prompt should start the session trajectory")
        await invoke(session, REVIEW_PROMPT)
        if len(started) != 3 or len(set(started)) != 3:
            raise AssertionError("Only the two reviewers should start trajectories on the follow-up")
    finally:
        await client.stop()

    client = new_client()
    try:
        session = await client.resume_session(session_id, **options)
        await invoke(session, "Say it again.")
        if session.session_id != session_id or len(started) != 3:
            raise AssertionError("Resuming should continue the existing trajectory")
    finally:
        await client.stop()

    return started


def main():
    tp, lp, mp = setup_otel()
    spans = InMemorySpanExporter()
    tp.add_span_processor(SimpleSpanProcessor(spans))
    try:
        with local_model() as (work, env, url):
            root, *children = asyncio.run(run_trajectories(work, env, url))
        operations = defaultdict(Counter)
        for span in spans.get_finished_spans():
            attrs = span.attributes
            assert attrs["gen_ai.trajectory.root_id"] == root
            operations[attrs["gen_ai.trajectory.id"]][attrs["gen_ai.operation.name"]] += 1
        assert operations[root] == {"invoke_agent": 3, "chat": 4, "execute_tool": 2}
        for child in children:
            assert operations[child] == {"invoke_agent": 1, "chat": 1}
    finally:
        flush_and_shutdown(tp, lp, mp)


if __name__ == "__main__":
    main()
