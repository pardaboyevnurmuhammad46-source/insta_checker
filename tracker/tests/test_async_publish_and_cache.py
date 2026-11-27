"""
Sleep'siz nashr (finalize_reels_publish_task + retry), keshdan o'qiladigan kunlik limit
va admin/summary to'liq keshi uchun testlar.
"""
from unittest.mock import patch

from celery.exceptions import Retry
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from tracker.exceptions import InstagramPublishError
from tracker.instagram_errors import get_redis_client
from tracker.models import InstagramUser, Post, UniqueLink, Video
from tracker.rate_limiter import rate_limiter
from tracker.services import finalize_reels_publish
from tracker.tasks import FINALIZE_DELAYS, finalize_reels_publish_task, publish_reels_task


class FinalizePublishTestCase(TestCase):
    def setUp(self):
        rate_limiter.reset()
        self.ig = InstagramUser.objects.create(
            name="Async", ig_user_id="ig_async_1", access_token="tok_async", status="connected",
        )
        video = SimpleUploadedFile("v.mp4", b"x", content_type="video/mp4")
        self.link = UniqueLink.objects.create(user=self.ig, video=video)
        self.post = Post.objects.create(link=self.link, status='publishing', ig_container_id='cont_1')

    @patch('tracker.services.process_and_verify_post_ai')
    @patch('tracker.services.get_media_permalink', return_value='https://instagram.com/reel/x/')
    @patch('tracker.services.publish_container', return_value='media_async_1')
    @patch('tracker.services.check_container_status', return_value={'status_code': 'FINISHED'})
    def test_finished_container_is_published(self, _status, mock_publish, _perm, _ai):
        post = finalize_reels_publish(self.post.id)
        self.assertEqual(post.status, 'published')
        self.assertEqual(post.ig_media_id, 'media_async_1')
        mock_publish.assert_called_once()
        self.link.refresh_from_db()
        self.assertEqual(self.link.status, 'posted')

    @patch('tracker.services.publish_container')
    @patch('tracker.services.check_container_status', return_value={'status_code': 'IN_PROGRESS'})
    def test_in_progress_returns_none_without_publishing(self, mock_status, mock_publish):
        self.assertIsNone(finalize_reels_publish(self.post.id))
        mock_status.assert_called_once()  # bitta tekshiruv, sleep/sikl yo'q
        mock_publish.assert_not_called()
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, 'publishing')

    @patch('tracker.services.check_container_status', return_value={'status_code': 'ERROR'})
    def test_error_container_marks_failed(self, _status):
        with self.assertRaises(InstagramPublishError):
            finalize_reels_publish(self.post.id)
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, 'failed')

    @patch('tracker.services.publish_container')
    def test_already_published_is_idempotent(self, mock_publish):
        self.post.status, self.post.ig_media_id = 'published', 'm_done'
        self.post.save()
        self.assertEqual(finalize_reels_publish(self.post.id).ig_media_id, 'm_done')
        mock_publish.assert_not_called()

    @patch('tracker.tasks.finalize_reels_publish', return_value=None)
    def test_task_retries_with_countdown_instead_of_sleep(self, _fin):
        with patch.object(finalize_reels_publish_task, 'retry', side_effect=Retry()) as mock_retry:
            with self.assertRaises(Retry):
                finalize_reels_publish_task(self.post.id)
        self.assertEqual(mock_retry.call_args.kwargs['countdown'], FINALIZE_DELAYS[1])

    @patch('tracker.tasks.finalize_reels_publish_task.apply_async')
    @patch('tracker.tasks.publish_reels_for_link')
    def test_publish_task_does_not_wait_for_container(self, mock_start, mock_finalize_async):
        mock_start.return_value = self.post  # status='publishing'
        result = publish_reels_task(self.link.id)
        mock_start.assert_called_once_with(link_id=self.link.id, caption='', wait_for_ready=False)
        mock_finalize_async.assert_called_once_with(args=[self.post.id], countdown=FINALIZE_DELAYS[0])
        self.assertEqual(result['status'], 'publishing')


