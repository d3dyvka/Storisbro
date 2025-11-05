import requests

class VKService:
    def __init__(self, access_token, api_version='5.131'):
        self.access_token = access_token
        self.api_version = api_version
        self.api_url = 'https://api.vk.com/method/'

    def upload_video(self, video, community):
        """Загрузка видео в сообщество."""
        url = f"{self.api_url}video.save"
        params = {
            'access_token': self.access_token,
            'v': self.api_version,
            'group_id': community.vk_group_id,
            'name': video.title,
        }
        response = requests.get(url, params=params).json()

        if 'error' in response:
            raise Exception(f"VK API Error: {response['error']['error_msg']}")

        upload_url = response['response']['upload_url']
        with open(video.file_path, 'rb') as video_file:
            upload_response = requests.post(upload_url, files={'video_file': video_file}).json()

        if 'error' in upload_response:
            raise Exception(f"VK Upload Error: {upload_response['error']['error_msg']}")

        return upload_response

    def upload_story(self, video, community):
        """Загрузка истории в сообщество."""
        # Для публикации истории используем другой метод API ВКонтакте
        url = f"{self.api_url}stories.save"
        params = {
            'access_token': self.access_token,
            'v': self.api_version,
            'group_id': community.vk_group_id,
            'video': video.file_id,  # предполагаем, что видео уже загружено в ВКонтакте
        }
        response = requests.get(url, params=params).json()

        if 'error' in response:
            raise Exception(f"VK API Error: {response['error']['error_msg']}")

        return response
