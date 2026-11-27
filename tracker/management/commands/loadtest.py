"""
Yuklama sinovi uchun ma'lumot (faqat INSTAGRAM_MODE=fake da).

  Alohida stack'da ishlating (docker-compose.loadtest.yml), haqiqiy saytda emas!
  python manage.py loadtest seed 500   # 500 ta user + ulangan fake instagram + link
  python manage.py loadtest report     # nechta post joylandi, qancha vaqtda
  python manage.py loadtest clean      # sinov ma'lumotlarini o'chirish
  python manage.py loadtest verify     # Locust tugagach: bazadagi ma'lumot har odamga to'g'ri yozilganmi
  python manage.py loadtest reset-calls  # Instagram API hisoblagichini nolga (test boshida)
"""
import json
import math
import os
import secrets
import subprocess
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Avg, Count, F, Max, Min, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from tracker.instagram import fake_followers, fake_stats
from tracker.models import InstagramAccount, Post, PostStat, Prize, UniqueLink, UserProfile, Video

PREFIX = 'lt_'
METRICS = ('views', 'likes', 'comments', 'reach', 'shares', 'saved')
REG_PREFIX = 'lr_'  # locust'da ro'yxatdan o'tgan userlar
TOKENS_FILE = settings.BASE_DIR / 'media' / 'loadtest_tokens.txt'
EXPECTED_FILE = settings.BASE_DIR / 'media' / 'kutilgan.json'  # locustfile.py test tugaganda yozadi


