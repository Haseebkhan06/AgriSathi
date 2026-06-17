from django.shortcuts import render
from django.views import View
from django.conf import settings
from django.http import JsonResponse
from django.core.cache import cache
# note: requests/json removed — API views use mock data, avoid requiring 'requests' at import time

class GISMapView(View):
    template_name = 'gis/map.html'
    
    def get(self, request):
        # Default coordinates for Meghalaya
        default_lat = 25.4670
        default_lng = 91.3662
        
        context = {
            'default_lat': default_lat,
            'default_lng': default_lng,
            'default_zoom': 8,
            'mapbox_access_token': getattr(settings, 'MAPBOX_ACCESS_TOKEN', ''),
            'open_weather_api_key': getattr(settings, 'OPEN_WEATHER_API_KEY', ''),
        }
        return render(request, self.template_name, context)

# API Views
class WeatherAPIView(View):
    def get(self, request):
        lat = request.GET.get('lat')
        lng = request.GET.get('lng')
        # In a real implementation, this would fetch from Open-Meteo API
        data = {
            'status': 'success',
            'data': {
                'temperature': 25.5,
                'rainfall': 12.3,
                'humidity': 78,
                'timestamp': '2023-11-30T10:00:00Z'
            }
        }
        return JsonResponse(data)

class SoilAPIView(View):
    def get(self, request):
        # Mock data - in production, this would query your soil database
        data = {
            'status': 'success',
            'data': {
                'soil_type': 'Loamy',
                'ph': 6.5,
                'organic_matter': 2.3,
                'suitable_crops': ['Rice', 'Maize', 'Potato']
            }
        }
        return JsonResponse(data)

class SlopeAPIView(View):
    def get(self, request):
        # Mock data - in production, this would calculate from elevation data
        data = {
            'status': 'success',
            'data': {
                'slope_degree': 15.2,
                'risk_level': 'moderate',
                'recommendations': ['Terrace farming recommended', 'Avoid heavy machinery']
            }
        }
        return JsonResponse(data)

class MarketAPIView(View):
    def get(self, request):
        # Mock market data
        data = {
            'status': 'success',
            'data': [
                {
                    'name': 'Shillong Market',
                    'lat': 25.5788,
                    'lng': 91.8933,
                    'prices': {
                        'Rice': 45.5,
                        'Potato': 25.0,
                        'Tomato': 30.0
                    }
                },
                # Add more markets as needed
            ]
        }
        return JsonResponse(data)
