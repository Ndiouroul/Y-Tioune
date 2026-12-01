from abc import ABC, abstractmethod


class PortIngestion(ABC):
    @abstractmethod
    def save_ingestion_postgres_file(self,nom, type_data, dowmload):
        pass

    @abstractmethod
    def save_ingestion_postgres_url(self, url, nom):
        pass

    @abstractmethod
    def save_ingestion_postgres_magnet(self, magnet):
        pass

    @abstractmethod
    def save_ingestion_postgres_torrent(self, torrent):
        pass

    @staticmethod
    def check_exists_torrent(torrent):
        pass

    @staticmethod
    def check_exists_magnet(magnet):
        pass

class PortLogin(ABC):
    @abstractmethod
    def login(self, doc):
        pass

class PortPotsgresSignup(ABC):
    @abstractmethod
    def signup(self, doc):
        pass

    @abstractmethod
    def check_admin(self, email, pseudo):
        pass