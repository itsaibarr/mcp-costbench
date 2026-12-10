"""mcp-costbench: measure what an LLM agent costs over MCP tools, and how fast and how well it works.

Two agent designs ("arms") run on the same requests, tools and model:

- the tool-calling loop (`LoopArm`): one model call per round, the model sees every tool result;
- the program writer (`ProgramArm`): one model call writes a Python program over the tools, the host runs it.

Requests run in pairs, records keep every model call's token counts, and the report gives paired success
differences and cost and time ratios with template-clustered bootstrap intervals.
"""

__version__ = "1.0.0"
