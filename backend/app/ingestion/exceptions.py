"""Domain exceptions for the ingestion pipeline.

Plain exceptions — no FastAPI/HTTP knowledge here. The API layer is
responsible for translating these into HTTP responses.
"""


class IngestionError(Exception):
    """Base class for all ingestion-pipeline errors."""


class UnsupportedFileTypeError(IngestionError):
    pass


class FileTooLargeError(IngestionError):
    pass


class ParsingError(IngestionError):
    pass


class DocumentNotFoundError(IngestionError):
    pass
