import os
import shutil
import tempfile
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from . import instagram, tasks
from .models import InstagramAccount, Post, PostStat, Prize, UniqueLink, Video
from .services import THRESHOLDS, award_prizes, next_check_time
from .views import create_post

TMP_MEDIA = tempfile.mkdtemp()


@override_settings(
    INSTAGRAM_MODE='fake', MEDIA_ROOT=TMP_MEDIA,
    POST_COOLDOWN_SECONDS=300, MAX_POSTS_PER_USER_PER_DAY=50,  # .env qiymatlariga bog'liq bo'lmasin
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
    SESSION_ENGINE='django.contrib.sessions.backends.db',
)
class Base(TestCase):
    def setUp(self):
        cache.clear()  # login throttle hisoblagichi testlar orasida o'tib ketmasin

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)
        super().tearDownClass()

    def make_user(self, name='ali'):
        user = User.objects.create_user(name, password='parol12345')
        InstagramAccount.objects.create(user=user, ig_user_id=f'ig_{name}', username=name,
                                        access_token=f'fake_{name}')
        return user

    def make_link(self, user):
        video = Video.objects.create(file=SimpleUploadedFile('a.mp4', b'x'))
        return UniqueLink.objects.create(user=user, video=video, token=f'tok_{user.pk}',
                                         expires_at=timezone.now() + timedelta(days=1))

    def make_post(self, user, views=0, status='published'):
        link = self.make_link(user)
        return Post.objects.create(user=user, video=link.video, link=link, status=status, views=views,
                                   ig_media_id=f'm_{link.pk}', published_at=timezone.now())


class LinkTests(Base):
    @patch('tracker.tasks.publish_post.delay')
    def test_link_used_only_once(self, delay):
        user = self.make_user()
        link = self.make_link(user)
        with self.captureOnCommitCallbacks(execute=True):
            r1 = self.client.post(f'/api/links/{link.token}/publish/')
            r2 = self.client.post(f'/api/links/{link.token}/publish/')
            create_post(link)
        self.assertEqual(Post.objects.count(), 1)
        self.assertEqual(delay.call_count, 1)
        self.assertEqual(r1.json()['id'], r2.json()['id'])
        # ishlatilgan link: post holati qaytadi
        self.assertEqual(self.client.get(f'/api/links/{link.token}/').json()['post']['id'], r1.json()['id'])

    def test_expired_link(self):
        link = self.make_link(self.make_user())
        UniqueLink.objects.filter(pk=link.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get(f'/api/links/{link.token}/').status_code, 400)
        self.assertEqual(self.client.post(f'/api/links/{link.token}/publish/').status_code, 400)
        self.assertEqual(Post.objects.count(), 0)

    @patch('tracker.tasks.publish_post.delay')
    def test_oauth_connect_then_publish(self, delay):
        user = User.objects.create_user('yangi', password='parol12345')
        link = self.make_link(user)
        info = self.client.get(f'/api/links/{link.token}/').json()
        self.assertIsNone(info['instagram'])
        url = self.client.post(f'/api/links/{link.token}/connect/').json()['url']
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.get(url)  # fake rejimda to'g'ridan-to'g'ri callback
        self.assertEqual(r['Location'], f'/l/{link.token}')
        self.assertEqual(Post.objects.filter(user=user).count(), 1)
        self.assertEqual(delay.call_count, 1)


class PrizeTests(Base):
    @override_settings(PRIZE_REQUIRE_AI_PASS=False)  # AI'siz: faqat bosqichlar sinovi
    def test_prize_not_given_twice(self):
        post = self.make_post(self.make_user(), views=1200)  # 0 -> 1200 sakrash: 1200 gacha hamma bosqich
        award_prizes(post)
        award_prizes(post)
        # self.assertEqual(sorted(Prize.objects.values_list('threshold', flat=True)), [500, 1000])  # eski: qattiq bosqichlar
        expected = [t for t in THRESHOLDS if t <= 1200]  # bosqichlar .env dagi PRIZE_MILESTONES dan
        self.assertEqual(sorted(Prize.objects.values_list('threshold', flat=True)), expected)

    @override_settings(PRIZE_REQUIRE_AI_PASS=False)  # eski qoida bo'yicha sinov
    def test_deleted_post_gets_no_prize(self):
        post = self.make_post(self.make_user(), views=6000, status='deleted')
        award_prizes(post)
        self.assertEqual(Prize.objects.count(), 0)


