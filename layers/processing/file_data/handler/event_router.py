from file_data.handler.wrppers.wrapper_processing_file import WrapperProcessingFile


class RouterEventKafkaProcessing:
    def __init__(self):
        wrapper = WrapperProcessingFile()
        self.service, self.worker = wrapper.init_ingestion_dependence_processing_file()

    def router_event_kafka(self, topic, payload):
        if topic == "ingestion-uploaded-via-flask":
            if payload['type'] == 'file':
                self.worker.process_extracting_text_form_video(payload)
        elif topic == "start-processing-file-text":
            self.worker.process_extracting_text_form_video(payload)
        elif topic == "file_processed_text_converssasion":
