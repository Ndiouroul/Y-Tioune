from file_data.domaine.ports.port_minio_processing_file import PortMinioProcessingFile
from file_from_flask_processing.domaine.ports.port_minio_processing import PortMinioProcessingFileFromFlask
from geonames_datas.domaine.ports.port_minio_goenames_processing import PortMinioGeonamesProcessing
from era5_datas.domaine.ports.port_minio_era5_processing import PortMinioEra5Processing
import os, io
import tempfile


class AdapterMinioProcessingFileFromFlask(PortMinioProcessingFileFromFlask):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor
        self.processed_file_bucket = "processed-data-text"

        self.download_dir = os.path.join(tempfile.gettempdir(), "buffering_memory_working")
        os.makedirs(self.download_dir, exist_ok=True)

    def process_getting_file_by_name(self, doc):
        """
        Récupère une vidéo depuis MinIO, la télécharge localement sur le disque
        et retourne le dictionnaire attendu par le Worker contenant le 'path'.
        """
        # 1. Définir le chemin local où le fichier sera écrit
        local_file_path = os.path.join(self.download_dir, doc['name'])

        try:
            print(f"📥 [MinIO] Téléchargement de l'objet '{doc['name']}' depuis le bucket '{doc['name']}'...")

            # 2. Utilisation de fget_object du SDK MinIO pour télécharger directement sur le disque
            self.client.fget_object(
                bucket_name=doc['bucket'],
                object_name=doc['name'],
                file_path=local_file_path
            )

            print(f"✅ [MinIO] Téléchargement réussi. Fichier disponible localement : {local_file_path}")

            # 3. Retourner le format exact attendu par la liste de payload de ton Worker
            return local_file_path


        except Exception as e:
            print(f"❌ [MinIO] Erreur lors de la récupération de l'objet '{doc['name']}': {e}")

            # En cas d'erreur, retourner un payload marqué en échec
            return None

    def clean_update_processed_file(self, doc):
        """
        Supprime définitivement le fichier/dossier traité du bucket MinIO.
        """
        try:
            name = doc['name']
            bucket = doc['bucket']

            # Sécurité : Si le reste de ton architecture a sauvegardé les répertoires
            # sous forme de ZIP (comme vu précédemment), s'assurer que l'extension est correcte.
            # Si 'name' contient déjà l'extension (.zip, .mp4, etc.), cette ligne ne changera rien.
            object_name = name if (name.endswith('.zip') or '.' in name) else f"{name}.zip"

            print(f"🗑️ [MinIO] Tentative de suppression de l'objet '{object_name}' du bucket '{bucket}'...")

            # Appel officiel au SDK MinIO pour supprimer l'objet
            self.client.remove_object(
                bucket_name=bucket,
                object_name=object_name
            )

            print(f"✅ [MinIO] Objet '{object_name}' supprimé avec succès.")
            return True

        except Exception as e:
            print(f"❌ [MinIO] Erreur lors de la suppression de l'objet : {e}")
            return False


    def process_save_processed_text(self, doc):
        """
        Reçoit le payload du texte extrait, le convertit en fichier texte brut (.txt)
        et l'enregistre dans le bucket MinIO 'processed-data-text'.
        """
        # 1. Vérification du statut du document
        if doc.get("status") != "done":
            print(f"⚠️ [MinIO] Le document '{doc.get('name')}' a un statut en échec. Sauvegarde annulée.")
            return False

        name = doc.get("name")
        extracted_text = doc.get("file")

        if not name or not extracted_text:
            print("❌ [MinIO] Nom du fichier ou contenu textuel manquant dans le document.")
            return False

        try:
            # 2. Préparer le nom de destination
            # On s'assure que le fichier aura bien l'extension .txt dans le bucket de destination
            base_name, _ = os.path.splitext(name)
            destination_object_name = f"{base_name}.txt"

            # 3. Convertir la chaîne de caractères (UTF-8) en flux d'octets en mémoire
            text_bytes = extracted_text.encode("utf-8")
            text_stream = io.BytesIO(text_bytes)
            text_length = len(text_bytes)

            print(
                f"📤 [MinIO] Envoi de '{destination_object_name}' ({text_length} octets) vers le bucket '{self.processed_file_bucket}'...")

            # 4. Upload direct dans MinIO
            self.client.put_object(
                bucket_name=self.processed_file_bucket,
                object_name=destination_object_name,
                data=text_stream,
                length=text_length,
                content_type="text/plain; charset=utf-8"
            )

            print(
                f"✅ [MinIO] Fichier sauvegardé avec succès dans le bucket '{self.processed_file_bucket}' sous le nom : {destination_object_name}")
            return True

        except Exception as e:
            print(f"❌ [MinIO] Erreur lors de la sauvegarde du fichier traité : {e}")
            return False