class CheckTests(Base):
    def test_deleted_post_detected(self):
        user = self.make_user()
        post = self.make_post(user)
        gone = instagram.InstagramError('topilmadi', kind='gone')
        with patch.object(instagram, 'list_media', return_value={}), \
             patch.object(instagram, 'get_media_stats', side_effect=gone):
            tasks.check_user_posts(user.pk, [post.pk])
        post.refresh_from_db()
        self.assertEqual(post.status, 'deleted')
        self.assertIsNotNone(post.deleted_at)

    def test_network_error_does_not_delete(self):
        user = self.make_user()
        post = self.make_post(user)
        err = instagram.InstagramError('tarmoq xatosi')
        with patch.object(instagram, 'list_media', return_value={}), \
             patch.object(instagram, 'get_media_stats', side_effect=err):
            tasks.check_user_posts(user.pk, [post.pk])
        post.refresh_from_db()
        self.assertEqual(post.status, 'published')

    def test_stats_saved(self):
        user = self.make_user()
        post = self.make_post(user, views=100)
        tasks.check_user_posts(user.pk, [post.pk])
        post.refresh_from_db()
        self.assertGreaterEqual(post.views, 100)
        self.assertIsNotNone(post.next_check_at)

    def test_adaptive_schedule(self):
        now = timezone.now()
        post = Post(published_at=now)
        cases = [(1, timedelta(hours=1)), (5, timedelta(hours=6)), (30, timedelta(days=1)), (90, timedelta(days=7))]
        for days, step in cases:
            post.published_at = now - timedelta(days=days)
            self.assertEqual(next_check_time(post, now), now + step, days)


