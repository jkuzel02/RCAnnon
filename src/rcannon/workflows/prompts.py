"""Load packaged prompt templates using importlib.resources."""

from importlib.resources import files


def load_prompt(relative_path: str) -> str:
    """Read a UTF-8 prompt file from the rcannon.prompts package."""
    resource = files("rcannon.prompts").joinpath(*relative_path.split("/"))
    return resource.read_text(encoding="utf-8")