class AdapterMinioProcessingFile(PortMinioProcessingFile):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor
        self.bucket_name = "file"
        self.download_dir = os.path.join(tempfile.gettempdir(), "buffering_memory_working")
        os.makedirs(self.download_dir, exist_ok=True)


    def process_getting_uploaded_file(self, name):

        local_file_path = os.path.join(self.download_dir, name)

        try:
            print(f"📥 [MinIO] Téléchargement de l'objet '{name}' depuis le bucket '{self.bucket_name}'...")

            # 2. Utilisation de fget_object du SDK MinIO pour télécharger directement sur le disque
            self.client.fget_object(
                bucket_name=self.bucket_name,
                object_name=name,
                file_path=local_file_path
            )

            print(f"✅ [MinIO] Téléchargement réussi. Fichier disponible localement : {local_file_path}")

            # 3. Retourner le format exact attendu par la liste de payload de ton Worker
            return {
                "name": name,
                "status": "Finished",
                "bucket": self.bucket_name,
                "path": local_file_path
            }

        except Exception as e:
            print(f"❌ [MinIO] Erreur lors de la récupération de l'objet '{name}': {e}")

            # En cas d'erreur, retourner un payload marqué en échec
            return {
                "name": name,
                "status": "Failed",
                "error": f"Impossible de récupérer le fichier depuis MinIO: {str(e)}",
                "path": None
            }

    def clean_processed_file(self, doc):
        """
        Supprime définitivement le fichier/dossier traité du bucket MinIO.
        """
        try:
            name = doc['name']
            bucket = doc['bucket']

            # Sécurité : Si le reste de ton architecture a sauvegardé les répertoires
            # sous forme de ZIP (comme vu précédemment), s'assurer que l'extension est correcte.
            # Si 'name' contient déjà l'extension (.zip, .mp4, etc.), cette ligne ne changera rien.
            object_name = name if (name.endswith('.zip') or '.' in name) else f"{name}.zip"

            print(f"🗑️ [MinIO] Tentative de suppression de l'objet '{object_name}' du bucket '{bucket}'...")

            # Appel officiel au SDK MinIO pour supprimer l'objet
            self.client.remove_object(
                bucket_name=bucket,
                object_name=object_name
            )

            print(f"✅ [MinIO] Objet '{object_name}' supprimé avec succès.")
            return True

        except Exception as e:
            print(f"❌ [MinIO] Erreur lors de la suppression de l'objet : {e}")
            return False


class AdapterMinioGeonamesProcessing(PortMinioGeonamesProcessing):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor

    def process_getting_file(self, name, bucket):
        return self.executor.get_object_ingestion_layer(bucket, name, self.client)

    def process_cleaning_file(self, doc):
        pass


class AdapterMinioEra5Processing(PortMinioEra5Processing):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor

    def process_getting_era5_file(self, doc):
        try:
            print(f"📥 [MinIO] Téléchargement de l'objet '{doc['name']}' depuis le bucket '{doc['bucket']}'...")

            return self.executor.get_object_ingestion_layer(doc['bucket'], doc['name'], self.client)

        except Exception as e:
            print(f"❌ [MinIO] Erreur lors de la récupération de l'objet '{doc['name']}': {e}")


    def process_cleaning_era5_file(self, doc):
        return self.executor.remove_object_ingestion_layer(doc['bucket'], doc['name'], self.client)