class ApiTests(Base):
    def login(self, name, password='parol12345'):
        return self.client.post('/api/auth/login/', {'username': name, 'password': password})

    def auth(self, name):
        return {'HTTP_AUTHORIZATION': f"Bearer {self.login(name).json()['access']}"}

    def test_login_role_and_errors(self):
        self.make_user('ali')
        User.objects.create_user('boss', password='parol12345', is_staff=True)
        self.assertEqual(self.login('ali').json()['role'], 'user')
        self.assertEqual(self.login('boss').json()['role'], 'admin')
        self.assertEqual(self.login('ali', 'xato').status_code, 401)
        User.objects.filter(username='ali').update(is_active=False)
        self.assertEqual(self.login('ali').status_code, 403)

    @patch('tracker.api.LoginThrottle.THROTTLE_RATES', {'login': '10/min'})  # .env dagi LOGIN_RATE ga bog'liq bo'lmasin
    def test_login_throttle(self):
        self.make_user('ali')
        codes = [self.login('ali', 'xato').status_code for _ in range(11)]
        self.assertEqual(codes[-1], 429)

    def test_user_sees_only_own_data(self):
        ali, vali = self.make_user('ali'), self.make_user('vali')
        ali_post = self.make_post(ali)
        PostStat.objects.create(post=ali_post, views=10)
        self.make_post(vali)

        auth = self.auth('vali')
        posts = self.client.get('/api/me/videos/', **auth).json()['results']
        self.assertEqual([p['user_id'] for p in posts], [vali.pk])
        self.assertEqual(self.client.get(f'/api/me/videos/{ali_post.pk}/', **auth).status_code, 404)
        for url in ('/api/admin/dashboard/', '/api/admin/users/', '/api/admin/system/'):
            self.assertEqual(self.client.get(url, **auth).status_code, 403, url)

    def test_dashboard_and_next_prize(self):
        ali = self.make_user('ali')
        post = self.make_post(ali, views=742)
        PostStat.objects.create(post=post, views=742)
        d = self.client.get('/api/me/dashboard/', **self.auth('ali')).json()
        self.assertEqual(d['cards']['views'], 742)
        self.assertEqual(d['next_prize'], {'post_id': post.pk, 'views': 742, 'target': 1000, 'left': 258})
        self.assertEqual(d['chart'][-1]['views'], 742)

    @patch('tracker.tasks.publish_post.delay')
    def test_upload_common_video_and_cooldown(self, delay):
        self.make_user('ali')
        Video.objects.create(file=SimpleUploadedFile('c.mp4', b'x'))  # umumiy video (owner yo'q)
        auth = self.auth('ali')
        self.assertEqual(self.client.post('/api/me/upload/', **auth).status_code, 201)
        r = self.client.post('/api/me/upload/', **auth)
        self.assertEqual(r.status_code, 400)
        self.assertGreater(r.json()['cooldown_seconds'], 0)
        self.assertGreater(self.client.get('/api/me/upload/', **auth).json()['cooldown_seconds'], 0)

    def test_admin_creates_user_with_link(self):
        User.objects.create_user('boss', password='parol12345', is_staff=True)
        Video.objects.create(file=SimpleUploadedFile('c.mp4', b'x'))
        auth = self.auth('boss')
        r = self.client.post('/api/admin/users/', {'username': 'yangi', 'password': 'parol123'}, **auth).json()
        self.assertIn('/l/', r['link']['url'])
        old = r['link']['token']
        new = self.client.post(f"/api/admin/users/{r['id']}/link/", **auth).json()['token']
        self.assertEqual(self.client.get(f'/api/links/{old}/').status_code, 400)  # eskisi yopildi
        self.assertEqual(self.client.get(f'/api/links/{new}/').status_code, 200)
        self.client.post(f"/api/admin/users/{r['id']}/block/", {'blocked': True}, content_type='application/json', **auth)
        self.assertEqual(self.login('yangi', 'parol123').status_code, 403)
        self.assertEqual(self.client.get(f'/api/links/{new}/').status_code, 400)  # bloklangan userning linki ishlamaydi

    def test_register(self):
        r = self.client.post('/api/auth/register/', {'username': 'yangi_user', 'password': 'parol123'})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()['role'], 'user')
        auth = {'HTTP_AUTHORIZATION': f"Bearer {r.json()['access']}"}
        self.assertEqual(self.client.get('/api/me/', **auth).json()['username'], 'yangi_user')
        self.assertEqual(self.login('yangi_user', 'parol123').status_code, 200)
        # band username (katta-kichik harf farqi yo'q), qisqa parol
        self.assertEqual(self.client.post('/api/auth/register/', {'username': 'YANGI_user', 'password': 'parol123'}).status_code, 400)
        self.assertEqual(self.client.post('/api/auth/register/', {'username': 'boshqa', 'password': '123'}).status_code, 400)

    @patch('tracker.tasks.publish_post.delay')
    def test_instagram_moves_to_new_user(self, delay):
        old = self.make_user('eski')
        new = User.objects.create_user('yangi', password='parol12345')
        auth = self.auth('yangi')
        url = self.client.post('/api/me/instagram/connect/', **auth).json()['url']
        with patch.object(instagram, 'exchange_code', return_value={'access_token': 'fake_ig_eski', 'user_id': 'ig_eski', 'expires_in': 100}), \
             patch.object(instagram, 'get_profile', return_value={'user_id': 'ig_eski', 'username': 'eski', 'account_type': 'BUSINESS', 'followers_count': 5}):
            r = self.client.get(url)
        self.assertEqual(r['Location'], '/dashboard?instagram=connected')
        self.assertEqual(InstagramAccount.objects.get(ig_user_id='ig_eski').user, new)
        self.assertFalse(InstagramAccount.objects.filter(user=old).exists())


