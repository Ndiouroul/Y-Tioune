from file_from_flask_processing.domaine.ports.port_postgres_processing import PortPostgresProcessingFileFromFlask
from file_from_flask_processing.domaine.ports.port_seaweed_processing import PortSeaweedProcessingFileFromFlask
from file_from_flask_processing.domaine.ports.port_arango_processing import PortArangoProcessing
import os


class ServiceProcessingYoutubeVideo:
    def __init__(self,
                 port_postgres : PortPostgresProcessingFileFromFlask,
                 port_seaweed : PortSeaweedProcessingFileFromFlask,
                 port_arango : PortArangoProcessing,
                 producer
                 ):
        self.port_postgres = port_postgres
        self.port_seaweed = port_seaweed
        self.port_arango = port_arango
        self.producer = producer

    def service_processing_checking_file(self, payload):
        load_text_pdf = []
        load_video = []
        for load in payload:
            file_ = self.port_seaweed.process_getting_file_by_name(load)
            if load['type'] in ['file_text', 'file_pdf']:
                if file_ is not None:
                    load['path'] = file_
                load_text_pdf.append(load)
            elif load['type'] == 'file_video':
                if file_ is not None:
                    load['path'] = file_
                load_video.append(load)

        if len(load_text_pdf) > 0:
            self.producer.send_kafka_event("start-processing-text-file-from-flask", load_text_pdf)
        if len(load_video) > 0:
            self.producer.send_kafka_event("start-processing-video-file-from-flask", load_video)


    def service_updating_processed_text_file(self, payload):
        res = self.port_seaweed.clean_update_processed_file(payload)
        print(payload)
        if os.path.exists(payload["path"]):
            with open(payload['path'], "r", encoding="utf-8") as f:
                retrieved_text = f.read()
                payload['file'] = retrieved_text
        if res:
            self.port_seaweed.process_save_processed_text(payload)
            self.port_postgres.process_update_state_processing_file(payload)
            self.port_seaweed.clean_update_processed_file(payload)


    # def start_new_processing_downloaded_file(self):
    #     doc = {'download': "done", "processing": "pending"}
    #     res = self.port_postgres_era5_processing.process_selecting_video_torrent(doc)
    #     if not res:
    #         res = self.port_postgres_era5_processing.process_selecting_video_youtube(doc)
    #     file_movie = self.port_seaweed.process_getting_file_by_name(res['name_seaweed'])
    #     if file_movie['path'] is not None:
    #         self.producer.send_kafka_event("start-processing-downloaded-video", file_movie)
    #
    #
    # def service_updating_processed_video(self, payload):
    #     try:
    #         video_data = payload['results'][0]
    #         name = video_data['name']
    #         bucket = video_data['bucket']
    #
    #         conversations = []
    #         for transcript in video_data.get('transcripts', []):
    #             conversations.extend(transcript.get('conversation', []))
    #
    #         doc = {
    #             'name': name,
    #             'bucket': bucket
    #         }
    #
    #         self.port_arango.process_saving_conversation(conversations)
    #         self.port_seaweed.clean_update_processed_file(doc)
    #         self.port_postgres_era5_processing.process_update_state_processing(doc)
    #
    #         print(f"🧹 Suppression de '{name}' dans le bucket '{bucket}' effectuee avec succes !")
    #
    #
    #     except (KeyError, IndexError) as e:
    #         print(f"❌ Erreur structure payload dans service_updating_processed_video : {e}")
    #         return False
    #


