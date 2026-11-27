import base64
import hashlib
import os
import secrets
import uuid

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import models
from django.contrib.auth.models import User



def _fernet() -> Fernet:
    key = getattr(settings, 'TOKEN_ENCRYPTION_KEY', None)
    if not key:
        key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())
    return Fernet(key)


class EncryptedTextField(models.TextField):

    def from_db_value(self, value, expression, connection):
        if not value:
            return value
        try:
            return _fernet().decrypt(value.encode()).decode()
        except InvalidToken:
            return value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if not value:
            return value
        return _fernet().encrypt(value.encode()).decode()



class UserProfile(models.Model):
    ROLES = (('admin', 'Admin'), ('user', 'User'))
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=10, choices=ROLES, default='user')
    phone = models.CharField(max_length=20, blank=True)
    telegram_chat_id = models.CharField(max_length=100, blank=True, null=True)

    def __str__(self):
        return f"{self.user.username} ({self.role})"


class InstagramAccount(models.Model):
    STATUS = (
        ('connected', 'Ulangan'),
        ('needs_reauth', 'Qayta ulash kerak'),
    )
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='instagram')
    ig_user_id = models.CharField(max_length=64, unique=True, db_index=True)
    username = models.CharField(max_length=255, blank=True)
    account_type = models.CharField(max_length=50, default='BUSINESS')
    access_token = EncryptedTextField(blank=True)
    token_expires_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='connected')
    followers_count = models.PositiveIntegerField(default=0)
    profile_picture_url = models.URLField(max_length=1000, blank=True)
    connected_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'@{self.username}'


def video_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower() or '.mp4'
    return f'videos/{uuid.uuid4().hex}{ext}'


class Video(models.Model):
    owner = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='uploaded_videos')
    file = models.FileField(upload_to=video_upload_path)
    duration = models.FloatField(default=0)
    transcript = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    STATUS = (('processing', 'Tayyorlanmoqda'), ('ready', 'Tayyor'), ('failed', 'Yaroqsiz'))
    status = models.CharField(max_length=20, choices=STATUS, default='ready')
    error = models.TextField(blank=True)
    transcribed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Video {self.pk} (by {self.owner})"


class UniqueLink(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='links')
    video = models.ForeignKey(Video, on_delete=models.CASCADE)
    token = models.CharField(max_length=100, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    caption = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='created_links')

    def __str__(self):
        return f"Link for {self.user.username} (Token: {self.token[:8]}...)"


class Post(models.Model):
    STATUS = (
        ('preparing', 'Video tayyorlanmoqda'),
        ('pending', 'Kutilmoqda'),
        ('processing', 'Tayyorlanmoqda'),
        ('published', 'Joylandi'),
        ('deleted', "O'chirilgan"),
        ('failed', 'Xatolik'),
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='posts')
    video = models.ForeignKey(Video, on_delete=models.CASCADE, null=True, blank=True)
    link = models.OneToOneField(UniqueLink, on_delete=models.SET_NULL, null=True, related_name='post')
    SOURCES = (('site', 'Sayt orqali'), ('instagram', "Instagram'dan qo'shilgan"))
    source = models.CharField(max_length=20, choices=SOURCES, default='site')
    caption = models.TextField(blank=True)

    container_id = models.CharField(max_length=64, blank=True, null=True)
    ig_media_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    permalink = models.URLField(max_length=500, blank=True)
    
    status = models.CharField(max_length=20, choices=STATUS, default='pending', db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    
    views = models.PositiveIntegerField(default=0)
    likes = models.PositiveIntegerField(default=0)
    comments = models.PositiveIntegerField(default=0)
    reach = models.PositiveIntegerField(default=0)
    shares = models.PositiveIntegerField(default=0)
    saved = models.PositiveIntegerField(default=0)
    
    AI_STATUS = (('', '—'), ('pending', 'Navbatda'), ('running', 'Tekshirilmoqda'), ('done', 'Tekshirildi'),
                 ('failed', 'Xato'), ('off', "O'chirilgan"))
    transcript = models.TextField(blank=True)
    ai_status = models.CharField(max_length=20, choices=AI_STATUS, blank=True, default='')
    ai_result = models.JSONField(default=dict, blank=True)
    ai_score = models.FloatField(null=True, blank=True, db_index=True)
    ai_passed = models.BooleanField(null=True, blank=True)
    ai_override = models.BooleanField(null=True, blank=True)
    ai_checked_at = models.DateTimeField(null=True, blank=True)
    ai_error = models.TextField(blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    next_check_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['next_check_at'], condition=models.Q(status='published'), name='post_due_check_idx'),
        ]

    def __str__(self):
        return f"Post {self.ig_media_id} ({self.status})"

    @property
    def passed(self):
        return self.ai_override if self.ai_override is not None else self.ai_passed


class PostStat(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='stats')
    views = models.PositiveIntegerField(default=0)
    likes = models.PositiveIntegerField(default=0)
    comments = models.PositiveIntegerField(default=0)
    reach = models.PositiveIntegerField(default=0)
    shares = models.PositiveIntegerField(default=0)
    saved = models.PositiveIntegerField(default=0)
    checked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-checked_at']
        indexes = [
            models.Index(fields=['post', 'checked_at']),
        ]


class Prize(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='prizes')
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='prizes')
    threshold = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['post', 'threshold'], name='unique_post_threshold')
        ]

    def __str__(self):
        return f"{self.threshold} views - {self.user.username}"


class Topic(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, help_text="AI uchun: nima gapirilsa mos hisoblanadi")
    min_percent = models.PositiveSmallIntegerField(default=60)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f'{self.name} (≥{self.min_percent}%)'


class AiConfig(models.Model):
    enabled = models.BooleanField(default=True)
    required_words = models.TextField(blank=True, help_text="Caption'da bo'lishi shart: vergul yoki yangi qatordan")
    instructions = models.TextField(blank=True, help_text="AI uchun qo'shimcha ko'rsatma")
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def words(self):
        import re
        return [w.strip() for w in re.split(r'[,\n]', self.required_words) if w.strip()]
