from file_from_flask_processing.handler.wrppers.wrapper_processing_youtube_video import WrapperProcessingYoutubeVideo


class RouterEventKafkaProcessing:
    def __init__(self):
        wrapper = WrapperProcessingYoutubeVideo()
        self.service, self.worker, self.worker_text = wrapper.init_ingestion_dependence_processing_youtube_video()

    def router_event_kafka(self, topic, payload):
        if topic == "ingestion-uploaded-via-flask":
            list_payload = []
            for load in payload:
                if load['destination'] == 'processing':
                    list_payload.append(load)
                    if len(list_payload) > 0:
                        self.service.service_processing_checking_file(list_payload)
        elif topic == "start-processing-text-file-from-flask":
            self.worker_text.worker_processing_text_file_text_pdf(payload)

        elif topic == "start-processing-video-file-from-flask":
            self.worker.process_extracting_text_form_video(payload)

        elif topic == "this-is-text-proccessed-to-train":
            print(payload)
            self.service.service_updating_processed_text_file(payload)

