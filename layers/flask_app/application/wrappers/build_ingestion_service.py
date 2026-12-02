from interface.controller.ingestion_controller import IngestionController
from application.use_cases.ingestion import ServiceScrapingMagnetVideo
from infrastructure.persistence.adapters.postgres_adapter import AdapterPostgresIngestion
from infrastructure.persistence.adapters.seaweed_adapter import AdapterSeaweedIngestion
from infrastructure.persistence.executors.postgres_executor import PostgresExecutor
from infrastructure.persistence.executors.seaweed_executor import SeaweedExecutor
from handler_flask.producer.producer_flask import ProducerFlask
from connexion import PostgresConfig, SeaweedConfig


def init_ingestion_service():
    conn = PostgresConfig.create_connection()
    client = SeaweedConfig.create_client()

    executor = PostgresExecutor()
    executor_seaweed = SeaweedExecutor()

    producer = ProducerFlask()

    port_postgres = AdapterPostgresIngestion(
        conn=conn,
        executor=executor
    )
    port_seaweed = AdapterSeaweedIngestion(
        client=client,
        executor=executor_seaweed
    )

    service = ServiceScrapingMagnetVideo(
        port_postgres=port_postgres,
        port_seaweed=port_seaweed,
        producer=producer
    )
    controller = IngestionController(
        service=service
    )

    return controller

