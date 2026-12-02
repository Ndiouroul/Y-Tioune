from file_from_flask_processing.domaine.ports.port_postgres_processing import PortPostgresProcessingYoutubeVideo
from file_from_flask_processing.domaine.ports.port_postgres_processing import PortPostgresProcessingFileFromFlask
from geonames_datas.domaine.ports.port_postgres_geonames_processing import PortPostgresGeonamesProcessing
from era5_datas.domaine.ports.port_postgres_era5_processing import PortPostgresEra5ProcessingData


class AdapterPostgresProcessingYoutubeVideo(PortPostgresProcessingYoutubeVideo):
    def __init__(self, conn, executor):
        self.conn = conn
        self.executor = executor

    def process_selecting_video_torrent(self, doc):
        query = ("select * from ingestion_magnet WHERE download = %s "
                 "and processing = %s GROUP BY created_at ASC LIMIT 1")
        params = (doc['download'], doc['processing'])

        return self.executor.fetch_one(query, params, self.conn)


    def process_selecting_video_youtube(self, doc):
        query = ("select * from ingestion_youtube WHERE download = %s "
                 "and processing = %s GROUP BY created_at ASC LIMIT 1")
        params = (doc['download'], doc['processing'])

        return self.executor.fetch_one(query, params, self.conn)


    def process_update_state_processing(self, doc):
        query = ("UPDATE ingestion_magnet SET processing = %s "
                 "WHERE name_seaweed = %s")
        query2 = ("UPDATE ingestion_youtube SET processing = %s "
                 "WHERE name_seaweed = %s")
        params = ('pending', doc['name'])

        return self.executor.fetch(query, params, self.conn), self.executor.fetch(query2, params, self.conn)


class AdapterPostgresProcessingFileFromFlask(PortPostgresProcessingFileFromFlask):
    def __init__(self, conn, executor):
        self.conn = conn
        self.executor = executor


    def process_update_state_processing_file(self, doc):
        query = ("UPDATE ingestion_flask_file SET processing = %s "
                 "WHERE name_seaweed = %s")

        params = (doc['status'], doc['name'])

        return self.executor.fetch(query, params, self.conn)

class AdapterPostgresGeonamesProcessing(PortPostgresGeonamesProcessing):
    def __init__(self, conn, executor):
        self.conn = conn
        self.executor = executor

    def get_geonames_country(self):
        query = "SELECT * FROM ingestion_geonames WHERE code = %s"
        params = ('SN',)

        return self.executor.fetch_one(query, params, self.conn)

    def update_geonames_country_state(self, name):
        query = "UPDATE ingestion_geonames SET processing = %s WHERE name_seaweed = %s"
        params = ('done', name)

        return self.executor.fetch(query, params, self.conn)


class AdapterPostgresEra5Processing(PortPostgresEra5ProcessingData):
    def __init__(self, conn, executor):
        self.conn = conn
        self.executor = executor

    def process_getting_era5_data(self):
        query = ("SELECT * FROM ingestion_era5 WHERE download = %s and processing = %s "
                 "ORDER BY created_at ASC LIMIT 1")
        params = ('done', 'pending')

        return self.executor.fetch_one(query, params, self.conn)


    def proces_update_data_era5_state(self, name):
        query = ("UPDATE ingestion_era5 SET processing = %s "
                 "WHERE name_seaweed = %s")
        params = ('done', name)

        return self.executor.fetch(query, params, self.conn)
