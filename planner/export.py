import textwrap

WIDTH = 78
STATUSES = (("OPEN", "[ ]"), ("IN_PROGRESS", "[~]"), ("COMPLETE", "[x]"))


def _banner(text):
    line = "+" + "-" * (WIDTH - 2) + "+"
    return [line, "| " + text.ljust(WIDTH - 4) + " |", line]


def _wrap(text, indent):
    return textwrap.wrap(text, WIDTH, initial_indent=indent, subsequent_indent=indent)


def render_board(board, team, tasks, users, exported_at):
    """Build the text view of a board.

    `users` maps user id to user record; `tasks` is in creation order.
    """
    counts = {status: 0 for status, _ in STATUSES}
    for task in tasks:
        counts[task["status"]] += 1
    total = len(tasks)
    percent = counts["COMPLETE"] * 100 // total if total else 0
    filled = percent * 30 // 100

    lines = _banner(f"BOARD: {board['name']}")
    lines += [
        f"Team        : {team['name']}",
        f"Status      : {board['status']}",
        f"Created     : {board['creation_time']}",
    ]
    if board.get("end_time"):
        lines.append(f"Closed      : {board['end_time']}")
    if board["description"]:
        lines += _wrap(f"Description : {board['description']}", "")
    lines += [
        f"Progress    : [{'#' * filled}{'-' * (30 - filled)}] {percent}% "
        f"({counts['COMPLETE']} of {total} tasks complete)",
        "",
    ]

    for status, marker in STATUSES:
        lines.append(f"== {status} ({counts[status]}) ".ljust(WIDTH, "="))
        group = [t for t in tasks if t["status"] == status]
        if not group:
            lines.append("   (none)")
        for task in group:
            user = users[task["user_id"]]
            lines.append(f" {marker} {task['title']}")
            lines.append(f"       Assigned to : {user['display_name']} (@{user['name']})")
            lines.append(f"       Created     : {task['creation_time']}")
            if task["description"]:
                lines += _wrap(task["description"], "       ")
        lines.append("")

    if tasks:
        lines.append("== WORKLOAD ".ljust(WIDTH, "="))
        lines.append(f"   {'Assignee':<30}{'Open':>8}{'In prog.':>10}{'Done':>8}")
        per_user = {}
        for task in tasks:
            per_user.setdefault(task["user_id"], dict.fromkeys(counts, 0))[task["status"]] += 1
        for user_id, c in per_user.items():
            name = users[user_id]["display_name"][:28]
            lines.append(
                f"   {name:<30}{c['OPEN']:>8}{c['IN_PROGRESS']:>10}{c['COMPLETE']:>8}"
            )
        lines.append("")

    lines.append(f"Exported at {exported_at}")
    return "\n".join(lines) + "\n"
