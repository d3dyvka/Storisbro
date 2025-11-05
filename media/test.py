import os
import requests

ACCESS_TOKEN = 'vk2.a.kU2sdsgV2_D1cIEKODUMjpuRqRbZllvmCOLKAn3uume0k7csRxgLxUEl0KzKZtyNqLqz0rS3igBS3zTq0wkNu4s5KcpT8pTSSByPLFikfWhgkg4udF9w5nH9R4654yz-DgdX9lCIBdm0G02_6-J_eNDmnQPY-sBsBAuDUkshWNkzNUUlf3ZoyP2SmCF_VvmvUOH7hVAcwqGZp2KTKABWJNiZKet9W1sEKktSJVipDrUd6oB0xvP4yCMggjTVHM4x'
GROUP_ID = 228649340  # без минуса здесь, минус добавим вручную где нужно
VIDEO_PATH = 'media/test.mp4'
API_VERSION = '5.131'


def upload_video_to_vk(file_path):
    # 1. Получаем upload_url через video.save
    params = {
        'access_token': ACCESS_TOKEN,
        'group_id': GROUP_ID,
        'v': API_VERSION
    }

    print('📡 Запрос upload_url...')
    resp = requests.get('https://api.vk.com/method/video.save', params=params)
    data = resp.json()

    if 'error' in data:
        print('❌ Ошибка при video.save:', data)
        return None, None

    upload_url = data['response']['upload_url']
    owner_id = data['response']['owner_id']
    video_id = data['response']['video_id']

    # 2. Загружаем видеофайл
    print('📤 Загружаем видео...')
    with open(file_path, 'rb') as f:
        files = {'video_file': f}
        upload_response = requests.post(upload_url, files=files)

    print('✅ Видео загружено. Ответ:', upload_response.text)
    return owner_id, video_id


def post_to_wall(owner_id, video_id):
    print('📬 Публикуем пост на стену группы...')
    attachment = f'video{owner_id}_{video_id}'

    params = {
        'access_token': ACCESS_TOKEN,
        'owner_id': -GROUP_ID,  # обязательно минус!
        'from_group': 1,
        'message': '🧪 Тест публикации видео через скрипт',
        'attachments': attachment,
        'v': API_VERSION
    }

    resp = requests.post('https://api.vk.com/method/wall.post', params=params)
    print('📄 Ответ wall.post:', resp.json())


if __name__ == '__main__':
    owner_id, video_id = upload_video_to_vk(VIDEO_PATH)
    if owner_id and video_id:
        post_to_wall(owner_id, video_id)
    else:
        print('❌ Не удалось загрузить видео.')