class DomainException(Exception):
    """Base pour toutes les exceptions métier"""
    code = "DOMAIN_ERROR"
    message = "Une erreur métier est survenue"

    def __init__(self, message=None):
        if message:
            self.message = message
        super().__init__(self.message)


class DomainExceptionPositive(Exception):
    """Base pour toutes les exceptions métier"""
    code = "DOMAIN_OK"
    message = "Validation par exception"

    def __init__(self, message=None):
        if message:
            self.message = message
        super().__init__(self.message)


