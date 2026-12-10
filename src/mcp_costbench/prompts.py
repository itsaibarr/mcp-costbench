"""Prompt text for the program writer. The wording is the paper's; changing it changes what is measured."""

PROGRAM_RULES = """You complete the user's request by writing ONE Python program, run once, with no human in the loop.
Each function below calls a tool and returns its parsed JSON result (list, dict or str); a failing call raises ToolError.
Look up what you need, decide with if/for in code, then act. `datetime`, `timedelta`, `re` and `json` are available;
no imports. Reply with only a ```python block: short code, no comments, no print. If nothing should be done, the
program is `pass`."""

TERSE = " Write it tersely: positional arguments, short variable names, no blank lines."

SHAPES_HEADER = "Tool results seen in earlier requests (learned, may be incomplete):\n"

REPAIR = (
    "The program raised {error}. Tool calls it made, in order, with results:\n{calls}\n"
    "Write a new program that finishes the request from the current state; do not repeat writes that already succeeded."
)

REVIEW = (
    "The program finished without changing anything. Tool calls it made, in order, with results:\n{calls}\n"
    "If the request still needs an action (for example a lookup came back empty or in an unexpected form, or a value "
    "was missing), write a new program that completes it. If nothing should be done, the program is `pass`."
)
