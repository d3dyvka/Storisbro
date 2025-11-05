import vk_api
import logging
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from communities.models import VKToken, CommunityModel, UserGroup, Group
from django.contrib.auth import get_user_model

logger = logging.getLogger(__name__)

User = get_user_model()

STORISBRO_GROUP_ID = 231849810
LOW_RATE = getattr(settings, 'LOW_COMMISSION_RATE', 5.00)
FALLBACK_RATE = getattr(settings, 'FALLBACK_COMMISSION_RATE', 20.00)
GRACE_DAYS = getattr(settings, 'COMMISSION_GRACE_DAYS', 30)


def get_token_from_user(user):
    try:
        vk_token = VKToken.objects.filter(user_id=user.id).first()
        if vk_token and vk_token.access_token:
            return vk_token.access_token
    except Exception:
        pass
    return None

def check_link_in_community(group_id, link_to_check, token=None):
    token = token or None
    if not token:
        logger.info("[COMMISSION_CHECK_LINK] Нет token")
        return False
    try:
        session = vk_api.VkApi(token=token)
        vk = session.get_api()

        group_info = vk.groups.getById(group_id=group_id, fields='links')

        if not group_info or len(group_info) == 0:
            return False
        links = group_info[0].get('links', [])
        for l in links:
            url = l.get("url")
            if not url:
                continue
            if url.strip() == link_to_check.strip():
                return True
        return False
    except Exception as e:
        logger.info(f"[COMMISISONS] Ошибка {e}")
        return False

def check_subscribe(user, group_id=STORISBRO_GROUP_ID):
    token = get_token_from_user(user)
    if not token:
        logger.info("[COMMISSION] Нет token")
        return False
    try:
        session = vk_api.VkApi(token=token)
        vk = session.get_api()
        user_id = vk.user.get(user_ids=user)[0]['id']
        res = vk.groups.isMember(group_id=group_id, user_id=user_id)
        return res == 1
    except Exception as e:
        logger.info(f"[COMMISISONS] Ошибка {e}")
        return False

def check_user_commission_eligibility(user, vk_session):
    try:
        user_vk_id = getattr(user, 'vk_id', None) or getattr(user, 'vk_user_id', None)
        if not user_vk_id:
            user_info = vk_session.users.get()
            user_vk_id = user_info[0]['id']
    except Exception as e:
        logger.error(f"Не удалось получить VK ID для пользователя {user.id}: {e}")
        return False
    
    is_subscribed = join_storisbro(user)
    
    if is_subscribed != 1:
        logger.info(f"Пользователь {user.id} не прошел проверку подписки или комментария.")
        return False

    public_models = CommunityModel.objects.filter(user_id=user.id)
    if not public_models.exists():
        logger.info(f"У пользователя {user.id} нет привязанных сообществ. Право на комиссию не дано.")
        return False
    token = get_token_from_user(user)
    for community in public_models:
        link_found = check_link_in_community(group_id=community.group_id, link_to_check=community.url_commission, token=token)
        if not link_found:
            logger.info(f"В сообществе {community.url} пользователя {user.id} не найдена ссылка {community.url_commission}")
            return False
    return True


def _update_user_commission(user, eligibility_status: bool):
    now = timezone.now()

    if getattr(user, 'commission_fixed_to_fallback', False):
        logger.info(f"Комиссия для пользователя {user.id} зафиксирована на ставке fallback. Изменений нет.")
        return

    if eligibility_status:
        user.status_commission = True
        user.commission_rate = LOW_RATE
        user.commission_granted_at = now
        user.commission_locked_until = now + timedelta(days=GRACE_DAYS)
        logger.info(f"Пользователю {user.id} назначена пониженная комиссия {LOW_RATE}%.")
    
    else:
        user.status_commission = False
        locked_until = getattr(user, 'commission_locked_until', None)
        
        if locked_until and locked_until > now:
            user.commission_rate = user.commission_fallback_rate or FALLBACK_RATE
            user.commission_fixed_to_fallback = True # Фиксируем ставку 20%
            user.commission_locked_until = None
            logger.warning(f"Пользователь {user.id} нарушил условия в льготный период. Комиссия зафиксирована на {user.commission_rate}%.")
        else:
            user.commission_rate = user.commission_fallback_rate or FALLBACK_RATE
            user.commission_locked_until = None
            logger.info(f"Пользователю {user.id} возвращена стандартная комиссия {user.commission_rate}%.")

    user.save(update_fields=[
        'status_commission', 'commission_rate', 'commission_granted_at', 
        'commission_locked_until', 'commission_fixed_to_fallback'
    ])


