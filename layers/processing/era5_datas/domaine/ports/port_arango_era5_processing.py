from abc import ABC, abstractmethod

class PortArangoEra5Processing(ABC):
    @abstractmethod
    def process_getting_localities(self):
        pass

    @abstractmethod
    def process_update_localities_data_meteo(self, name):
        pass
