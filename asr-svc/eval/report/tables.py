"""One Markdown table row, shared by the summary and the limits document."""


def markdown_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"
