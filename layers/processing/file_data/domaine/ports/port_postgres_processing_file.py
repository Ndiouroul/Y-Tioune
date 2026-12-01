from abc import ABC, abstractmethod

class PortPostgresProcessingFile(ABC):
    @abstractmethod
    def process_getting_uploaded_file(self):
        pass

    @abstractmethod
    def process_update_state_processing_file(self, doc):
        pass