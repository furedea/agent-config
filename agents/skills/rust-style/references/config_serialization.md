# Config and Serialization

- Use typed structs for project-owned config. Use `serde(deny_unknown_fields)` only where
    unknown input keys should be rejected — never for external-tool-owned config files.
- Keep serialized field naming consistent with `#[serde(rename_all = "...")]`. Use
    `#[serde(default)]` for optional input fields that have stable defaults, and
    `#[serde(skip_serializing_if = "Option::is_none")]` when absent values should not appear in
    output. Use `#[serde(flatten)]` sparingly, because it makes schemas less explicit.
- Separate fully generated files from user-owned files that receive managed updates. Do not
    overwrite user-owned or external-tool-owned config files wholesale: update only the keys
    owned by the project, preserve unknown keys, and use a format-preserving edit strategy when
    comments, ordering, and unknown future keys must be preserved.
- Use stable ordering for generated output when review diffs or tests depend on order.
