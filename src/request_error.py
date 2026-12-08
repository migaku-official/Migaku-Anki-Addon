import json


class RequestError(Exception):
    """
    A request a route does not carry out, answered with an HTTP status, an error code and the details the client needs.

    Errors are codes, which the client turns into text in the user's language.
    """

    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.code = code
        self.details = details

    def answer(self):
        return {"error": self.code, **self.details}


def json_object(body: bytes) -> dict:
    """
    The JSON object a request's body holds, or raises RequestError naming the body.
    """
    try:
        request = json.loads(body)
    except (ValueError, RecursionError):
        raise invalid("body")
    if not isinstance(request, dict):
        raise invalid("body")
    return request


def invalid(part, **details):
    """
    A request that cannot be read, with `part` naming the piece that is wrong.
    """
    return RequestError(400, "invalid_request", part=part, **details)
