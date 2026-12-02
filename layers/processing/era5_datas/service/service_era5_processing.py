from era5_datas.domaine.ports.port_postgres_era5_processing import PortPostgresEra5ProcessingData
from era5_datas.domaine.ports.port_seaweed_era5_processing import PortSeaweedEra5Processing
from era5_datas.domaine.ports.port_arango_era5_processing import PortArangoEra5Processing


class ServiceEra5Processing:
    def __init__(self,
                 port_postgres: PortPostgresEra5ProcessingData,
                 port_seaweed: PortSeaweedEra5Processing,
                 port_arango: PortArangoEra5Processing,
                 worker, producer
                 ):
        self.port_postgres = port_postgres
        self.port_seaweed = port_seaweed
        self.port_arango = port_arango
        self.worker = worker
        self.producer=producer

    def service_era5_processing(self):
        data_selected_info = self.port_postgres.process_getting_era5_data()
        print(f"{len(data_selected_info)}")
        if data_selected_info:
            file_era5_selected = self.port_seaweed.process_getting_era5_file(data_selected_info)
            localities = self.port_arango.process_getting_localities()
            result = self.worker.worker_era5_processing(localities, file_era5_selected)
            self.port_arango.process_update_localities_data_meteo(result)
            self.port_postgres.proces_update_data_era5_state(result['name_seaweed'])
