from abc import ABC, abstractmethod

class PortSeaweedIngestion(ABC):
    @abstractmethod
    def save_file_to_seaweed(self, path, type, code_name, bucket):
        pass