class CachedPublishingLimitTestCase(TestCase):
    def setUp(self):
        rate_limiter.reset()
        self.user = User.objects.create_user(username="limit_user", password="pw12345!")
        self.ig = InstagramUser.objects.create(
            user=self.user, name="L", ig_user_id="ig_lim_1", access_token="tok_lim", status="connected",
        )
        Video.objects.create(title="d", file=SimpleUploadedFile("d.mp4", b"x"), is_default=True, status='ready')
        self.r = get_redis_client()
        self.r.delete(f"ig:publishing_limit:{self.ig.id}")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    @patch('tracker.services.get_instagram_client')
    def test_publish_status_does_not_call_instagram_on_cache_miss(self, mock_client):
        resp = self.client.get('/api/user/publish-status/')
        self.assertEqual(resp.status_code, 200)
        mock_client.return_value.get_content_publishing_limit.assert_not_called()

    @patch('tracker.views.publish_reels_task')
    @patch('tracker.services.get_instagram_client')
    def test_publish_uses_cached_limit(self, mock_client, _task):
        self.r.set(f"ig:publishing_limit:{self.ig.id}",
                   '{"allowed": false, "reason": "Limit tugadi (kesh)"}', ex=60)
        resp = self.client.post('/api/user/publish/')
        self.assertEqual(resp.status_code, 429)
        self.assertIn("kesh", resp.json()['error'])
        mock_client.return_value.get_content_publishing_limit.assert_not_called()


class AdminSummaryCacheTestCase(TestCase):
    def setUp(self):
        for k in ('admin_summary_cache', 'admin_summary_cache:stale', 'admin_summary_cache:lock'):
            cache.delete(k)
        self.admin = User.objects.create_superuser(username="adm_cache", password="pw", email="a@a.uz")
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def tearDown(self):
        for k in ('admin_summary_cache', 'admin_summary_cache:stale', 'admin_summary_cache:lock'):
            cache.delete(k)

    def test_cache_hit_skips_expensive_redis_scans(self):
        with patch('tracker.views.rate_limiter.get_rate_limited_accounts_count', return_value=0) as scan, \
             patch('tracker.views.get_instagram_errors_last_hour', return_value={}) as errs:
            self.assertEqual(self.client.get('/api/admin/summary/').status_code, 200)
            self.assertEqual(self.client.get('/api/admin/summary/').status_code, 200)
            self.assertEqual(self.client.get('/api/admin/summary/').status_code, 200)
        self.assertEqual(scan.call_count, 1)  # faqat birinchi (kesh bo'sh) so'rovda
        self.assertEqual(errs.call_count, 1)

    def test_stale_copy_served_while_other_request_recomputes(self):
        self.client.get('/api/admin/summary/')
        cache.delete('admin_summary_cache')           # asosiy kesh muddati tugadi
        cache.add('admin_summary_cache:lock', 1, 30)  # boshqa so'rov hozir hisoblayapti
        with patch('tracker.views.rate_limiter.get_rate_limited_accounts_count') as scan:
            resp = self.client.get('/api/admin/summary/')
        self.assertEqual(resp.status_code, 200)
        scan.assert_not_called()


class SyncDedupTestCase(TestCase):
    """Bir user uchun navbatda faqat bitta sinxronizatsiya (oldin 5 daqiqada +20k takroriy vazifa)."""

    def setUp(self):
        self.ig = InstagramUser.objects.create(name="S", ig_user_id="ig_sync_1", access_token="tok_s", status="connected")
        get_redis_client().delete(f"sync:pending:{self.ig.id}")

    def tearDown(self):
        get_redis_client().delete(f"sync:pending:{self.ig.id}")

    @patch('tracker.tasks.sync_user_media_task.delay')
    def test_second_enqueue_is_skipped_while_pending(self, mock_delay):
        from tracker.tasks import enqueue_user_sync
        self.assertTrue(enqueue_user_sync(self.ig.id))
        self.assertFalse(enqueue_user_sync(self.ig.id))
        self.assertFalse(enqueue_user_sync(self.ig.id))
        mock_delay.assert_called_once_with(self.ig.id)

    @patch('tracker.tasks.sync_user_media', return_value={'status': 'success'})
    @patch('tracker.tasks.sync_user_media_task.delay')
    def test_pending_cleared_after_sync_completes(self, mock_delay, _sync):
        from tracker.tasks import enqueue_user_sync, sync_user_media_task
        enqueue_user_sync(self.ig.id)
        sync_user_media_task(self.ig.id)  # tugadi -> kalit o'chadi
        self.assertTrue(enqueue_user_sync(self.ig.id))
        self.assertEqual(mock_delay.call_count, 2)
