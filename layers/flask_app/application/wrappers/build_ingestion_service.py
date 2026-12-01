from interface.controller.ingestion_controller import IngestionController
from application.use_cases.ingestion import ServiceScrapingMagnetVideo
from infrastructure.persistence.adapters.postgres_adapter import AdapterPostgresIngestion
from infrastructure.persistence.adapters.minio_adapter import AdapterMinioIngestion
from infrastructure.persistence.executors.postgres_executor import PostgresExecutor
from infrastructure.persistence.executors.minio_executor import MinioExecutor
from handler_flask.producer.producer_flask import ProducerFlask
from connexion import PostgresConfig, MinioConfig


def init_ingestion_service():
    conn = PostgresConfig.create_connection()
    client = MinioConfig.create_client()

    executor = PostgresExecutor()
    executor_minio = MinioExecutor()

    producer = ProducerFlask()

    port_postgres = AdapterPostgresIngestion(
        conn=conn,
        executor=executor
    )
    port_minio = AdapterMinioIngestion(
        client=client,
        executor=executor_minio
    )

    service = ServiceScrapingMagnetVideo(
        port_postgres=port_postgres,
        port_minio=port_minio,
        producer=producer
    )
    controller = IngestionController(
        service=service
    )

    return controller

