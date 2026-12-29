"""One source of truth for the advertised schema and the runtime authorization check."""

import tomllib
from pathlib import Path
from typing import Annotated, Self

from mcp.types import Tool
from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
Choice = Annotated[str, Field(min_length=1)]
Choices = Annotated[list[Choice], Field(min_length=1)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Bounds(StrictModel):
    min: int
    max: int

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.min > self.max:
            raise ValueError("Inverted integer bounds")
        return self


class Grant(StrictModel):
    description: Annotated[str, Field(min_length=1, max_length=500)]
    arguments: dict[Name, Choices | Bounds]

    @model_validator(mode="after")
    def unique_choices(self) -> Self:
        for rule in self.arguments.values():
            if isinstance(rule, list) and len(set(rule)) != len(rule):
                raise ValueError("Duplicate argument choices")
        return self

    def tool(self, name: str) -> Tool:
        properties = {}
        for key, rule in self.arguments.items():
            if isinstance(rule, Bounds):
                properties[key] = {"type": "integer", "minimum": rule.min, "maximum": rule.max}
            else:
                properties[key] = {"type": "string", "enum": rule}
        return Tool(
            name=name,
            description=self.description,
            input_schema={
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            },
        )

    def denial(self, arguments: dict[str, object]) -> str | None:
        if arguments.keys() - self.arguments.keys():
            return "extra_argument"
        if self.arguments.keys() - arguments.keys():
            return "missing_argument"
        for key, rule in self.arguments.items():
            value = arguments[key]
            if isinstance(rule, Bounds):
                # In Python, True is an int. On the wire it must never be ticket 1.
                if type(value) is not int or not rule.min <= value <= rule.max:
                    return "invalid_integer"
            elif not isinstance(value, str) or value not in rule:
                return "outside_scope"
        return None


class Policy(StrictModel):
    tools: Annotated[dict[Name, Grant], Field(min_length=1)]

    def catalog(self) -> list[Tool]:
        return [grant.tool(name) for name, grant in sorted(self.tools.items())]

    @classmethod
    def load(cls, path: Path) -> Self:
        with path.open("rb") as stream:
            return cls.model_validate(tomllib.load(stream))
