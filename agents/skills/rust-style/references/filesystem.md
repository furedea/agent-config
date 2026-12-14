# Filesystem Operations

- Use `Path` and `PathBuf` for paths. Do not build paths with string concatenation.
- Treat source tree traversal and symlink creation as separate behaviors. Do not follow
    symlinks while traversing source trees unless the behavior is explicitly required and
    tested; the ast-grep rule `rs_no_follow_links` bans `.follow_links(true)` on
    `WalkDir`/`WalkBuilder`. For manual traversal, use `DirEntry::file_type()` instead of
    `Path::is_dir()` when symlink behavior matters, skip symlinks, and sort collected paths so
    the order is deterministic.
- Keep file-writing operations behind small functions that are easy to test with temporary
    directories.
- Distinguish files fully owned by the project from files also modified by users or external
    tools before writing (see [Config and serialization](config_serialization.md) for
    managed-key updates).
- Prefer writing to a temporary file and replacing the target when partial writes would be
    harmful; never overwrite such a target in place.
