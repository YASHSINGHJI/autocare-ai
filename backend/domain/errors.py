class Problem(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class InvalidActionArguments(Problem):
    def __init__(self, issues: list[dict[str, str]]):
        super().__init__(422, "invalid_request", "One or more action arguments are invalid.")
        self.issues = issues


def validation_issues(errors, known_fields, *, prefix=()):
    # Unknown keys can contain private input, so report schema field names only.
    issues = []
    for error in errors[:16]:
        path = tuple(part if part in known_fields else "<unknown>" for part in error["loc"])
        issues.append({"path": ".".join((*prefix, *path)), "type": error["type"]})
    return issues
