"""Register_Schema model, Schema_Validator and YAML serialiser."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationError,
    model_validator,
)
from pydantic_core import InitErrorDetails, PydanticCustomError

MAX_SCHEMA_BYTES = 102_400
MAX_PAISA = 999_999_999_999
_RULE_ERROR = "schema_rule"
_CROSS_ERROR = "schema_cross_rule"
_VALUE_ERROR_PREFIX = "Value error, "

PaisaDefault = Annotated[StrictInt, Field(ge=0, le=MAX_PAISA)]


class ColumnType(StrEnum):
    TEXT = "text"
    INTEGER_MONEY = "integer_money"
    DATE = "date"
    ENUM = "enum"


class LanguageHint(StrEnum):
    URDU = "urdu"
    ROMAN_URDU = "roman_urdu"
    ENGLISH = "english"


class Column(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    type: ColumnType
    values: list[str] | None = None
    aliases: dict[str, list[str]] | None = None
    default: PaisaDefault | None = None
    example: PaisaDefault | None = None

    @model_validator(mode="after")
    def _check_type_rules(self) -> Column:
        problems: list[tuple[tuple[str, ...], str]] = []
        if self.type is ColumnType.ENUM:
            problems.extend(self._enum_problems())
        elif self.values is not None:
            problems.append((("values",), f"column '{self.name}': 'values' is only allowed for enum columns"))
        if self.type is not ColumnType.ENUM and self.aliases is not None:
            problems.append((("aliases",), f"column '{self.name}': 'aliases' is only allowed for enum columns"))
        if self.type is not ColumnType.INTEGER_MONEY:
            for field in ("default", "example"):
                if getattr(self, field) is not None:
                    problems.append(
                        ((field,), f"column '{self.name}': '{field}' is only allowed for integer_money columns")
                    )
        if problems:
            raise _rule_error("Column", problems)
        return self

    def _enum_problems(self) -> list[tuple[tuple[str, ...], str]]:
        vals = self.values
        if vals is None or not 1 <= len(vals) <= 100:
            return [(("values",), f"column '{self.name}': enum needs 1 to 100 values")]
        out: list[tuple[tuple[str, ...], str]] = []
        seen: set[str] = set()
        for i, v in enumerate(vals):
            if not 1 <= len(v) <= 64:
                out.append((("values", str(i)), f"column '{self.name}': enum value must be 1 to 64 characters"))
            if v in seen:
                out.append((("values", str(i)), f"column '{self.name}': duplicate enum value '{v}'"))
            seen.add(v)
        out.extend(self._alias_problems(vals))
        return out

    def _alias_problems(self, vals: list[str]) -> list[tuple[tuple[str, ...], str]]:
        if not self.aliases:
            return []
        out: list[tuple[tuple[str, ...], str]] = []
        value_keys = {enum_match_key(v): v for v in vals}
        owners: dict[str, str] = {}
        for value, words in self.aliases.items():
            if value not in vals:
                out.append((("aliases", value), f"column '{self.name}': alias key '{value}' is not an allowed value"))
                continue
            for word in words:
                problem = self._alias_problem(value, word, value_keys, owners)
                if problem:
                    out.append((("aliases", value), problem))
        return out

    def _alias_problem(
        self, value: str, word: str, value_keys: dict[str, str], owners: dict[str, str]
    ) -> str | None:
        if not 1 <= len(word) <= 64:
            return f"column '{self.name}': alias '{word}' must be 1 to 64 characters"
        key = enum_match_key(word)
        other = value_keys.get(key)
        if other is not None and other != value:
            return f"column '{self.name}': alias '{word}' of '{value}' matches the allowed value '{other}'"
        if key in owners:
            return f"column '{self.name}': alias '{word}' is repeated (already an alias of '{owners[key]}')"
        owners[key] = value
        return None

    def enum_lookup(self) -> dict[str, str]:
        """Enum_Match_Key -> allowed value, from values and aliases. Ambiguous keys are left out."""
        found: dict[str, set[str]] = {}
        for v in self.values or []:
            found.setdefault(enum_match_key(v), set()).add(v)
        for v, words in (self.aliases or {}).items():
            for w in words:
                found.setdefault(enum_match_key(w), set()).add(v)
        return {k: next(iter(vs)) for k, vs in found.items() if k and len(vs) == 1}


def enum_match_key(text: str) -> str:
    """Enum_Match_Key: surrounding whitespace removed, then casefolded."""
    return text.strip().casefold()


def _rule_error(
    title: str, problems: list[tuple[tuple[Any, ...], str]], kind: str = _RULE_ERROR
) -> ValidationError:
    details = [
        InitErrorDetails(type=PydanticCustomError(kind, msg), loc=loc, input=None)
        for loc, msg in problems
    ]
    return ValidationError.from_exception_data(title, details)


def _cross_problems(data: Any) -> list[tuple[tuple[Any, ...], str]]:
    """Cross-field rules, computed on raw data so they run even when other fields are invalid."""
    if not isinstance(data, dict):
        return []
    out: list[tuple[tuple[Any, ...], str]] = []
    columns = data.get("columns")
    names: dict[str, str | None] = {}
    seen: set[str] = set()
    if isinstance(columns, list):
        for i, col in enumerate(columns):
            if not isinstance(col, dict) or not isinstance(col.get("name"), str):
                continue
            name = col["name"]
            if name in seen:
                out.append((("columns", i, "name"), f"duplicate column name '{name}'"))
            seen.add(name)
            names.setdefault(name, col.get("type") if isinstance(col.get("type"), str) else None)
    hints = data.get("language_hints")
    if isinstance(hints, list):
        seen_h: set[Any] = set()
        for i, h in enumerate(hints):
            if isinstance(h, (str, int)) and h in seen_h:
                out.append((("language_hints", i), f"language hint '{h}' is repeated"))
            if isinstance(h, (str, int)):
                seen_h.add(h)
    money = [n for n, t in names.items() if t == ColumnType.INTEGER_MONEY.value]
    total_of = data.get("total_of")
    if len(money) > 1 and total_of is None:
        out.append((("total_of",), f"total_of is required when there is more than one money column ({', '.join(money)})"))
    elif total_of is not None and total_of not in money:
        out.append((("total_of",), f"total_of '{total_of}' must name an integer_money column"))
    return out


class RegisterSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=200)
    columns: list[Column] = Field(min_length=1, max_length=50)
    language_hints: list[LanguageHint] = Field(default_factory=list, max_length=3)
    total_of: str | None = None

    @model_validator(mode="after")
    def _check_cross_rules(self) -> RegisterSchema:
        problems = _cross_problems(self.model_dump(mode="json"))
        if problems:
            raise _rule_error("RegisterSchema", problems, _CROSS_ERROR)
        return self


class SchemaError(BaseModel):
    path: str
    message: str
    line: int | None = None


class SchemaValidation(BaseModel):
    schema_: RegisterSchema | None = None
    errors: list[SchemaError] = Field(default_factory=list)


def _fail(path: str, message: str, line: int | None = None) -> SchemaValidation:
    return SchemaValidation(schema_=None, errors=[SchemaError(path=path, message=message, line=line)])


def _column_name(data: Any, loc: tuple[Any, ...]) -> str | None:
    if len(loc) >= 2 and loc[0] == "columns" and isinstance(loc[1], int):
        cols = data.get("columns") if isinstance(data, dict) else None
        if isinstance(cols, list) and loc[1] < len(cols) and isinstance(cols[loc[1]], dict):
            name = cols[loc[1]].get("name")
            return name if isinstance(name, str) else None
    return None


def _describe(data: Any, err: Any) -> SchemaError:
    loc = tuple(err["loc"])
    msg = str(err["msg"]).removeprefix(_VALUE_ERROR_PREFIX)
    if loc and loc[-1] == "type" and "input" in err:
        msg = f"{msg} (got {err['input']!r})"
    name = _column_name(data, loc)
    if name is not None and f"'{name}'" not in msg:
        msg = f"column '{name}': {msg}"
    return SchemaError(path=".".join(str(p) for p in loc), message=msg, line=None)


def validate_schema_yaml(text: str) -> SchemaValidation:
    """Parse and validate a YAML Register_Schema, collecting every error."""
    if not text.strip():
        return _fail("", "document is empty")
    if len(text.encode("utf-8", errors="surrogatepass")) > MAX_SCHEMA_BYTES:
        return _fail("", "document is larger than 100 KB (102400 bytes)")
    try:
        data = yaml.safe_load(text)
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        line = mark.line + 1 if mark is not None else None
        return _fail("", f"malformed YAML: {exc.problem or exc.context or 'syntax error'}", line)
    except yaml.YAMLError as exc:
        return _fail("", f"malformed YAML: {exc}")
    if data is None:
        return _fail("", "document is empty")
    if not isinstance(data, dict):
        return _fail("", "top level of the document is not a mapping")

    errors: list[SchemaError] = []
    schema: RegisterSchema | None = None
    try:
        schema = RegisterSchema.model_validate(data)
    except ValidationError as exc:
        # Cross-field rules are reported from raw data below, so skip their model-level copies.
        errors.extend(_describe(data, e) for e in exc.errors() if e["type"] != _CROSS_ERROR)
    errors.extend(
        SchemaError(path=".".join(str(p) for p in loc), message=msg, line=None)
        for loc, msg in _cross_problems(data)
    )
    if errors:
        return SchemaValidation(schema_=None, errors=errors)
    return SchemaValidation(schema_=schema, errors=[])


def dump_schema_yaml(schema: RegisterSchema) -> str:
    """Serialise a Register_Schema to YAML that validate_schema_yaml accepts."""
    return yaml.safe_dump(
        schema.model_dump(mode="json", exclude_none=True),
        allow_unicode=True,
        sort_keys=False,
    )
