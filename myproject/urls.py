from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),

    # ⭐ VERY IMPORTANT — include app URLS
    path('', include('myapp.urls')),  
]
