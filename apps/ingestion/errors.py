class IngestionError(Exception):
    """An expected problem with the source or its data; the message is meant for the operator."""


class DownloadError(IngestionError):
    pass


class ArchiveError(IngestionError):
    pass


class ParseError(IngestionError):
    pass
