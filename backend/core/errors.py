"""Domain error carrying an HTTP status; mapped to a JSON response in main.py."""


class ApiError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def not_found(what: str = "Resource") -> ApiError:
    return ApiError(404, f"{what} not found")


def forbidden(detail: str) -> ApiError:
    return ApiError(403, detail)


def conflict(detail: str) -> ApiError:
    return ApiError(409, detail)


def bad_request(detail: str) -> ApiError:
    return ApiError(400, detail)
