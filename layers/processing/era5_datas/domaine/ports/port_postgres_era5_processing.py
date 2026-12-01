from abc import ABC, abstractmethod

class PortPostgresEra5ProcessingData(ABC):
    @abstractmethod
    def process_getting_era5_data(self):
        pass

    @abstractmethod
    def proces_update_data_era5_state(self, doc):
        pass