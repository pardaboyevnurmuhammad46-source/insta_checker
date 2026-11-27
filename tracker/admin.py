from django.contrib import admin

from .models import AiConfig, InstagramAccount, Post, PostStat, Prize, Topic, UniqueLink, UserProfile, Video

admin.site.site_header = 'InstaChecker admin'


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'phone', 'telegram_chat_id')
    list_filter = ('role',)


@admin.register(InstagramAccount)
class InstagramAccountAdmin(admin.ModelAdmin):
    list_display = ('username', 'user', 'account_type', 'status', 'followers_count', 'token_expires_at')
    list_filter = ('status',)
    search_fields = ('username', 'user__username')
    exclude = ('access_token',)


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ('id', 'owner', 'duration', 'is_active', 'created_at')
    list_filter = ('is_active',)


@admin.register(UniqueLink)
class UniqueLinkAdmin(admin.ModelAdmin):
    list_display = ('user', 'video', 'expires_at', 'used_at', 'created_by')
    raw_id_fields = ('user', 'video')


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'status', 'views', 'likes', 'comments', 'source', 'ai_score', 'ai_passed', 'ai_override', 'permalink')
    list_filter = ('status',)
    search_fields = ('user__username', 'ig_media_id')
    raw_id_fields = ('user', 'video', 'link')


@admin.register(Prize)
class PrizeAdmin(admin.ModelAdmin):
    list_display = ('user', 'threshold', 'post', 'created_at', 'notified_at')
    list_filter = ('threshold',)
    raw_id_fields = ('user', 'post')


admin.site.register(PostStat)


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ('name', 'min_percent', 'is_active', 'order')
    list_editable = ('min_percent', 'is_active', 'order')


admin.site.register(AiConfig)
