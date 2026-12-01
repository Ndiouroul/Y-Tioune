from infra.adapters.adapter_postgres_processing import AdapterPostgresGeonamesProcessing
from infra.adapters.adapter_minio_processing import AdapterMinioGeonamesProcessing
from infra.adapters.adapter_arango_processing import AdapterArangoGeonamesProcessing
from infra.executors.postgres_executor_processing import PostgresExecutor
from infra.executors.minio_executor_processing import MinioExecutor
from infra.executors.arango_executor_processing import ArangoExecutor
from connexion import PostgresConfig, MinioConfig, ArangoConfig
from geonames_datas.domaine.workers.worker_geinames_processing import WorkerGeonamesProcessing
from geonames_datas.service.service_geonames_processing import ServiceGeonamesDataProcessing



class WrapperGeonamesProcessingData:
    def __init__(self):
        conn = PostgresConfig.create_connection()
        client = MinioConfig.create_client()
        conn_no = ArangoConfig.create_connection()

        executor = PostgresExecutor()
        minio_executor = MinioExecutor()
        arango_executor = ArangoExecutor()

        port_postgres = AdapterPostgresGeonamesProcessing(conn, executor)
        port_minio = AdapterMinioGeonamesProcessing(client, minio_executor)
        port_arango = AdapterArangoGeonamesProcessing(conn_no, arango_executor)
        worker = WorkerGeonamesProcessing()


        self.service = ServiceGeonamesDataProcessing(
            port_postgres = port_postgres,
            port_minio=port_minio,
            port_arango=port_arango,
            worker=worker
        )
    def init_geonames_processing(self):
        return self.service

