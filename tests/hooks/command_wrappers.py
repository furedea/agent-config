"""Wrapper commands, with option values, that run the command after them; the command guard must see through each."""

WRAPPERS = (
    "nohup",
    "env A=1",
    "timeout 5",
    "stdbuf -o0",
    "setsid",
    "unbuffer",
    "ionice -c3",
    "busybox",
    "nice -n 5",
    "sudo",
    "doas",
    "taskset 1",
    "chrt -i 0",
    "flock /tmp/l",
    "watch -x",
    "xargs",
    "time",
    "command",
)
