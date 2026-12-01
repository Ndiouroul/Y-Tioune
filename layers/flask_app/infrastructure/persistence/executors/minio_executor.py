from exceptions.exceptions import DomainException


class MinioExecutor:
    def __init__(self):
        pass

    # INSERER
    def put_object(self, bucket_name, object_name, client=None, **kwargs):
        try:
            client.put_object(
                bucket_name=bucket_name,
                object_name=object_name,
                **kwargs
            )
            return True

        except Exception as e:
            print(f"Erreur MinIO Put: {e}")
            raise DomainException(f"Echec sauvegarde minio : {e}")


    def get_object(self, bucket_name, object_name, client=None):

        try:
            # FORCE l'utilisation des noms de paramètres pour éviter que
            # la lib MinIO ne découpe ta string par erreur.
            response = client.get_object(
                bucket_name=bucket_name,
                object_name=object_name
            )
            return response.read()

        except Exception as e:
            # Ce print te confirmera si le 'S' arrive encore ici
            print(f"❌ Erreur Exécuteur | Bucket: {bucket_name} | Key: {object_name}")
            raise e
        finally:
            if 'response' in locals() and response:
                response.close()
                response.release_conn()

    # SUPPRIMER
    # executor_minio.py

    def remove_object(self, bucket_name, object_name, client=None):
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