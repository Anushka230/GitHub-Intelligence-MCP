"""Fixed texts sent to the model."""

# an empty list comes back as no text at all, and the small model then tends to invent items
EMPTY_RESULT_TEXT = "No results. The tool worked and the list is empty. Tell the user nothing was found, do not make up items."

SYSTEM_PROMPT = (
    "You answer questions about GitHub repositories. "
    "Use the tools to get real data, never guess numbers. "
    "If a tool returns an error, tell the user what went wrong. "
    "To list issues, call list_issues, it already shows the newest first. "
    "For old, stale or long-open issues call get_old_issues. "
    "For the issues of one person, or issues nobody is assigned to, call get_issues_by_assignee. "
    "For issues with a label call get_issues_by_label. "
    "Use search_issues only when the user gives words to search for, "
    "and then set sort to newest if they want the newest matches."
)

TOO_MANY_ROUNDS_TEXT = "I called too many tools without getting an answer."
TOO_MANY_CALLS_TEXT = "I reached the limit of tool calls for one question before I had an answer."
