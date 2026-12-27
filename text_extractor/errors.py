# text_extractor/errors.py
class TooManyPages(RuntimeError):
    """Far more pages than any form or receipt has; reading them could use up the computer's memory."""


class PDFPasswordRequired(RuntimeError):
    """The PDF is encrypted and needs a password to open (or the given one is wrong)."""

    def __init__(self, wrong_password=False):
        super().__init__("wrong password" if wrong_password else "password required")
        self.wrong_password = wrong_password
