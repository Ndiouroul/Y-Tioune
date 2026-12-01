import io
from domaine.ports.minio_port import PortMionioIngestion
import uuid, time
from exceptions.exceptions import DomainException


class AdapterMinioIngestion(PortMionioIngestion):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor

    def save_file_to_minio(self, file, type, code_name, bucket):
        try:
            # 1. On lit directement les bytes depuis l'objet Flask FileStorage
            file_bytes = file.read()

            # Sécurité au cas où le fichier a déjà été lu ailleurs dans le code
            if not file_bytes:
                file.seek(0)
                file_bytes = file.read()

            # 2. On l'envoie à ton executor MinIO
            result = self.executor.put_object(
                bucket_name=bucket,
                object_name=code_name,
                client=self.client,
                data=io.BytesIO(file_bytes),
                length=len(file_bytes),
                content_type="application/x-parquet"
            )

            return result

        except Exception as e:
            raise DomainException(f"Echec sauvegarde minio : {e}")