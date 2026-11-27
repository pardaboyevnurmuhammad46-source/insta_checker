"""
Backend URL'lari. Qolgan hamma sahifalar (/login, /dashboard, /admin, /l/<token> ...) —
React frontend (frontend/), Nginx uni beradi.
"""
from django.contrib import admin
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from tracker import api, views

urlpatterns = [
    # auth
    path('api/auth/login/', api.LoginView.as_view()),
    path('api/auth/refresh/', TokenRefreshView.as_view()),
    path('api/auth/register/', api.register),
    path('api/me/', api.me),

    # unikal link
    path('api/links/<str:token>/', api.link_info),
    path('api/links/<str:token>/connect/', api.link_connect),
    path('api/links/<str:token>/publish/', api.link_publish),
    path('api/links/<str:token>/caption/', api.link_caption),

    # user
    path('api/me/dashboard/', api.my_dashboard),
    path('api/me/videos/', api.my_videos),
    path('api/me/videos/<int:pk>/', api.my_video),
    path('api/me/upload/', api.my_upload),
    path('api/me/prizes/', api.my_prizes),
    path('api/me/password/', api.change_password),
    path('api/me/instagram/connect/', api.instagram_connect),
    path('api/me/instagram/disconnect/', api.instagram_disconnect),
    path('api/me/instagram/media/', api.my_instagram_media),

    # admin
    path('api/admin/dashboard/', api.admin_dashboard),
    path('api/admin/users/', api.admin_users),
    path('api/admin/users/<int:pk>/', api.admin_user),
    path('api/admin/users/<int:pk>/link/', api.admin_user_link),
    path('api/admin/users/<int:pk>/block/', api.admin_user_block),
    path('api/admin/users/<int:pk>/reconnect/', api.admin_user_reconnect),
    path('api/admin/videos/', api.admin_videos),
    path('api/admin/videos/<int:pk>/', api.admin_video),
    path('api/admin/videos/<int:pk>/reanalyze/', api.admin_video_reanalyze),
    path('api/admin/ai/', api.admin_ai),
    path('api/admin/ai/topics/', api.admin_topics),
    path('api/admin/ai/topics/<int:pk>/', api.admin_topic),
    path('api/admin/common-video/', api.admin_common_video),
    path('api/admin/prizes/', api.admin_prizes),
    path('api/admin/prizes/<int:pk>/sent/', api.admin_prize_sent),
    path('api/admin/system/', api.admin_system),

    # Instagram oauth va Meta callbacklari
    path('oauth/callback/', views.instagram_callback),
    path('instagram/callback/', views.instagram_callback),
    path('instagram/reconnect/<str:signed>/', views.instagram_reconnect),
    path('instagram/deauthorize/', views.instagram_deauthorize),
    path('instagram/data-deletion/', views.instagram_data_deletion),
    path('privacy/', views.privacy, name='privacy'),

    path('django-admin/', admin.site.urls),
    path('health/', views.health),
]