class AiFlowTests(Base):
    """Video tayyorlash (Celery), AI tekshiruv (Whisper + Claude — mock), admin qo'lda baholashi."""

    def admin_auth(self):
        User.objects.create_user('boss', password='parol12345', is_staff=True)
        r = self.client.post('/api/auth/login/', {'username': 'boss', 'password': 'parol12345'})
        return {'HTTP_AUTHORIZATION': f"Bearer {r.json()['access']}"}

    def user_auth(self, name='ali'):
        r = self.client.post('/api/auth/login/', {'username': name, 'password': 'parol12345'})
        return {'HTTP_AUTHORIZATION': f"Bearer {r.json()['access']}"}

    def fake_analysis(self, percents):
        return lambda transcript, caption, topics, instructions='': {
            'topics': [{'topic_id': t.id, 'name': t.name, 'min_percent': t.min_percent,
                        'percent': percents[t.name], 'reason': 'test', 'edited': False} for t in topics],
            'caption': {'percent': 80, 'reason': 'ok'}, 'summary': 'test'}

    def test_prepare_converts_and_publishes(self):
        import subprocess
        # mpeg4 kodek + ovozsiz video -> H.264 + AAC ga o'girilishi kerak
        path = f'{TMP_MEDIA}/raw.mp4'
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=duration=4:size=320x240:rate=10',
                        '-c:v', 'mpeg4', path], check=True)
        user = self.make_user()
        with open(path, 'rb') as f:
            video = Video.objects.create(file=SimpleUploadedFile('raw.mp4', f.read()), owner=user, status='processing')
        link = UniqueLink.objects.create(user=user, video=video, token='t1', caption='salom #aksiya',
                                         expires_at=timezone.now() + timedelta(days=1))
        post = create_post(link)
        self.assertEqual(post.status, 'preparing')
        self.assertEqual(post.caption, 'salom #aksiya')
        with patch('tracker.tasks.publish_post.delay') as pub, patch('tracker.ai.transcribe', return_value='matn'):
            tasks.prepare_video(video.pk)
        video.refresh_from_db()
        post.refresh_from_db()
        info = __import__('tracker.media', fromlist=['probe']).probe(video.file.path)
        self.assertEqual((video.status, info['video_codec'], info['audio_codec']), ('ready', 'h264', 'aac'))
        self.assertEqual(os.stat(video.file.path).st_mode & 0o777, 0o644)  # nginx o'qiy olsin
        self.assertEqual(post.status, 'pending')
        pub.assert_called_once_with(post.pk)
        self.assertEqual(video.transcript, 'matn')

    def test_too_long_video_fails_post(self):
        import subprocess
        path = f'{TMP_MEDIA}/long.mp4'
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=duration=2:size=160x120:rate=5',
                        '-c:v', 'libx264', path], check=True)
        user = self.make_user()
        with open(path, 'rb') as f:
            video = Video.objects.create(file=SimpleUploadedFile('l.mp4', f.read()), owner=user, status='processing')
        post = create_post(UniqueLink.objects.create(user=user, video=video, token='t2', expires_at=timezone.now() + timedelta(days=1)))
        tasks.prepare_video(video.pk)
        post.refresh_from_db()
        self.assertEqual(post.status, 'failed')
        self.assertIn('Davomiylik', post.last_error)

    def test_analysis_decision_and_admin_override(self):
        from .models import AiConfig, Topic
        brand = Topic.objects.create(name='Brend', min_percent=70)
        promo = Topic.objects.create(name='Aksiya', min_percent=50)
        AiConfig.objects.create(pk=1, required_words='#aksiya')
        post = self.make_post(self.make_user())
        post.caption = 'Zo\'r mahsulot #AKSIYA'
        post.save()
        with self.settings(ANTHROPIC_API_KEY='x'), patch('tracker.tasks._post_transcript', return_value='gap'), \
             patch('tracker.ai.analyze', side_effect=self.fake_analysis({'Brend': 65, 'Aksiya': 90})):
            tasks.analyze_post(post.pk)
        post.refresh_from_db()
        self.assertEqual((post.ai_status, post.ai_score, post.ai_passed), ('done', 77.5, False))  # Brend 65 < 70

        # admin Brend foizini 75 ga o'zgartiradi -> o'tadi
        auth = self.admin_auth()
        r = self.client.put(f'/api/admin/videos/{post.pk}/', {'topics': [{'topic_id': brand.id, 'percent': 75}]},
                            content_type='application/json', **auth).json()
        self.assertTrue(r['ai_passed'])
        row = next(t for t in r['ai_result']['topics'] if t['topic_id'] == brand.id)
        self.assertEqual((row['percent'], row['ai_percent'], row['edited']), (75, 65, True))
        # yakuniy qaror qo'lda: o'tmadi
        r = self.client.put(f'/api/admin/videos/{post.pk}/', {'override': False}, content_type='application/json', **auth).json()
        self.assertFalse(r['passed'])
        self.assertEqual(self.client.get('/api/admin/videos/?ai=failed', **auth).json()['count'], 1)
        # o'tmagan postga sovg'a berilmaydi
        post.refresh_from_db()
        post.views = 6000
        award_prizes(post)
        self.assertEqual(Prize.objects.count(), 0)
        self.assertEqual(promo.min_percent, 50)

    def test_missing_caption_word_fails(self):
        from .models import AiConfig
        AiConfig.objects.create(pk=1, required_words='#aksiya, @brend')
        post = self.make_post(self.make_user())
        post.caption = 'faqat #aksiya'
        post.save()
        with patch('tracker.tasks._post_transcript', return_value=''):
            tasks.analyze_post(post.pk)  # mavzu yo'q -> Claude chaqirilmaydi
        post.refresh_from_db()
        self.assertFalse(post.ai_passed)
        self.assertEqual(post.ai_result['caption']['missing_words'], ['@brend'])

    def test_claude_retryable_error_then_failed(self):
        from .models import Topic
        Topic.objects.create(name='Brend')
        post = self.make_post(self.make_user())
        err = __import__('tracker.ai', fromlist=['AiError']).AiError('ANTHROPIC_API_KEY sozlanmagan (.env)')
        with patch('tracker.tasks._post_transcript', return_value='x'), patch('tracker.ai.analyze', side_effect=err):
            tasks.analyze_post(post.pk)
        post.refresh_from_db()
        self.assertEqual(post.ai_status, 'failed')
        self.assertIn('ANTHROPIC_API_KEY', post.ai_error)

    @patch('tracker.tasks.analyze_post.delay')
    def test_import_from_instagram(self, analyze):
        self.make_user('ali')
        auth = self.user_auth('ali')
        reels = self.client.get('/api/me/instagram/media/', **auth).json()
        self.assertEqual(len(reels), 3)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post('/api/me/instagram/media/', {'media_id': reels[0]['id']}, **auth)
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.json()['source'], r.json()['status']), ('instagram', 'published'))
        analyze.assert_called_once()
        self.assertTrue(self.client.get('/api/me/instagram/media/', **auth).json()[0]['tracked'])
        self.assertEqual(self.client.post('/api/me/instagram/media/', {'media_id': reels[0]['id']}, **auth).status_code, 400)
        self.assertEqual(self.client.post('/api/me/instagram/media/', {'media_id': 'boshqaniki'}, **auth).status_code, 400)

    @patch('tracker.tasks.prepare_video.delay')
    def test_own_upload_is_async(self, prepare):
        self.make_user('ali')
        f = SimpleUploadedFile('v.mp4', b'not really a video', content_type='video/mp4')
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post('/api/me/upload/', {'file': f, 'caption': 'mening videom'}, **self.user_auth('ali'))
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.json()['status'], r.json()['caption']), ('preparing', 'mening videom'))
        prepare.assert_called_once()

    def test_admin_topics_crud(self):
        auth = self.admin_auth()
        t = self.client.post('/api/admin/ai/topics/', {'name': 'Brend', 'min_percent': 150}, **auth).json()
        self.assertEqual(t['min_percent'], 100)  # 0..100 oralig'iga keltiriladi
        self.client.put(f"/api/admin/ai/topics/{t['id']}/", {'name': 'Brend nomi', 'min_percent': 60},
                        content_type='application/json', **auth)
        d = self.client.put('/api/admin/ai/', {'required_words': '#aksiya\n@brend'}, content_type='application/json', **auth).json()
        self.assertEqual(d['config']['words'], ['#aksiya', '@brend'])
        self.assertEqual(d['topics'][0]['name'], 'Brend nomi')
        self.assertEqual(self.client.delete(f"/api/admin/ai/topics/{t['id']}/", **auth).status_code, 204)

    @patch('tracker.tasks.publish_post.delay')
    def test_daily_limit(self, delay):
        self.make_user('ali')
        Video.objects.create(file=SimpleUploadedFile('c.mp4', b'x'))
        auth = self.user_auth('ali')
        with self.settings(POST_COOLDOWN_SECONDS=0, MAX_POSTS_PER_USER_PER_DAY=2):
            codes = [self.client.post('/api/me/upload/', **auth).status_code for _ in range(3)]
            self.assertEqual(codes, [201, 201, 400])
            self.assertIn('Kunlik limit', self.client.post('/api/me/upload/', **auth).json()['detail'])


