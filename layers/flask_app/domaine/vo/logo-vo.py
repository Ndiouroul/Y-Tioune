import re
from exceptions.exceptions import DomainException


class Logo:
    ALLOWED_EXTENSIONS = r'^.+\.(png|jpg|jpeg|svg|webp)$'
    ALLOWED_MIME_TYPES = [
        "image/png",
        "image/jpeg",
        "image/svg+xml",
        "image/webp"
    ]

    def __init__(self, filename, mime_type):
        if not re.match(self.ALLOWED_EXTENSIONS, filename.lower()):
            raise DomainException("Format de fichier non supporté")

        if mime_type not in self.ALLOWED_MIME_TYPES:
            raise DomainException("Type MIME invalide")

        self.filename = filename
        self.mime_type = mime_type