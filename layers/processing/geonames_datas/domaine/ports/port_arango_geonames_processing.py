from abc import ABC, abstractmethod

class PortArangoGeonamesProcessing(ABC):

    @abstractmethod
    def process_save_localities(self, doc):
        pass