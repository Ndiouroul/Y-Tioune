from infra.adapters.adapter_postgres_processing import AdapterPostgresEra5Processing
from infra.adapters.adapter_seaweed_processing import AdapterSeaweedEra5Processing
from infra.adapters.adapter_arango_processing import AdapterArangoEra5Processing
from infra.executors.postgres_executor_processing import PostgresExecutor
from infra.executors.seaweed_executor_processing import SeaweedExecutor
from infra.executors.arango_executor_processing import ArangoExecutor
from connexion import PostgresConfig, SeaweedConfig, ArangoConfig
from era5_datas.domaine.woker.worker_era5_processing import WorkerERA5Processing
from era5_datas.service.service_era5_processing import ServiceEra5Processing
from era5_datas.handler.producer_era5_processing.producer_processing_era5 import ProducerKafkaProcessingEra5


class WrapperERA5Processing:
    def __init__(self):
        conn = PostgresConfig.create_connection()
        client = SeaweedConfig.create_client()
        conn_no = ArangoConfig.create_connection()

        executor = PostgresExecutor()
        seaweed_executor = SeaweedExecutor()
        arango_executor = ArangoExecutor()

        port_postgres = AdapterPostgresEra5Processing(conn, executor)
        port_seaweed = AdapterSeaweedEra5Processing(client, seaweed_executor)
        port_arango = AdapterArangoEra5Processing(conn_no, arango_executor)

        worker = WorkerERA5Processing()

        producer = ProducerKafkaProcessingEra5()

        self.service = ServiceEra5Processing(
            port_postgres=port_postgres,
            port_seaweed=port_seaweed,
            port_arango=port_arango,
            worker=worker,
            producer=producer
        )

    def init_processing_era5(self):
        return self.service