class Command(BaseCommand):
    help = 'Yuklama sinovi: seed / report / clean'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['seed', 'report', 'clean', 'verify', 'reset-calls'])
        parser.add_argument('count', nargs='?', type=int, default=500)

    def handle(self, action, count, **_):
        # if action == 'seed' and settings.INSTAGRAM_MODE not in ('fake', 'mock'):
        #     raise CommandError('Faqat INSTAGRAM_MODE=fake da ishlating!')
        # eski: real rejimda seed umuman ishlamasdi. Endi ishlaydi, lekin fake Instagram akkaunt yaratilmaydi
        # (aks holda worker'lar fake tokenlar bilan Meta'ga minglab yaroqsiz so'rov yuborardi)
        # getattr(self, action)(count)  # eski: 'reset-calls' -> AttributeError, ./loadtest.sh test shu yerda to'xtardi
        getattr(self, action.replace('-', '_'))(count)

    def seed(self, count):
        # video = Video.objects.filter(owner=None, transcript='loadtest').first()
        # if not video:
        #     video = Video(transcript='loadtest', duration=10)
        #     video.file.save('loadtest.mp4', ContentFile(b'0' * 1024))
        # eski: 1 KB soxta fayl — "umumiy video" bo'la olmasdi, Whisper ham ishlamasdi.
        # yangi: ffmpeg bilan haqiqiy 10 soniyalik video (umumiy video sifatida ham ishlatiladi)
        video = Video.objects.filter(owner=None, file__startswith='videos/loadtest').first()
        if not video:
            # upload_to tasodifiy nom beradi — sinov videosini aniq nom bilan yozamiz (clean topishi uchun)
            path = settings.MEDIA_ROOT / 'videos' / 'loadtest.mp4'
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i',
                            'testsrc=duration=10:size=360x640:rate=15', '-f', 'lavfi', '-i',
                            'sine=duration=10', '-shortest', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                            '-c:a', 'aac', str(path)], check=True)
            path.chmod(0o644)
            video = Video.objects.create(file='videos/loadtest.mp4', duration=10, status='ready')
        start = User.objects.filter(username__startswith=PREFIX).count()
        # eski seed'da obunachilar 0 edi — sinov ularni fake Instagram soni bilan solishtiradi
        old = list(InstagramAccount.objects.filter(user__username__startswith=PREFIX, followers_count=0,
                                                   access_token__isnull=False)
                   if settings.INSTAGRAM_MODE in ('fake', 'mock') else [])
        for a in old:
            a.followers_count = fake_followers(a.access_token.split('_')[-1])
        InstagramAccount.objects.bulk_update(old, ['followers_count'], batch_size=500)
        expires = timezone.now() + timedelta(days=7)
        users = User.objects.bulk_create(
            [User(username=f'{PREFIX}{start + i}') for i in range(count)])
        for u in users:
            u.set_password('parol123')
        User.objects.bulk_update(users, ['password'])
        UserProfile.objects.bulk_create([UserProfile(user=u) for u in users])
        fake = settings.INSTAGRAM_MODE in ('fake', 'mock')
        InstagramAccount.objects.bulk_create([] if not fake else [
            # obunachilar fake Instagram qaytaradigan son bilan bir xil (sinov ularni solishtiradi)
            InstagramAccount(user=u, ig_user_id=f'{PREFIX}{u.pk}', username=u.username,
                             access_token=f'fake_{u.pk}', token_expires_at=expires,
                             followers_count=fake_followers(str(u.pk)))
            for u in users])
        links = UniqueLink.objects.bulk_create([
            UniqueLink(user=u, video=video, token=secrets.token_urlsafe(24), expires_at=expires)
            for u in users])
        admin, _ = User.objects.get_or_create(username='lt_admin', defaults={'is_staff': True})
        admin.set_password('parol123')
        admin.save()
        # with open(TOKENS_FILE, 'a') as f:  # eski: baza tozalansa ham eski (yaroqsiz) tokenlar qolardi
        with open(TOKENS_FILE, 'a' if start else 'w') as f:
            f.writelines(f'{l.token}\n' for l in links)
        self.stdout.write(self.style.SUCCESS(
            f'{count} ta user + link tayyor. Tokenlar: media/loadtest_tokens.txt '
            f'(username: {PREFIX}0.., parol: parol123)'
            + ('' if fake else ". REAL rejim: Instagram ulanmagan (link userlari joylay olmaydi)")))

    def report(self, _):
        # posts = Post.objects.filter(user__username__startswith=PREFIX)  # eski: faqat seed userlar
        users = User.objects.filter(Q(username__startswith=PREFIX) | Q(username__startswith=REG_PREFIX))
        self.stdout.write(f"Userlar: {users.count()} (shundan locust'da ro'yxatdan o'tgan: "
                          f"{users.filter(username__startswith=REG_PREFIX).count()}, "
                          f"Instagram ulangan: {users.filter(instagram__status='connected').count()})")
        posts = Post.objects.filter(user__in=users)
        total = posts.count()
        self.stdout.write(f'Jami post: {total}')
        for s, _label in Post.STATUS:
            n = posts.filter(status=s).count()
            if n:
                self.stdout.write(f'  {s:<11} {n}')
        # done = posts.filter(status='published').annotate(t=F('published_at') - F('created_at'))  # eski
        done = posts.filter(status='published', source='site').annotate(t=F('published_at') - F('created_at'))
        agg = done.aggregate(avg=Avg('t'), mn=Min('t'), mx=Max('t'),
                             first=Min('created_at'), last=Max('published_at'))
        if agg['avg']:
            sec = lambda d: f'{d.total_seconds():.1f}s'
            self.stdout.write(f'Linkdan joylanishgacha: o\'rtacha {sec(agg["avg"])}, '
                              f'eng tez {sec(agg["mn"])}, eng sekin {sec(agg["mx"])}')
            span = (agg['last'] - agg['first']).total_seconds() or 1
            self.stdout.write(f'Tezlik: {done.count() / span * 60:.0f} post/daqiqa')
        checked = posts.exclude(last_checked_at=None).count()
        self.stdout.write(f'Statistikasi tekshirilgan: {checked}')
        self.stdout.write(f"Manba: sayt orqali {posts.filter(source='site').count()}, "
                          f"Instagram'dan qo'shilgan {posts.filter(source='instagram').count()}")
        self.stdout.write(f"Statistika yozuvlari (PostStat): {PostStat.objects.filter(post__in=posts).count()}, "
                          f"sovg'alar: {Prize.objects.filter(post__in=posts).count()}")
        ai = dict(posts.values_list('ai_status').annotate(n=Count('id')))
        self.stdout.write(f'AI holatlari: {ai}')
        errors = posts.exclude(last_error='').values_list('last_error', flat=True)[:3]
        for e in errors:
            self.stdout.write(self.style.WARNING(f'  xato: {e[:150]}'))

    def clean(self, _):
        n, _ = User.objects.filter(username__startswith=PREFIX).delete()  # lt_admin ham shu prefiksda
        # for v in Video.objects.filter(owner=None, transcript='loadtest'):  # eski
        User.objects.filter(username__startswith=REG_PREFIX).delete()
        for v in Video.objects.filter(file__startswith='videos/loadtest'):
            v.file.delete(save=False)
            v.delete()
        TOKENS_FILE.unlink(missing_ok=True)
        self.stdout.write(self.style.SUCCESS(f'O\'chirildi ({n} ta yozuv)'))

    def reset_calls(self, _):
        client = cache._cache.get_client(None, write=True)  # django RedisCache
        keys = list(client.scan_iter(match='*igcalls*'))
        self.stdout.write(f'Instagram API hisoblagichi tozalandi ({client.delete(*keys) if keys else 0})')

    def verify(self, _):
        """
        Locust har odam nima qilganini yozib qoldiradi (kutilgan.json). Bu yerda BAZA bilan solishtiriladi:
        har post to'g'ri odamga yozilganmi, ikki marta yaratilmaganmi, yo'qolmaganmi, Instagram ulanganmi,
        sovg'a/link egasi to'g'rimi, joylash oxirigacha yetdimi.
        """
        if not EXPECTED_FILE.exists():
            raise CommandError("kutilgan.json yo'q — avval Locust testini o'tkazing (./loadtest.sh test yoki ui)")
        data = json.loads(EXPECTED_FILE.read_text())
        started = parse_datetime(data['started_at']) - timedelta(seconds=5)
        finished = parse_datetime(data['finished_at']) + timedelta(seconds=5)
        expected = data['users']
        problems = []

        def bad(text):
            problems.append(text)

        users = {u.username: u for u in User.objects.filter(username__in=expected)}
        db_posts = {}
        for p in Post.objects.filter(user__in=users.values(), created_at__range=(started, finished)).values(
                'id', 'user__username'):
            db_posts.setdefault(p['user__username'], set()).add(p['id'])
        all_expected = {pid for e in expected.values() for pid in e['posts']}
        owners = dict(Post.objects.filter(id__in=all_expected).values_list('id', 'user__username'))
        ig = dict(InstagramAccount.objects.filter(user__in=users.values()).values_list('user__username', 'status'))

        dup = lost = wrong = 0
        for name, e in expected.items():
            if name not in users:
                bad(f"{name}: bazada bunday user yo'q")
                continue
            exp, got = set(e['posts']), db_posts.get(name, set())
            extra = got - exp
            if extra:
                dup += len(extra)
                bad(f"{name}: ortiqcha post {sorted(extra)[:5]} — so'rov 1 marta yuborilgan, bazada 2 ta (ikkilangan)")
            for pid in exp:
                if pid not in owners:
                    lost += 1
                    bad(f"{name}: post {pid} bazada yo'q (yo'qolgan)")
                elif owners[pid] != name:
                    wrong += 1
                    bad(f"{name}: post {pid} BOSHQA odamga yozilgan ({owners[pid]})")
            if e['instagram'] and ig.get(name) != 'connected':
                bad(f"{name}: Instagram ulangan deb ko'rsatilgan, bazada: {ig.get(name)}")

        window = Post.objects.filter(created_at__range=(started, finished))
        # bitta link -> bitta post; link posti link egasiniki
        link_owner = window.filter(link__isnull=False).exclude(user_id=F('link__user_id')).count()
        if link_owner:
            bad(f"{link_owner} ta postning egasi link egasidan boshqa")
        used_no_post = UniqueLink.objects.filter(used_at__range=(started, finished), post__isnull=True).count()
        if used_no_post:
            bad(f"{used_no_post} ta link 'ishlatilgan', lekin posti yo'q")
        prize_owner = Prize.objects.exclude(user_id=F('post__user_id')).count()
        if prize_owner:
            bad(f"{prize_owner} ta sovg'a post egasiga emas, boshqa odamga yozilgan")
        dup_ig = (InstagramAccount.objects.values('ig_user_id').annotate(n=Count('id')).filter(n__gt=1).count())
        if dup_ig:
            bad(f"{dup_ig} ta Instagram akkaunt ikki userga ulangan")
        early_prize = Prize.objects.filter(post__in=window).exclude(
            Q(post__ai_override=True) | Q(post__ai_override__isnull=True, post__ai_passed=True)).count()
        if settings.PRIZE_REQUIRE_AI_PASS and early_prize:
            bad(f"{early_prize} ta sovg'a AI 'o'tdi' demagan videoga berilgan")

        # natija
        w = self.stdout.write
        n_exp = len(all_expected)
        w("=== BAZADAGI TEKSHIRUV (Locust kutgani bilan solishtirish) ===")
        w(f"Odamlar: {len(expected)} | Locust yaratgan postlar: {n_exp} | bazada shu vaqtdagi postlar: {window.count()}")
        w(f"  ikkilangan: {dup}, yo'qolgan: {lost}, boshqa odamga yozilgan: {wrong}")
        connected = sum(1 for e in expected.values() if e['instagram'])
        w(f"Instagram: {connected} odam ulandi deb kutilgan, bazada ulangan: "
          f"{sum(1 for n, e in expected.items() if e['instagram'] and ig.get(n) == 'connected')}")
        st = dict(window.values_list('status').annotate(n=Count('id')))
        w(f"Postlar holati: {st}")
        stuck = window.filter(status__in=('preparing', 'pending', 'processing'),
                              created_at__lt=timezone.now() - timedelta(minutes=5)).count()
        if stuck:
            w(self.style.WARNING(f"  {stuck} ta post 5 daqiqadan beri joylanmagan (Celery navbati sekin yoki to'xtagan)"))
        times = sorted((p.published_at - p.created_at).total_seconds()
                       for p in window.filter(status='published', source='site').only('created_at', 'published_at'))
        if times:
            w(f"Joylash vaqti (yaratildi -> Instagram'da): o'rtacha {sum(times) / len(times):.0f}s, "
              f"95% {times[max(0, int(len(times) * .95) - 1)]:.0f}s, eng sekin {times[-1]:.0f}s")
        w(f"AI holati: {dict(window.values_list('ai_status').annotate(n=Count('id')))}")
        for e, n in window.exclude(last_error='').values_list('last_error').annotate(n=Count('id')).order_by('-n')[:3]:
            w(self.style.WARNING(f"  {n} x xato: {e[:150]}"))
        self.verify_videos(data, users, started, finished)
        self.verify_stats(expected, users, bad, started)
        self.verify_api(expected, users, window)
        if problems:
            w(self.style.ERROR(f"❌ {len(problems)} ta muammo:"))
            for p in problems[:30]:
                w(f"   {p}")
        else:
            w(self.style.SUCCESS("✅ Hamma ma'lumot to'g'ri: har post o'z egasida, ikkilanmagan, yo'qolmagan"))

    def verify_videos(self, data, users, started, finished):
        """O'z videosini yuklash zanjiri: fayl -> ffmpeg -> Instagram -> AI. Qayerda navbat to'planadi."""
        w = self.stdout.write
        videos = Video.objects.filter(owner__in=users.values(), created_at__range=(started, finished))
        if not videos.exists():
            return
        w("--- O'Z VIDEOSI (bazadan) ---")
        st = dict(videos.values_list('status').annotate(n=Count('id')))
        w(f"Videolar: {videos.count()} | tayyorlash holati: {st} | nutqi matnga aylantirilgan: "
          f"{videos.exclude(transcribed_at=None).count()}")
        for err, n in videos.exclude(error='').values_list('error').annotate(n=Count('id')):
            w(f"  {n} x rad etildi: {err[:120]}")
        posts = Post.objects.filter(video__in=videos)
        w(f"Postlar holati: {dict(posts.values_list('status').annotate(n=Count('id')))}, "
          f"AI: {dict(posts.values_list('ai_status').annotate(n=Count('id')))}")
        done = sorted((p.published_at - p.created_at).total_seconds()
                      for p in posts.filter(status='published').only('created_at', 'published_at'))
        if done:
            span = max((max(p.published_at for p in posts.filter(status='published')) -
                        min(p.created_at for p in posts)).total_seconds(), 1)
            w(f"Yuklashdan Instagram'da chiqquncha: o'rtacha {sum(done) / len(done):.0f}s, "
              f"eng sekin {done[-1]:.0f}s | o'tkazish qobiliyati: {len(done) / span * 60:.1f} video/daqiqa")
        tr = sorted((v.transcribed_at - v.created_at).total_seconds() for v in videos.exclude(transcribed_at=None))
        if tr:
            w(f"Yuklashdan nutq matnigacha (Whisper): o'rtacha {sum(tr) / len(tr):.0f}s, eng sekin {tr[-1]:.0f}s")
        try:
            import redis
            q = redis.from_url(settings.CELERY_BROKER_URL)
            w(f"Hozir navbatda: ai={q.llen('ai')}, publish={q.llen('publish')}, checks={q.llen('checks')} "
              f"(ai navbatini 1 ta worker bajaradi: AI_CONCURRENCY)")
        except Exception as exc:  # noqa: BLE001
            w(f"navbat o'qilmadi: {exc}")

    def post_sonlari(self, post):
        """Post (yoki grafik nuqtasi) dagi 6 ta son: [views, likes, comments, reach, shares, saved]."""
        sonlar = []
        for nom in METRICS:
            sonlar.append(getattr(post, nom))
        return sonlar

    def verify_stats(self, expected, users, bad, started):
        """
        Statistika: obunachilar, ko'rish, ko'rgan odamlar, like, komment, ulashish, saqlash.
        Fake Instagram qoidasi (tracker/instagram.py, fake_stats va fake_followers) bilan har post
        va har akkaunt alohida solishtiriladi.
        """
        fake = settings.INSTAGRAM_MODE in ('fake', 'mock')
        self.stdout.write("--- STATISTIKA (obunachi, ko'rish, ko'rgan odamlar, like, komment, ulashish, saqlash) ---")

        # 1) obunachilar bazada to'g'rimi
        akkauntlar = InstagramAccount.objects.filter(user__in=users.values(), status='connected').select_related('user')
        jami_akkaunt = 0
        notogri = 0
        bazadagi = {}   # username -> obunachilar
        for akkaunt in akkauntlar:
            jami_akkaunt += 1
            bazadagi[akkaunt.user.username] = akkaunt.followers_count
            if fake:
                kerak = fake_followers(akkaunt.access_token.split('_')[-1])
                if akkaunt.followers_count != kerak:
                    notogri += 1
                    bad(f"@{akkaunt.username}: obunachilar {akkaunt.followers_count}, Instagram bergani {kerak}")
        self.stdout.write(f"Ulangan akkauntlar: {jami_akkaunt}, obunachilar soni noto'g'ri: {notogri}")

        # 2) saytda ko'rsatilgan obunachilar bazadagi bilan bir xilmi
        korsatilgan = 0
        farqli = 0
        for username, odam in expected.items():
            if odam.get('followers') is None or username not in bazadagi:
                continue
            korsatilgan += 1
            if odam['followers'] != bazadagi[username]:
                farqli += 1
                bad(f"{username}: saytda obunachilar {odam['followers']}, bazada {bazadagi[username]}")
        self.stdout.write(f"Saytda obunachilar ko'rsatilgan: {korsatilgan} odam, bazadan farqli: {farqli}")

        # 3) postlar statistikasi — faqat shu testda olinganlari
        post_idlar = []
        for odam in expected.values():
            post_idlar.extend(odam['posts'])
        postlar = list(Post.objects.filter(id__in=post_idlar, status__in=('published', 'deleted')))
        tekshirilgan = []
        for post in postlar:
            if post.last_checked_at and post.last_checked_at >= started:
                tekshirilgan.append(post)
        self.stdout.write(f"Joylangan postlar: {len(postlar)}, statistikasi olingan: {len(tekshirilgan)} "
                          f"(birinchi tekshiruv joylangandan {settings.FIRST_CHECK_SECONDS} s keyin)")

        jami = [0, 0, 0, 0, 0, 0]
        mos_emas = 0
        for post in tekshirilgan:
            sonlar = self.post_sonlari(post)
            for i in range(6):
                jami[i] += sonlar[i]
            if fake:
                kerak = fake_stats(post.views)
                kerak_sonlar = []
                for nom in METRICS:
                    kerak_sonlar.append(kerak[nom])
                if sonlar != kerak_sonlar:
                    mos_emas += 1
                    bad(f"post {post.pk}: {sonlar}, Instagram bergani {kerak_sonlar}")
                if post.reach > post.views:
                    bad(f"post {post.pk}: ko'rgan odamlar {post.reach} ko'rishdan {post.views} ko'p")
        if tekshirilgan:
            self.stdout.write(f"  jami: ko'rish {jami[0]}, ko'rgan odamlar {jami[3]}, like {jami[1]}, "
                              f"komment {jami[2]}, ulashish {jami[4]}, saqlash {jami[5]}")
            self.stdout.write(f"  Instagram bergan son bilan mos emas: {mos_emas}")

        # 4) grafik: ko'rish kamaymaydi, oxirgi nuqta = postdagi son
        kamaygan = 0
        oxiri_farqli = 0
        for post in tekshirilgan:
            nuqtalar = list(PostStat.objects.filter(post=post).order_by('checked_at', 'id'))
            if not nuqtalar:
                continue
            for i in range(1, len(nuqtalar)):
                if nuqtalar[i].views < nuqtalar[i - 1].views or nuqtalar[i].reach < nuqtalar[i - 1].reach:
                    kamaygan += 1
                    bad(f"post {post.pk}: grafikda ko'rish kamaygan")
                    break
            if self.post_sonlari(nuqtalar[-1]) != self.post_sonlari(post):
                oxiri_farqli += 1
                bad(f"post {post.pk}: grafik oxiri {self.post_sonlari(nuqtalar[-1])}, "
                    f"postda {self.post_sonlari(post)}")
        self.stdout.write(f"  grafik: ko'rish kamaygan {kamaygan}, oxirgi nuqta postdan farqli {oxiri_farqli}")

        # 5) saytda ko'rsatilgan ko'rishlar bazadagidan ko'p bo'lmasligi kerak
        bazada = {}
        for post in postlar:
            bazada[post.pk] = post.views
        korilgan = 0
        kam = 0
        for odam in expected.values():
            for post_id, sonlar in (odam.get('seen') or {}).items():
                post_id = int(post_id)
                if post_id not in bazada:
                    continue
                korilgan += 1
                if bazada[post_id] < sonlar[0]:
                    kam += 1
                    bad(f"post {post_id}: saytda {sonlar[0]} ko'rish, bazada {bazada[post_id]}")
        self.stdout.write(f"  saytda statistikasi ko'ringan: {korilgan} post, bazada kamroq: {kam}")

        # 6) sovg'a faqat chegaraga yetgan postga
        for sovga in Prize.objects.filter(post__in=postlar).select_related('post'):
            if sovga.threshold > sovga.post.views:
                bad(f"sovg'a {sovga.pk}: {sovga.threshold} chegara, postda {sovga.post.views} ko'rish")

    def verify_api(self, expected, users, window):
        """Instagram API: 1 video nechta chaqiruv, 1 token qancha ishlatildi, kuniga nechta video uchun nechta token."""
        w = self.stdout.write
        client = cache._cache.get_client(None, write=False)
        calls = {}
        for k in client.scan_iter(match='*igcalls:*'):
            calls[k.decode().split('igcalls:')[1]] = int(client.get(k) or 0)
        if not calls:
            w("Instagram API hisoblagichi bo'sh (fake rejim emas yoki worker'larda eski kod)")
            return
        w("--- INSTAGRAM API (token) ---")
        w('Chaqiruvlar: ' + ', '.join(f'{k}={v}' for k, v in sorted(calls.items(), key=lambda x: -x[1])))
        published = window.filter(status='published', source='site').count()
        publish_calls = sum(calls.get(k, 0) for k in
                            ('publishing_quota_left', 'create_container', 'container_status', 'publish_container',
                             'get_media'))
        per_post = publish_calls / published if published else 0
        if published:
            w(f"1 video joylash = {per_post:.1f} ta API chaqiruv (limit, konteyner, holat {calls.get('container_status', 0) / published:.1f} marta, nashr, havola)")
        tokens = {a.user.username: a.access_token for a in InstagramAccount.objects.filter(user__in=users.values())
                  .select_related('user')}
        per_tok = sorted((int(cache.get(f'igcalls_tok:{t}') or 0)
                          for t in tokens.values()), reverse=True)
        if per_tok:
            w(f"Bitta token bu testda: eng ko'p {per_tok[0]}, o'rtacha {sum(per_tok) / len(per_tok):.1f} chaqiruv")

        # XULOSA — haqiqiy saytning limitlari (.env) bilan
        daily = int(os.getenv('REAL_DAILY_LIMIT', 25))
        cooldown = int(os.getenv('REAL_COOLDOWN', 300))
        ig_quota = int(os.getenv('IG_PUBLISH_QUOTA', 50))
        per_acc = min(daily, ig_quota, 24 * 3600 // max(cooldown, 1))
        w("=== XULOSA: NECHTA TOKEN (akkaunt) KERAK ===")
        w("* 1 token = 1 Instagram akkaunt = 1 user. Video userning O'Z akkauntiga joylanadi; bitta akkaunt "
          "ikki userga ulanmaydi.")
        w(f"* Bitta akkaunt sutkasiga ko'pi bilan {per_acc} ta video: sayt limiti {daily}/24 soat, "
          f"2 video orasida {cooldown // 60} daqiqa, Instagram'ning o'z limiti ~{ig_quota}/24 soat.")
        for target in (50, 100, 500, 1000):
            w(f"    kuniga {target} video -> kamida {math.ceil(target / per_acc)} ta ulangan akkaunt (token)")
        if per_post:
            w(f"* API yuki: 1 video ~{per_post:.0f} chaqiruv + statistika: 1 user uchun soatiga 1 ta "
              f"(100 tagacha post bitta so'rovda), 2 kundan keyin har 6 soatda.")
