from tgparser.models import TelegramVideo 
from communities.models import Group, CommunityStatus, PublishedVideo

def get_next_videos_for_group(group: Group, count=2):
    """Возвращает следующее N видео, которые ещё не публиковались в этом сообществе"""
    status = CommunityStatus.objects.get(group=group)
    source = status.current_source

    all_videos = TelegramVideo.objects.filter(category=source, is_valid=True).order_by("created_at")
    published_ids = PublishedVideo.objects.filter(group=group).values_list("video_id", flat=True)

    return list(all_videos.exclude(id__in=published_ids)[:count])
