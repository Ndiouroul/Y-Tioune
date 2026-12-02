from file_data.domaine.ports.port_postgres_processing_file import PortPostgresProcessingFile
from file_data.domaine.ports.port_seaweed_processing_file import PortSeaweedProcessingFile


class ServiceProcessingFile:
    def __init__(self, port_postgres: PortPostgresProcessingFile,
                 port_seaweed: PortSeaweedProcessingFile,
                 producer
                 ):
        self.port_postgres = port_postgres
        self.port_seaweed = port_seaweed
        self.producer = producer

    def service_processing_file(self):
        selected_file_info = self.port_postgres.process_getting_uploaded_file()
        if selected_file_info:
            file_selected = self.port_seaweed.process_getting_uploaded_file(selected_file_info['name_seaweed'])
            self.producer.send_kafka_event("start-processing-file-text", file_selected)


    def service_processing_file_text_save(self, payload):
        if payload['status'] == "finished":
            self.port_seaweed.clean_processed_file(payload)
