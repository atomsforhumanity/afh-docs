"""A model's JSON Schema, for the example site."""


def thing_schema() -> dict[str, object]:
    return {
        "title": "Thing",
        "type": "object",
        "properties": {"n": {"type": "integer"}},
    }