def recalculate_and_update_user_commission(user):
    logger.info(f"Начинается пересчет комиссии для пользователя {user.id}...")
    
    token = get_token_from_user(user)
    if not token:
        logger.error(f"Нет VK токена для пользователя {user.id}. Обновление комиссии невозможно.")
        _update_user_commission(user, eligibility_status=False) 
        return

    try:
        session = vk_api.VkApi(token=token)
        vk = session.get_api()
        
        is_eligible = check_user_commission_eligibility(user, vk)
        
        logger.info(f"Для пользователя {user.email} право на пониженую комиссию: {is_eligible}")
        
        _update_user_commission(user, is_eligible)

        logger.info(f"Пересчет комиссии для пользователя {user.id} завершен. Статус пригодности: {is_eligible}.")

    except Exception as e:
        logger.critical(f"[recalculate_and_update_user_commission] Критическая ошибка для user {user.id}: {e}")
        _update_user_commission(user, eligibility_status=False)

def get_count_links(user, link_to_check):
    count_of_user_links = 0
    token = get_token_from_user(user)
    communities_ids = UserGroup.objects.filter(user_id=user.id).values_list('group_id', flat=True)
    logger.info(f"[COMMISSION] Найдены ID сообществ: {list(communities_ids)}")

    communities = Group.objects.filter(id__in=communities_ids)
    logger.info(f"[COMMISSION] Найдено {communities.count()} сообществ в модели Group")
    for c in communities:
        group_id = c.vk_group_id
        if check_link_in_community(group_id=group_id, link_to_check=link_to_check, token=token):
            count_of_user_links += 1
        else:
            continue
    return count_of_user_links

def join_storisbro(user):
    token = get_token_from_user(user)
    if not token:
        logger.info("[COMMISSION] Нет token")
        return False
    try:
        session = vk_api.VkApi(token=token) 
        vk = session.get_api()
        if vk.groups.isMember(group_id=STORISBRO_GROUP_ID) == 1:
            return True
        else:
            try:
                vk.groups.join(group_id=STORISBRO_GROUP_ID)
                return True
            except vk_api.exceptions.ApiError as e:
                if e.code == 15:
                    return True 
                else:
                    raise e
    except Exception as e:
        logger.info(f"[COMMISISONS] Ошибка {e}")
        return False

def add_link_to_community(community_id, link_to_add, acting_user):
    logger.info('add_link_to_community зашли')
    group_token = None
    try:
        possible_int = int(community_id)
        from communities.models import VKGroupToken
        token_obj = VKGroupToken.objects.filter(group_id=possible_int).first()
        if token_obj:
            group_token = token_obj.access_token
    except Exception:
        pass
    
    token = get_token_from_user(acting_user) if acting_user else None
    logger.info(f'TOKEN: {token}\nACTING_USER: {acting_user}')
    if not token:
        logger.info("[add_link_to_community] no token available")
        return False

    try:
        if check_link_in_community(group_id=community_id,link_to_check=link_to_add,token=token):
            logger.info("[COMMISSION ссылка уже есть в сообществе]")
            return True

        session = vk_api.VkApi(token=token)
        vk = session.get_api()
        if hasattr(vk.groups, 'addLink'):
            vk.groups.addLink(group_id=community_id, link=link_to_add, text="Ссылка Storis")
            return True
        else:
            logger.info("[add_link_to_community] vk.groups.addLink not available in this wrapper")
            return False
    except Exception as e:
        logger.info(f"[add_link_to_community] error: {e}")
        return False
def add_link_to_all_communities(user_id, link_to_add):
    result = {}
    communities_ids = UserGroup.objects.filter(user_id=user_id).values_list('group_id', flat=True)
    logger.info(f"[COMMISSION] Найдены ID сообществ: {list(communities_ids)}")

    communities = Group.objects.filter(id__in=communities_ids)
    logger.info(f"[COMMISSION] Найдено {communities.count()} сообществ в модели Group")
    for c in communities:
        group_id = c.vk_group_id
        ok = add_link_to_community(group_id, link_to_add, acting_user=user_id)
        result[c.id] = ok
    return result

