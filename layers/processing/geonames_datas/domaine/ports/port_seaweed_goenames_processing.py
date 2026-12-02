from abc import ABC, abstractmethod

class PortSeaweedGeonamesProcessing(ABC):
    @abstractmethod
    def process_getting_file(self, name, bucket):
        pass

    @abstractmethod
    def process_cleaning_file(self, doc):
        pass
