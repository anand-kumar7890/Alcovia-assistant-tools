"""One error type for every refusal. The HTTP layer turns it into {"ok": false, ...}."""

CODES = {"forbidden", "not_found", "invalid_request", "needs_clarification"}


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        assert code in CODES
        super().__init__(message)
        self.code = code
        self.message = message
