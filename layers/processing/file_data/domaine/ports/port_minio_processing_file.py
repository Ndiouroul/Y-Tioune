from abc import ABC, abstractmethod

class PortMinioProcessingFile(ABC):
    @abstractmethod
    def process_getting_uploaded_file(self, name):
        pass

    @abstractmethod
    def clean_processed_file(self, doc):
        pass