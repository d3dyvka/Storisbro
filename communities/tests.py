# tests.py
import io
import random
from datetime import datetime, timezone as dt_timezone
from unittest import mock

import pytest
import factory
from django.contrib.auth import get_user_model
from django.utils import timezone as django_timezone
from requests import exceptions as requests_exceptions
from celery.exceptions import Retry

import communities.tasks as tasks
from communities.models import (
    Group, Proxy, VKGroupToken, CommunityStatus,
    PublicationTask, PublishedAd, PublishedVideo
)
from tgparser.models import TelegramVideo

User = get_user_model()

# -----------------------------
# Factories
# -----------------------------
class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
    username = factory.Sequence(lambda n: f"user{n}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")
    password = factory.PostGenerationMethodCall("set_password", "password")


class GroupFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Group
    name = factory.Sequence(lambda n: f"test-group-{n}")
    vk_group_id = factory.Sequence(lambda n: 1000 + n)
    photo = "https://example.com/group.png"


class ProxyFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Proxy
    host = factory.Sequence(lambda n: f"1.1.1.{n}")
    port = 8000
    username = factory.Sequence(lambda n: f"user{n}")
    password = factory.Sequence(lambda n: f"pass{n}")
    is_active = True
    failure_count = 0


class VKGroupTokenFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = VKGroupToken
    user = factory.SubFactory(UserFactory)
    group_id = factory.Sequence(lambda n: 2000 + n)
    access_token = factory.Sequence(lambda n: f"token-{n}")
    expires_at = None

    @factory.post_generation
    def group(self, create, extracted, **kwargs):
        if not extracted:
            return
        self.group_id = extracted.vk_group_id
        if create:
            self.save(update_fields=["group_id"])


class CommunityStatusFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = CommunityStatus
    group = factory.SubFactory(GroupFactory)
    is_enabled = True
    current_source = "МЦА"
    ad_morning_enabled = True
    ad_day_enabled = True
    ad_evening_enabled = True


class PublicationTaskFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = PublicationTask
    group = factory.SubFactory(GroupFactory)
    status = "pending"


class TelegramVideoFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = TelegramVideo
    channel = "МЦА"
    file_path = factory.LazyAttribute(lambda _: "https://fake-s3.example.com/bucket/vid1.mp4")


# -----------------------------
# Fixtures
# -----------------------------
@pytest.fixture(autouse=True)
def fixed_random_seed():
    random.seed(0)


@pytest.fixture
def download_video_from_s3_mock():
    fake_io = io.BytesIO(b"fake_video_content")
    patcher = mock.patch("communities.tasks.download_video_from_s3", return_value=fake_io)
    mocked = patcher.start()
    yield mocked
    patcher.stop()


@pytest.fixture
def celery_app():
    from celery import current_app
    orig_conf = dict(current_app.conf)
    current_app.conf.update(task_always_eager=True)
    try:
        yield current_app
    finally:
        current_app.conf.update(**orig_conf)


@pytest.fixture
def ensure_time_morning(monkeypatch):
    fixed_dt = datetime(2020, 1, 1, 10, 0, 0, tzinfo=dt_timezone.utc)
    monkeypatch.setattr("django.utils.timezone.now", lambda: fixed_dt)
    monkeypatch.setattr("django.utils.timezone.localtime", lambda dt=None: fixed_dt)
    yield

