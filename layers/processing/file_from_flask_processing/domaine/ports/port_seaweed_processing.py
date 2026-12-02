from abc import ABC, abstractmethod


class PortSeaweedProcessingFileFromFlask(ABC):
    @abstractmethod
    def process_getting_file_by_name(self, doc):
        pass


    @abstractmethod
    def clean_update_processed_file(self, doc):
        pass

    @abstractmethod
    def process_save_processed_text(self, doc):
        pass

