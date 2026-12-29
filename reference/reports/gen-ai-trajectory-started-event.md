# Trajectory Started Event

> **[Semantic Convention](../../docs/gen-ai/registry/events/gen_ai.trajectory.started.md)**

## Required

| Attribute | Supporting Libraries |
| --- | --- |
| gen_ai.trajectory.id | [claude-agent-sdk], [github-copilot-sdk] |

## Recommended

| Attribute | Supporting Libraries |
| --- | --- |
| gen_ai.agent.description | [claude-agent-sdk], [github-copilot-sdk] |
| gen_ai.agent.id | (none) |
| gen_ai.agent.name | [claude-agent-sdk], [github-copilot-sdk] |
| gen_ai.agent.version | (none) |
| gen_ai.conversation.id | [claude-agent-sdk], [github-copilot-sdk] |
| gen_ai.trajectory.parent_id | [claude-agent-sdk], [github-copilot-sdk] |
| gen_ai.trajectory.root_id | [claude-agent-sdk], [github-copilot-sdk] |

[claude-agent-sdk]: ../scenarios/claude-agent-sdk/trajectory.py
[github-copilot-sdk]: ../scenarios/github-copilot-sdk/scenario.py
