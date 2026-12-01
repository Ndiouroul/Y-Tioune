from abc import ABC, abstractmethod


class PortArangoSignup(ABC):
    @abstractmethod
    def insert_admin(self, dto):
        pass