def validate_video(video):
    if video.file_size > 200 * 1024 * 1024:  # Ограничение на 200 МБ
        return False
    if video.duration > 10 * 60:  # Ограничение на 10 минут
        return False
    return True
