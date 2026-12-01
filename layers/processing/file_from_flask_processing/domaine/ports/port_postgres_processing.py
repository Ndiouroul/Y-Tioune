from abc import ABC, abstractmethod


class PortPostgresProcessingFileFromFlask(ABC):
    @abstractmethod
    def process_update_state_processing_file(self, doc):
        pass

class PortPostgresProcessingYoutubeVideo(ABC):
    @abstractmethod
    def process_selecting_video_torrent(self, doc):
        pass

    def process_selecting_video_youtube(self, doc):
        pass

    @abstractmethod
    def process_update_state_processing(self, doc):
        pass