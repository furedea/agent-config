# Models and Construction

## Classes

- Plain classes (not dataclasses or pydantic): define `__slots__`.
- Internal Value Objects: `@dataclass(frozen=True, slots=True)` — do not hand-write `__slots__`. Check
    domain invariants in `__post_init__`, not types.
- Use pydantic only at boundaries that parse untrusted input (API, JSON, config files); do not pass
    boundary models into the domain.
- Resolve routine representation choices from existing dependencies and nearby code; ask only when a
    material dependency or compatibility decision is not covered by the request.

## Construction Placement

Pure construction (`from_X`, `parse_X`, `create_X`, `make_X`) is a classmethod alternative constructor
(e.g. `SWEInstance.from_dict`); construction involving I/O (network, file system) is a module-level
function (e.g. `load_instance`, returning `SWEInstance.from_dict(row)`), keeping the Value Object pure and
testable.

## Pydantic

Boundary schemas inherit one shared base class, placed next to the boundary models (e.g.
`schemas/base.py`; the location is not fixed). Parse JSON with `Model.model_validate_json(...)`.

```python
import pydantic


class FrozenBaseModel(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(
        frozen=True, extra="forbid", strict=True, validate_default=True, revalidate_instances="always"
    )
```

## Enums

- Use `Enum`/`StrEnum` for fixed choices instead of raw string literals or dict maps; convert user input
    strings to Enum early, then map through Enum values.
- Prefer `StrEnum` when values are serialized or user-facing.
