import random
from download_video.models import Video, VKCommunity, VideoPublication
from .vk_api import VKService

class PublicationManager:
    def __init__(self, vk_service):
        self.vk_service = vk_service

    def publish_videos(self):
        communities = list(VKCommunity.objects.all())
        videos = list(Video.objects.filter(is_valid=True, uploaded_to_vk=False))

        if not videos or not communities:
            return

        random.shuffle(videos)

        for i, community in enumerate(communities):
            videos_for_community = videos[i::len(communities)]
            for video in videos_for_community:
                # Публикация в ленту
                self.vk_service.upload_video(video, community)
                VideoPublication.objects.create(video=video, community=community)
                video.uploaded_to_vk = True
                video.save()

                # Публикация как история
                self.vk_service.upload_story(video, community)
                # Обновляем статус, если необходимо
