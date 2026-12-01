from abc import ABC, abstractmethod

class PortMionioIngestion(ABC):
    @abstractmethod
    def save_file_to_minio(self, path, type, code_name, bucket):
        pass