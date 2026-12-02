from gunicorn.dirty import worker
import uuid, time
from domaine.ports.postgres_port import PortIngestion
from domaine.ports.seaweed_port import PortSeaweedIngestion
from exceptions.exceptions import DomainException


class ServiceScrapingMagnetVideo:
    def __init__(self, port_postgres: PortIngestion, port_seaweed: PortSeaweedIngestion, producer):
        self.port_postgres = port_postgres
        self.port_seaweed = port_seaweed
        self.producer=producer
        self.worker = worker

    def service_handler_received_file_from_flask(self, doc):
        file_names = []
        for k, v in doc.items():
            if k not in ["url_youtube", "magnet", 'torrent_url']:
                for elt in v:
                    name = f"{k}-file-{uuid.uuid4().hex[:15]}-{int(time.time())}"
                    if self.port_seaweed.save_file_to_seaweed(elt, k, name, 'file'):
                        self.port_postgres.save_ingestion_postgres_file(name, k, "done")
                        payload = {'name': name, 'type': k, 'destination': 'processing', 'bucket': 'file'}
                        file_names.append(payload)
            elif k == "url_youtube":
                name = f"{k}-youtube-{uuid.uuid4().hex[:15]}-{int(time.time())}"
                self.port_postgres.save_ingestion_postgres_url(v, name)
                payload = {'name': name, 'type': k, 'destination' : 'scrapping', 'bucket': 'youtube'}
                file_names.append(payload)
            elif k == "magnet":
                name = f"{k}-magnet-{uuid.uuid4().hex[:15]}-{int(time.time())}"
                if not self.port_postgres.check_exists_magnet(v):
                    self.port_postgres.save_ingestion_postgres_magnet(v)
                    payload = {'magnet': v, 'type': k, 'destination': 'torrent', 'bucket': 'torrents', 'name': name}
                    file_names.append(payload)
                else:
                    raise DomainException("Ce magnet est déjà ajouté dans la base de données !")
            elif k == "torrent_url":
                check_torrent = self.port_postgres.check_exists_torrent(v['url'])
                if not check_torrent:
                    self.port_postgres.save_ingestion_postgres_torrent(v)
                    payload = {'url_torrent': v['url'], 'type': k, 'destination': 'scrapping'}
                    file_names.append(payload)
                else:
                    raise DomainException("Cette url est déjà ajoutée dans la base de données !")

        self.producer.send_kafka_event("ingestion-uploaded-via-flask", file_names)