class VideoCleanupTests(Base):
    """Joylanib, AI tekshirgach user videosi fayli o'chadi; umumiy video qoladi."""

    def analyze(self, post):
        from .models import AiConfig
        AiConfig.objects.get_or_create(pk=1)
        with patch('tracker.tasks._post_transcript', return_value='gap'):
            tasks.analyze_post(post.pk)

    def test_own_video_file_deleted_after_ai(self):
        user = self.make_user()
        video = Video.objects.create(file=SimpleUploadedFile('own.mp4', b'x'), owner=user)
        path = video.file.path
        post = Post.objects.create(user=user, video=video, status='published', ig_media_id='m1',
                                   permalink='https://www.instagram.com/reel/m1/', published_at=timezone.now())
        self.analyze(post)
        video.refresh_from_db()
        self.assertFalse(video.file)
        self.assertFalse(os.path.exists(path))
        post.refresh_from_db()
        self.assertEqual(post.permalink, 'https://www.instagram.com/reel/m1/')  # havola qoladi
        r = self.client.post('/api/auth/login/', {'username': 'ali', 'password': 'parol12345'})
        d = self.client.get(f'/api/me/videos/{post.pk}/', HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}").json()
        self.assertIsNone(d['video_url'])

    def test_common_video_kept(self):
        post = self.make_post(self.make_user())  # make_link — umumiy video (owner yo'q)
        self.analyze(post)
        post.video.refresh_from_db()
        self.assertTrue(post.video.file)
        self.assertTrue(os.path.exists(post.video.file.path))

    def test_kept_while_other_post_waits(self):
        user = self.make_user()
        video = Video.objects.create(file=SimpleUploadedFile('own.mp4', b'x'), owner=user)
        post = Post.objects.create(user=user, video=video, status='published', ig_media_id='m1',
                                   published_at=timezone.now())
        Post.objects.create(user=user, video=video, status='pending')
        self.analyze(post)
        video.refresh_from_db()
        self.assertTrue(video.file)


