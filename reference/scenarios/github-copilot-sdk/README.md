# github-copilot-sdk

The GitHub Copilot SDK runs the agent loop in the Copilot CLI and exposes
session and subagent hooks.

| Operation | Should be instrumented here | Status |
| --- | --- | --- |
| trajectory start | Yes, on the first prompt and when a subagent starts | ✅ Implemented |
| invoke_agent | Yes, for the main agent and each reviewer | ✅ Implemented |
| execute_tool | Yes, the caller delegates through the task tool | ✅ Implemented |
| inference (`chat`) | Yes, the CLI reports model calls for each agent | ✅ Implemented |
