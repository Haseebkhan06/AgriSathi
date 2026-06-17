from django.urls import path
from .views import (
    dashboard, about, get_weather, recommend_crop,
    market_prices, blog, ussd_handler, voice_handler,
    sms_summary, simulate_interaction, chatbot_page, chatbot_api,
    recommend_crop_smart, analysis_page, analysis_api,
    login_request, verify_otp, logout_view, signup_view,
    terrain_analysis_page, terrain_analysis_api,
    contact_page, contact_submit
)
from .views_gis import GISMapView, WeatherAPIView, SoilAPIView, SlopeAPIView, MarketAPIView

urlpatterns = [
    path('', dashboard, name='dashboard'),
    path('about/', about, name='about'),
    path('blog/', blog, name='blog'),
    path('get-weather/', get_weather, name='get_weather'),
    path('recommend-crop/', recommend_crop, name='recommend_crop'),
    path('recommend-crop/api/smart/', recommend_crop_smart, name='recommend_crop_smart'),
    path('market-prices/', market_prices, name='market_prices'),
    path('ussd/', ussd_handler, name='ussd_handler'),
    path('voice/', voice_handler, name='voice_handler'),
    path('summary-sms/', sms_summary, name='sms_summary'),
    path('simulate/', simulate_interaction, name='simulate'),
    
    # GIS Mapping URLs
    path('gis/', GISMapView.as_view(), name='gis_map'),
    path('api/weather/', WeatherAPIView.as_view(), name='weather_api'),
    path('api/soil/', SoilAPIView.as_view(), name='soil_api'),
    path('api/slope/', SlopeAPIView.as_view(), name='slope_api'),
    path('api/markets/', MarketAPIView.as_view(), name='market_api'),
    # Chatbot
    path('chatbot/', chatbot_page, name='chatbot_page'),
    path('chatbot/api/', chatbot_api, name='chatbot_api'),
    # Analysis UI + JSON API
    path('analysis/', analysis_page, name='analysis_page'),
    path('analysis/api/', analysis_api, name='analysis_api'),
    # Authentication
    path('login/', login_request, name='login_request'),
    path('login/verify/', verify_otp, name='verify_otp'),
    path('signup/', signup_view, name='signup'),
    path('logout/', logout_view, name='logout'),
    # Terrain Analysis
    path('terrain/', terrain_analysis_page, name='terrain_analysis'),
    path('terrain/api/', terrain_analysis_api, name='terrain_api'),
    # Contact Us
    path('contact/', contact_page, name='contact_page'),
    path('contact/submit/', contact_submit, name='contact_submit'),
]
