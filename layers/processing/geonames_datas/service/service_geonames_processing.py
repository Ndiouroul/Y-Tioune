from geonames_datas.domaine.ports.port_postgres_geonames_processing import PortPostgresGeonamesProcessing
from geonames_datas.domaine.ports.port_seaweed_goenames_processing import PortSeaweedGeonamesProcessing
from geonames_datas.domaine.ports.port_arango_geonames_processing import PortArangoGeonamesProcessing


class ServiceGeonamesDataProcessing:
    def __init__(self, port_postgres: PortPostgresGeonamesProcessing,
                 port_seaweed: PortSeaweedGeonamesProcessing,
                 port_arango: PortArangoGeonamesProcessing,
                 worker
                 ):
        self.port_postgres = port_postgres
        self.port_seaweed = port_seaweed
        self.port_arango = port_arango
        self.worker = worker

    def service_geonames_processing(self):
        info_geoname = self.port_postgres.get_geonames_country()
        if not info_geoname or info_geoname['processing'] is not 'done':
            data_ = self.port_seaweed.process_getting_file(info_geoname['name_seaweed'], 'geonames')
            res_worker = self.worker.worker_geonames_processing(data_)
            print(f"{len(res_worker)}, {type(res_worker)}")
            self.port_arango.process_save_localities(res_worker)
            self.port_postgres.update_geonames_country_state(info_geoname['name_seaweed'])