class StrictPrizeTests(Base):
    def test_prize_only_after_ai_pass(self):
        from .models import Topic
        Topic.objects.create(name='Brend', min_percent=50)
        post = self.make_post(self.make_user(), views=1200)
        with self.settings(PRIZE_REQUIRE_AI_PASS=True):
            award_prizes(post)  # AI hali tekshirmagan
            self.assertEqual(Prize.objects.count(), 0)
            analysis = lambda tr, cap, topics, ins='': {'topics': [
                {'topic_id': t.id, 'name': t.name, 'min_percent': t.min_percent, 'percent': 90, 'reason': '', 'edited': False}
                for t in topics], 'caption': {}, 'summary': ''}
            with patch('tracker.tasks._post_transcript', return_value='x'), patch('tracker.ai.analyze', side_effect=analysis), \
                 patch('tracker.tasks.send_prize_notification.delay'):
                tasks.analyze_post(post.pk)  # o'tdi -> sovg'a shu zahoti
            self.assertEqual(Prize.objects.count(), len([t for t in THRESHOLDS if t <= 1200]))

    def test_admin_override_awards(self):
        from .models import Topic
        Topic.objects.create(name='Brend')
        post = self.make_post(self.make_user(), views=600)
        User.objects.create_user('boss', password='parol12345', is_staff=True)
        token = self.client.post('/api/auth/login/', {'username': 'boss', 'password': 'parol12345'}).json()['access']
        with self.settings(PRIZE_REQUIRE_AI_PASS=True), patch('tracker.tasks.send_prize_notification.delay'):
            self.client.put(f'/api/admin/videos/{post.pk}/', {'override': True}, content_type='application/json',
                            HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(Prize.objects.count(), len([t for t in THRESHOLDS if t <= 600]))


class StatsTests(Base):
    """Obunachi, ko'rish, like, komment — Instagram bergan son bazaga va userga to'g'ri yetadi."""

    def auth(self, name):
        r = self.client.post('/api/auth/login/', {'username': name, 'password': 'parol12345'})
        return {'HTTP_AUTHORIZATION': f"Bearer {r.json()['access']}"}

    def test_stats_match_instagram_and_history(self):
        user = self.make_user()
        post = self.make_post(user, views=100)
        for _ in range(3):
            tasks.check_user_posts(user.pk, [post.pk])
        post.refresh_from_db()
        keys = ('views', 'likes', 'comments', 'reach', 'shares', 'saved')
        self.assertEqual(instagram.fake_stats(post.views), {k: getattr(post, k) for k in keys})
        self.assertGreater(post.reach, 0)
        self.assertLessEqual(post.reach, post.views)
        hist = list(PostStat.objects.filter(post=post).order_by('checked_at', 'id').values_list('views', flat=True))
        self.assertEqual(hist, sorted(hist))           # ko'rishlar kamaymaydi
        self.assertEqual(hist[-1], post.views)          # grafik oxiri = hozirgi son
        d = self.client.get(f'/api/me/videos/{post.pk}/', **self.auth(user.username)).json()
        self.assertEqual([d[k] for k in keys], [getattr(post, k) for k in keys])
        self.assertEqual([d['history'][-1][k] for k in keys], [getattr(post, k) for k in keys])
        cards = self.client.get('/api/me/dashboard/', **self.auth(user.username)).json()['cards']
        self.assertEqual([cards[k] for k in keys], [getattr(post, k) for k in keys])

    def test_followers_refresh_per_account(self):
        user = self.make_user('vali')
        acc = user.instagram
        acc.followers_count = 0
        acc.save()
        with patch('tracker.tasks.refresh_account_followers.delay',
                   side_effect=lambda pk: tasks.refresh_account_followers(pk)):
            self.assertEqual(tasks.refresh_followers(), 1)
        acc.refresh_from_db()
        self.assertEqual(acc.followers_count, instagram.fake_followers('vali'))
        d = self.client.get('/api/me/dashboard/', **self.auth('vali')).json()
        self.assertEqual(d['cards']['followers'], acc.followers_count)

    @patch('tracker.tasks.analyze_post.delay')
    @patch('tracker.tasks.publish_post.delay')
    def test_instagram_import_does_not_block_upload(self, publish, analyze):
        self.make_user('ali')
        Video.objects.create(file=SimpleUploadedFile('c.mp4', b'x'))  # umumiy video
        auth = self.auth('ali')
        reel = self.client.get('/api/me/instagram/media/', **auth).json()[0]
        self.assertEqual(self.client.post('/api/me/instagram/media/', {'media_id': reel['id']}, **auth).status_code, 201)
        self.assertEqual(self.client.get('/api/me/upload/', **auth).json()['cooldown_seconds'], 0)
        self.assertEqual(self.client.post('/api/me/upload/', **auth).status_code, 201)

    @patch('tracker.tasks.analyze_post.delay')
    def test_instagram_import_race_is_400_not_500(self, analyze):
        self.make_user('ali')
        auth = self.auth('ali')
        reel = self.client.get('/api/me/instagram/media/', **auth).json()[0]
        # boshqa so'rov "tracked" tekshiruvidan keyin, yaratishdan oldin ulgurgan holat
        real_filter = Post.objects.filter
        def stale_filter(*a, **kw):
            if 'ig_media_id__in' in kw:
                return Post.objects.none()
            return real_filter(*a, **kw)
        Post.objects.create(user=User.objects.get(username='ali'), source='instagram', status='published',
                            ig_media_id=reel['id'])
        with patch.object(Post.objects, 'filter', side_effect=stale_filter):
            r = self.client.post('/api/me/instagram/media/', {'media_id': reel['id']}, **auth)
        self.assertEqual(r.status_code, 400)
