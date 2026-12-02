from infra.adapters.adapter_postgres_processing import AdapterPostgresProcessingFile
from infra.adapters.adapter_seaweed_processing import AdapterSeaweedProcessingFile
from infra.executors.postgres_executor_processing import PostgresExecutor
from infra.executors.seaweed_executor_processing import SeaweedExecutor
from connexion import PostgresConfig, SeaweedConfig
from file_data.domaine.workers.worker_processing_file import WorkerProcessingFile
from file_data.handler.producers.producer_processing import ProducerKafkaProcessing
from file_data.service.service_processing_file import ServiceProcessingFile


class WrapperProcessingFile:
    def __init__(self):
        conn = PostgresConfig.create_connection()
        client = SeaweedConfig.create_client()

        postgres_executor = PostgresExecutor()
        seaweed_executor = SeaweedExecutor()

        port_postgres = AdapterPostgresProcessingFile(conn, postgres_executor)
        port_seaweed = AdapterSeaweedProcessingFile(client, seaweed_executor)

        producer_processing = ProducerKafkaProcessing()

        self.worker = WorkerProcessingFile(
            producer=producer_processing
        )
        self.service = ServiceProcessingFile(
            port_postgres=port_postgres,
            port_seaweed=port_seaweed,
            producer=producer_processing
        )


    def init_ingestion_dependence_processing_file(self):
        return self.service, self.worker