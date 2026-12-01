from abc import ABC, abstractmethod


class PortArangoProcessing(ABC):
    @abstractmethod
    def process_saving_conversation(self, doc):
        pass