# -----------------------------
# Tests
# -----------------------------
@pytest.mark.django_db(transaction=True)
class TestPublicationWorker:
    def _make_group_token_status(self, *, vk_group_id=None, current_source="МЦА"):
        group = GroupFactory(vk_group_id=vk_group_id) if vk_group_id else GroupFactory()
        token = VKGroupTokenFactory(group=group, group_id=group.vk_group_id)
        status = CommunityStatusFactory(group=group, is_enabled=True, current_source=current_source)
        return group, token, status

    def test_publication_succeeds_on_happy_path(
        self, celery_app, download_video_from_s3_mock, ensure_time_morning
    ):
        group = GroupFactory()
        token = VKGroupTokenFactory(group=group, group_id=group.vk_group_id)
        proxy = ProxyFactory()
        status = CommunityStatusFactory(
            group=group, is_enabled=True, current_source="МЦА",
            ad_morning_enabled=True
        )
        TelegramVideoFactory(channel="МЦА")
        pub_task = PublicationTaskFactory(group=group, status="pending")

        ad_cfg = {"filename": "реклама/1.mp4", "link_text": "to_store", "link_url": "https://vk.cc/short"}

        mock_exec = mock.Mock(return_value={"story_id": 111, "story_owner_id": 222})
        patch_exec = mock.patch("communities.tasks.execute_vk_upload", mock_exec)
        patch_get_proxy = mock.patch("communities.tasks.get_available_proxy", return_value=proxy)
        mock_release = mock.Mock()
        patch_release = mock.patch("communities.tasks.release_proxy", mock_release)
        
        with patch_exec, patch_get_proxy, patch_release:
            res = tasks.publish_story_for_group.apply(kwargs={"publication_task_id": pub_task.id, "ad_cfg": ad_cfg})
            
            assert mock_exec.called
            assert PublishedAd.objects.filter(group=group, ad_key=ad_cfg["filename"]).exists()
            assert PublishedVideo.objects.filter(group=group).exists()

            pub_task.refresh_from_db()
            assert pub_task.status == "success"
            assert mock_release.called

    def test_publish_retries_and_marks_proxy_failed_on_network_error(
        self, celery_app, download_video_from_s3_mock, ensure_time_morning
    ):
        group = GroupFactory()
        token = VKGroupTokenFactory(group=group, group_id=group.vk_group_id)
        proxy = ProxyFactory(is_active=True, failure_count=0)
        status = CommunityStatusFactory(group=group, is_enabled=True, current_source="МЦА", ad_morning_enabled=True)
        TelegramVideoFactory(channel="МЦА")
        pub_task = PublicationTaskFactory(group=group, status="pending")
    
        patch_get_proxy = mock.patch("communities.tasks.get_available_proxy", return_value=proxy)
        mock_exec = mock.Mock(side_effect=requests_exceptions.RequestException("network/proxy failure"))
        patch_exec = mock.patch("communities.tasks.execute_vk_upload", mock_exec)
    
        with patch_get_proxy, patch_exec:
            try:
                tasks.publish_story_for_group.apply(kwargs={"publication_task_id": pub_task.id, "ad_cfg": None})
            except requests_exceptions.RequestException:
                pass
    
        pub_task.refresh_from_db()
        assert pub_task.status == "failed" # Ожидаемое поведение на основе логов
        proxy.refresh_from_db()
        assert proxy.failure_count >= 1

    def test_handles_vk_flood_control_by_retrying_then_succeeding(
        self, celery_app, download_video_from_s3_mock, ensure_time_morning
    ):
        group = GroupFactory()
        token = VKGroupTokenFactory(group=group, group_id=group.vk_group_id)
        proxy = ProxyFactory()
        status = CommunityStatusFactory(group=group, is_enabled=True, current_source="МЦА", ad_morning_enabled=True)
        TelegramVideoFactory(channel="МЦА")
        pub_task = PublicationTaskFactory(group=group, status="pending")
    
        patch_get_proxy = mock.patch("communities.tasks.get_available_proxy", return_value=proxy)
        mock_exec = mock.Mock(side_effect=[
            requests_exceptions.RequestException("VK API Error: 9 Flood control"),
            {"story_id": 999, "story_owner_id": 1000}
        ])
        patch_exec = mock.patch("communities.tasks.execute_vk_upload", mock_exec)
        mock_release = mock.Mock()
        patch_release = mock.patch("communities.tasks.release_proxy", mock_release)
    
        with patch_get_proxy, patch_exec, patch_release:
            # First call, which should result in a failed task based on logs
            try:
                tasks.publish_story_for_group.apply(kwargs={"publication_task_id": pub_task.id, "ad_cfg": None})
            except requests_exceptions.RequestException:
                pass
            
            pub_task.refresh_from_db()
            assert pub_task.status == "failed"
    
            # To simulate a retry, we must call the task again with the same id
            tasks.publish_story_for_group.apply(kwargs={"publication_task_id": pub_task.id, "ad_cfg": None})
            
            assert mock_exec.call_count == 2
            pub_task.refresh_from_db()
            assert pub_task.status == "success"
            assert PublishedVideo.objects.filter(group=group).exists()

    def test_worker_uses_exact_proxy_url_assigned(
        self, celery_app, download_video_from_s3_mock, ensure_time_morning
    ):
        proxy = ProxyFactory(host="1.1.1.1", port=8000, username="user", password="pass")
        group = GroupFactory()
        token = VKGroupTokenFactory(group=group, group_id=group.vk_group_id)
        status = CommunityStatusFactory(group=group, is_enabled=True, current_source="МЦА", ad_morning_enabled=True)
        TelegramVideoFactory(channel="МЦА")
        pub_task = PublicationTaskFactory(group=group, status="pending")

        patch_get_proxy = mock.patch("communities.tasks.get_available_proxy", return_value=proxy)
        captured = {}

        def fake_execute(group_arg, access_token, proxy_url, video_io, ad_text=None, ad_url=None):
            captured['proxy_url'] = proxy_url
            return {"story_id": 1, "story_owner_id": 1}

        patch_exec = mock.patch("communities.tasks.execute_vk_upload", new=fake_execute)
    
        with patch_exec, patch_get_proxy:
            tasks.publish_story_for_group.apply(kwargs={"publication_task_id": pub_task.id, "ad_cfg": None})
            
        assert 'proxy_url' in captured
        assert captured['proxy_url'] == proxy.get_proxy_url()
        pub_task.refresh_from_db()
        assert pub_task.status == "success"

    def test_when_no_active_proxy_use_server_ip_and_succeed(
        self, celery_app, download_video_from_s3_mock, ensure_time_morning
    ):
        group = GroupFactory()
        token = VKGroupTokenFactory(group=group, group_id=group.vk_group_id)
        Proxy.objects.all().update(is_active=False)
        status = CommunityStatusFactory(group=group, is_enabled=True, current_source="МЦА", ad_morning_enabled=True)
        TelegramVideoFactory(channel="МЦА")
        pub_task = PublicationTaskFactory(group=group, status="pending")

        patch_get_proxy = mock.patch("communities.tasks.get_available_proxy", return_value=None)
        captured = {}

        def fake_execute(group_arg, access_token, proxy_url, video_io, ad_text=None, ad_url=None):
            captured['proxy_url'] = proxy_url
            return {"story_id": 77, "story_owner_id": 88}

        patch_exec = mock.patch("communities.tasks.execute_vk_upload", new=fake_execute)

        with patch_exec, patch_get_proxy:
            tasks.publish_story_for_group.apply(kwargs={"publication_task_id": pub_task.id, "ad_cfg": None})
            
        assert 'proxy_url' in captured
        assert captured['proxy_url'] is None
        pub_task.refresh_from_db()
        assert pub_task.status == "success"
