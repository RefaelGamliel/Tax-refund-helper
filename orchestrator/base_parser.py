from abc import ABC, abstractmethod
from typing import Any


class BaseParser(ABC):
    """A parser receives extracted pages (see text_extractor) and returns a model object."""

    @abstractmethod
    def parse(self, pages: list, source_file: str) -> Any:
        ...
