"""A command conflict reported to a first-act client."""


class ActOneConflict(Exception):
    def __init__(
        self, code: str, detail: str, *, current_version: int | None = None
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.current_version = current_version
