
class MinioExecutor:
    def __init__(self):
        pass

    # INSERER
    def put_object_ingestion_layer(self, bucket_name, object_name, client=None, **kwargs):
        try:
            client.put_object(
                bucket_name=bucket_name,
                object_name=object_name,
                **kwargs
            )
            return True

        except Exception as e:
            print(f"Erreur MinIO Put: {e}")

    def get_object_ingestion_layer(self, bucket_name, object_name, client=None):
        response = None
        try:
            response = client.get_object(
                bucket_name=bucket_name,
                object_name=object_name
            )
            # 1. On lit tout le contenu binaire dans une variable
            data = response.read()
            return data

        except Exception as e:
            print(f"❌ Erreur Exécuteur | Bucket: {bucket_name} | Key: {object_name}")
            raise e

        finally:
            # 2. Le finally s'exécute après la lecture complète, on ferme sereinement
            if response is not None:
                response.close()
                response.release_conn()


    def remove_object_ingestion_layer(self, bucket_name, object_name, client=None):
        if client is None:
            client = self.client

        try:
            # Utilisation de paramètres NOMMÉS pour éviter le bug du "S"
            client.remove_object(
                bucket_name=bucket_name,
                object_name=object_name
            )
            return True

        except Exception as e:
            # repr(e) permet d'afficher le TYPE de l'erreur (ex: NoSuchKey)
            # même si le message est vide.
            print(f"Erreur MinIO Remove (Bucket: {bucket_name}, Key: {object_name}) : {repr(e)}")
            return False