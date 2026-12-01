from abc import ABC, abstractmethod

class PortPostgresGeonamesProcessing(ABC):
    @abstractmethod
    def get_geonames_country(self):
        pass

    @abstractmethod
    def update_geonames_country_state(self, name):
        pass
