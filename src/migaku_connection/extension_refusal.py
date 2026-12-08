from ..user_text import EXTENSION_REFUSED


class ExtensionRefusal(str):
    """
    A request the extension answered with an error code instead of a result.
    It is the text the user reads, so a dialog that shows any error it gets as text shows this one too, and its
    `code` says why.
    """

    def __new__(cls, code):
        refusal = super().__new__(cls, EXTENSION_REFUSED)
        refusal.code = code
        return refusal
