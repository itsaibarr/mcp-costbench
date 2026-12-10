# Monty check: WorkBench results inside FastMCP CodeMode

Question: can code in FastMCP's Monty sandbox, which CodeMode uses for `execute`, read what WorkBench's tools return?
If not, the CodeMode arm would need output schemas the other arms do not get, and that asymmetry would have to be
recorded.

Run on 2026-12-10 with FastMCP 4.2.7 and pydantic-monty 1.7.0: one read tool per WorkBench domain, called from
`execute` on a fresh server, its result passed to `json.loads` inside the sandbox
([`monty_check.py`](monty_check.py), no model call).

| Tool | Result in the sandbox -> after `json.loads` |
|---|---|
| `company_directory_find_email_address` | str -> list |
| `calendar_search_events` | str -> list |
| `email_search_emails` | str -> list |
| `customer_relationship_manager_search_customers` | str -> list |
| `project_management_search_tasks` | str -> list |
| `analytics_engaged_users_count` | str -> dict |

Result: passed. Every tool returns a JSON string and `json` is importable in Monty, so the CodeMode arm gets the same
tool descriptions as the other arms and no output schemas. Code in the sandbox must call `json.loads` itself:
`call_tool` returns the text, not the parsed value.
